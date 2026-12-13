"""The phone server: the only part of RIYA that listens beyond localhost.

Every route except the app shell (HTML, manifest, service worker, icons) and
pairing needs a paired-device cookie. State-changing requests also need our own
header and a same-origin Origin. Pairing is single use and rate limited. The
local API on 127.0.0.1 is a different server and is not reachable from here.
"""

from __future__ import annotations

import json
import os
import ssl
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from riya import __version__
from riya.daemon import api as management_api
from riya.phone import app
from riya.phone.audio import MAX_AUDIO_BYTES, AudioError, to_pcm
from riya.phone.store import PairingGate, PhoneStore

MAX_JSON = 100_000
COOKIE = "riya_phone"

# Management routes a phone may use (everything else is localhost-only).
ALLOWED = {
    ("GET", "holds"), ("POST", "holds"), ("GET", "changes"), ("POST", "changes"),
    ("GET", "automations"), ("POST", "automations"), ("GET", "devices"),
}


class PhoneHandler(BaseHTTPRequestHandler):
    server_version = "RIYA-phone"
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    # -- plumbing ----------------------------------------------------------------

    def _send(self, code: int, payload=None, body: bytes | None = None, kind: str = "application/json", headers=None):
        data = body if body is not None else json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")

        for key, value in (headers or {}).items():
            self.send_header(key, value)

        self.end_headers()
        self.wfile.write(data)

    def _cookie(self) -> str:
        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")

            if name == COOKIE:
                return value

        return ""

    def _device(self):
        return self.server.store.verify(self._cookie())

    def _same_origin(self) -> bool:
        origin = self.headers.get("Origin")

        return self.headers.get("X-Riya-Phone") == "1" and (origin is None or urlparse(origin).netloc == self.headers.get("Host"))

    def _read(self, limit: int = 0) -> bytes:
        return self._raw

    def _json(self) -> dict:
        raw = self._raw
        data = json.loads(raw.decode()) if raw else {}

        if not isinstance(data, dict):
            raise ValueError("body must be a JSON object")

        return data

    # -- routing -------------------------------------------------------------------

    def _route(self, method: str) -> None:
        path, _, query = self.path.partition("?")
        parts = [p for p in path.split("/") if p]
        params = {k: v[0] for k, v in parse_qs(query).items()}
        srv: PhoneServer = self.server

        # Always take the body off the wire first, whatever the answer will be,
        # so a refused request cannot leave bytes behind on a kept-alive connection.
        limit = MAX_AUDIO_BYTES if path == "/api/audio" else MAX_JSON

        try:
            length = int(self.headers.get("Content-Length") or 0)

        except ValueError:
            length = 0

        if length > limit:
            # Read (and discard) a bounded amount first: answering while the client
            # is still sending makes some systems reset the connection before it
            # can read the 413.
            remaining = min(length, 16 * 1024 * 1024)

            while remaining > 0:
                chunk = self.rfile.read(min(65536, remaining))

                if not chunk:
                    break

                remaining -= len(chunk)

            self.close_connection = True

            return self._send(413, {"error": "too large"}, headers={"Connection": "close"})

        self._raw = self.rfile.read(length) if length else b""

        try:
            # public: the shell and its assets reveal nothing
            if method == "GET" and (not parts or parts[0] == "p"):
                return self._send(200, body=app.PAGE.encode(), kind="text/html; charset=utf-8", headers={"Cache-Control": "no-store"})

            if method == "GET" and path == "/manifest.webmanifest":
                return self._send(200, body=json.dumps(app.MANIFEST).encode(), kind="application/manifest+json")

            if method == "GET" and path == "/sw.js":
                return self._send(200, body=app.SERVICE_WORKER.encode(), kind="text/javascript", headers={"Service-Worker-Allowed": "/"})

            if method == "GET" and path in ("/icon-192.png", "/icon-512.png"):
                return self._send(200, body=app.icon_png(192 if "192" in path else 512), kind="image/png",
                                  headers={"Cache-Control": "public, max-age=86400"})

            if method == "GET" and len(parts) == 2 and parts[0] == "dl":
                # a one-time file link made by share.send: the unguessable token is the permission
                from riya.connectivity.share import get_share

                found = get_share(parts[1])

                if found is None or not found.is_file():
                    return self._send(404, {"error": "expired"})

                import mimetypes

                kind = mimetypes.guess_type(found.name)[0] or "application/octet-stream"
                safe = found.name.encode("ascii", "replace").decode().replace('"', "")

                return self._send(200, body=found.read_bytes(), kind=kind, headers={"Content-Disposition": f'attachment; filename="{safe}"', "Cache-Control": "no-store"})

            if parts[:2] == ["api", "pair"] and method == "POST":
                return self._pair(srv)

            # everything else: a paired phone only
            device = self._device()

            if device is None:
                return self._send(401, {"error": "not paired"})

            if method != "GET" and not self._same_origin():
                return self._send(403, {"error": "bad origin"})

            if parts[:1] != ["api"]:
                return self._send(404, {"error": "not found"})

            return self._api(srv, method, parts[1:], params, device)

        except OverflowError:
            return self._send(413, {"error": "too large"})

        except (ValueError, KeyError, TypeError) as error:
            return self._send(400, {"error": str(error)})

        except PermissionError as error:
            return self._send(403, {"error": str(error)})

        except Exception as error:
            return self._send(500, {"error": f"{type(error).__name__}"})

    def _pair(self, srv) -> None:
        address = self.client_address[0]

        if srv.gate.blocked(address):
            return self._send(429, {"error": "too many wrong codes; wait a few minutes"})

        body = self._json()

        if not srv.gate.redeem(str(body.get("secret", "")).strip(), address):
            return self._send(403 if not srv.gate.blocked(address) else 429, {"error": "wrong or expired code"})

        _, token = srv.store.add(str(body.get("name", "phone")))
        secure = "; Secure" if srv.https else ""
        self._send(200, {"ok": True}, headers={"Set-Cookie": f"{COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=31536000{secure}"})

    def _api(self, srv, method: str, route: list[str], params: dict, device: dict) -> None:
        state = srv.state

        if method == "GET" and route == ["me"]:
            return self._send(200, {"name": device["name"], "version": __version__})

        if method == "POST" and route == ["logout"]:
            srv.store.revoke(device["id"])

            return self._send(200, {"ok": True}, headers={"Set-Cookie": f"{COOKIE}=; Max-Age=0; Path=/"})

        if method == "GET" and route == ["status"]:
            return self._send(200, srv.status())

        if method == "POST" and route == ["do"]:
            body = self._json()
            goal = str(body["goal"]).strip()

            if not goal or len(goal) > 2000:
                raise ValueError("goal must be 1-2000 characters")

            assistant = getattr(state, "assistant", None)
            quick = assistant.match_fast if assistant is not None else None
            job = state.submit(goal, False, True, source=f"phone:{device['name']}", fast=True, quick=quick)

            if body.get("speak_on_laptop"):
                threading.Thread(target=srv.speak_when_done, args=(job,), daemon=True).start()

            return self._send(202, {"job": job.id})

        if route[:1] == ["jobs"] and len(route) >= 2:
            job = state.jobs.get(route[1])

            if job is None:
                return self._send(404, {"error": "no such job"})

            if method == "GET" and len(route) == 2:
                return self._send(200, job.to_dict(max(0, int(params.get("since", 0)))))

            if method == "POST" and route[2:] == ["confirm"]:
                return self._send(200, {"ok": job.answer(bool(self._json().get("approve")))})

        if method == "POST" and route == ["quick"]:
            return self._send(200, {"message": srv.quick(str(self._json()["action"]))})

        if method == "GET" and route == ["screenshot"]:
            return self._send(200, body=srv.screenshot(), kind="image/png", headers={"Cache-Control": "no-store"})

        if method == "POST" and route == ["audio"]:
            raw = self._read(MAX_AUDIO_BYTES)

            try:
                text = srv.transcribe(raw)

            except AudioError as error:
                return self._send(400, {"error": str(error)})

            return self._send(200, {"text": text})

        if method == "POST" and route == ["speak"]:
            wav = srv.speech(str(self._json().get("text", ""))[:1500])

            if wav is None:
                return self._send(404, {"error": "no voice available"})

            return self._send(200, body=wav, kind="audio/wav", headers={"Cache-Control": "no-store"})

        # a few management routes, reused as they are
        if (method, route[0] if route else "") in ALLOWED:
            if method == "POST" and route[0] == "automations" and len(route) == 1:
                raise PermissionError("create automations on the computer")

            body = self._json() if method == "POST" else {}
            result = management_api.handle(state, method, ["api"] + route, body, params)

            if result is not None:
                return self._send(*result)

        return self._send(404, {"error": "not found"})

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_DELETE(self):
        self._route("DELETE")

    def do_PUT(self):
        self._route("PUT")


class PhoneServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, state, host: str = "0.0.0.0", port: int = 0, store: PhoneStore | None = None,
                 gate: PairingGate | None = None, cert=None, stt=None, speaker=None):
        super().__init__((host, port), PhoneHandler)
        self.state = state
        self.store = store or PhoneStore()
        self.gate = gate or PairingGate()
        self.https = False
        self._stt, self._speaker = stt, speaker

        if cert:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(str(cert[0]), str(cert[1]))
            self.socket = context.wrap_socket(self.socket, server_side=True)
            self.https = True

    def server_bind(self) -> None:
        # The stock HTTPServer does a reverse-DNS lookup of the bind address, which can
        # stall for many seconds on machines with slow DNS (seen on macOS).
        import socketserver

        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[0], self.server_address[1]

    @property
    def port(self) -> int:
        return self.server_address[1]

    # -- what the routes use ---------------------------------------------------------

    def status(self) -> dict:
        def value(tool, key):
            try:
                result = self.state.run_tool(tool, {}, "phone")

                return result.get(key) if isinstance(result, dict) else "?"

            except Exception:
                return "?"

        battery, volume = value("os.battery", "percent"), value("os.volume_get", "volume")

        return {"battery": f"{battery}%" if battery != "?" else "?", "volume": f"{volume}%" if volume != "?" else "?",
                "pending": len(self.state.guard.holds("pending")), "version": __version__}

    def quick(self, action: str) -> str:
        run = lambda tool, args=None: self.state.run_tool(tool, args or {}, "phone")

        if action in ("volume_up", "volume_down"):
            now = int(run("os.volume_get")["volume"])
            new = max(0, min(100, now + (10 if action == "volume_up" else -10)))
            run("os.volume_set", {"level": new})

            return f"Volume {new}%"

        if action == "mute":
            muted = bool(run("os.volume_get")["muted"])
            run("os.mute", {"muted": not muted})

            return "Unmuted" if muted else "Muted"

        if action == "lock":
            run("os.lock")

            return "Locked"

        if action == "battery":
            info = run("os.battery")

            return (f"Battery {info['percent']}%" + (", charging" if info["plugged_in"] else "")) if info.get("present") else "No battery"

        raise ValueError(f"unknown action '{action}'")

    def screenshot(self) -> bytes:
        handle, path = tempfile.mkstemp(suffix=".png")
        os.close(handle)

        try:
            from riya.osctl import get_backend

            get_backend().screenshot(path)

            with open(path, "rb") as file:
                return file.read()

        finally:
            try:
                os.remove(path)
            except OSError:
                pass

    def transcribe(self, raw: bytes) -> str:
        pcm = to_pcm(raw)

        if self._stt is None:
            from riya.voice.stt import select_stt

            self._stt = select_stt()

        return self._stt.transcribe(pcm).strip()

    def speech(self, text: str) -> bytes | None:
        """The reply as a WAV made by the same local voice as the computer's (Piper). None when no voice is installed."""

        if not text.strip():
            return None

        handle, path = tempfile.mkstemp(suffix=".wav")
        os.close(handle)

        try:
            speaker = self._speaker

            if speaker is None:
                from riya.voice.tts import TextToSpeech

                speaker = self._speaker = TextToSpeech()

            if not speaker.synthesize_to_file(text, path):
                return None

            with open(path, "rb") as file:
                return file.read()

        finally:
            try:
                os.remove(path)
            except OSError:
                pass

    def speak_when_done(self, job) -> None:
        import time

        deadline = time.monotonic() + 900

        while job.status == "running" and time.monotonic() < deadline:
            time.sleep(0.3)

        try:
            speaker = self._speaker

            if speaker is None:
                from riya.voice.tts import TextToSpeech

                speaker = TextToSpeech()

            speaker.speak(job.summary)

        except Exception:
            pass

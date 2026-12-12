"""The device-to-device server: pairing plus signed requests.

It runs beside the local API on its own port. The local API stays on
127.0.0.1; this one can listen on the LAN (`riya daemon --lan`). Everything
except /pair needs a valid signature from a paired device, and anything
dangerous that a peer asks for is held for approval on this device.
"""

from __future__ import annotations

import json
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from riya.devices.auth import Verifier
from riya.devices.registry import DeviceStore, Pairing

MAX_BODY = 1_000_000
DISCOVERY_PORT = 47474


class DeviceHandler(BaseHTTPRequestHandler):
    server_version = "RIYA-device"

    def log_message(self, *args):
        pass

    def _send(self, code: int, payload) -> None:
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)

        if length > MAX_BODY:
            raise ValueError("body too large")

        return self.rfile.read(length) if length else b""

    def _route(self, method: str) -> None:
        srv: DeviceServer = self.server
        path = self.path.split("?")[0]

        try:
            raw = self._read()
            body = json.loads(raw.decode()) if raw else {}

            if method == "POST" and path == "/pair":
                if not srv.pairing.redeem(str(body.get("code", ""))):
                    return self._send(403, {"error": "bad or expired code"})

                peer_id = str(body.get("device_id", ""))

                if not peer_id:
                    return self._send(400, {"error": "device_id required"})

                secret = secrets.token_hex(32)
                host = self.client_address[0]
                srv.store.add_peer(peer_id, str(body.get("name", peer_id)), host, int(body.get("port", 0)), secret)
                me = srv.store.identity()

                return self._send(200, {"device_id": me["id"], "name": me["name"], "port": srv.port, "secret": secret})

            peer_id = self.headers.get("X-Riya-Device", "")
            secret = srv.store.secret(peer_id) if peer_id in srv.store.peers() else None

            if not secret:
                return self._send(401, {"error": "unknown device"})

            problem = srv.verifier.check(secret, method, path, raw, self.headers)

            if problem:
                return self._send(401, {"error": problem})

            if method == "GET" and path == "/device/info":
                me = srv.store.identity()

                return self._send(200, {**me, "tools": srv.handlers["tool_count"]()})

            if method == "POST" and path == "/device/tool":
                return self._send(200, srv.handlers["tool"](str(body["tool"]), body.get("arguments") or {}, peer_id))

            if method == "POST" and path == "/device/do":
                return self._send(202, {"job": srv.handlers["do"](str(body["goal"]), peer_id)})

            if method == "GET" and path.startswith("/device/job/"):
                return self._send(200, srv.handlers["job"](path.rsplit("/", 1)[1]))

            return self._send(404, {"error": "not found"})

        except (KeyError, ValueError, TypeError) as error:
            return self._send(400, {"error": str(error)})

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")


class DeviceServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, handlers: dict, store: DeviceStore | None = None, host: str = "127.0.0.1", port: int = 0,
                 pairing: Pairing | None = None):
        super().__init__((host, port), DeviceHandler)
        self.handlers = handlers  # tool(name, args, peer), do(goal, peer), job(id), tool_count()
        self.store = store or DeviceStore()
        self.pairing = pairing or Pairing()
        self.verifier = Verifier()

    @property
    def port(self) -> int:
        return self.server_address[1]


# ---------------------------------------------------------------- discovery


def serve_discovery(identity: dict, device_port: int, listen_port: int = DISCOVERY_PORT, host: str = "") -> socket.socket:
    """Answer 'RIYA?' broadcasts with this device's name and port."""

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host, listen_port))
    reply = json.dumps({"riya": 1, "id": identity["id"], "name": identity["name"], "port": device_port}).encode()

    def loop():
        while True:
            try:
                data, addr = sock.recvfrom(256)

            except OSError:
                return

            if data.strip() == b"RIYA?":
                sock.sendto(reply, addr)

    threading.Thread(target=loop, daemon=True, name="riya-discovery").start()

    return sock


def scan(timeout: float = 1.5, port: int = DISCOVERY_PORT, target: str = "255.255.255.255") -> list[dict]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(timeout)
    found: dict[str, dict] = {}

    try:
        sock.sendto(b"RIYA?", (target, port))

        while True:
            data, addr = sock.recvfrom(1024)

            try:
                info = json.loads(data.decode())

            except ValueError:
                continue

            if info.get("riya"):
                found[info["id"]] = {**info, "host": addr[0]}

    except (socket.timeout, OSError):
        pass

    finally:
        sock.close()

    return list(found.values())

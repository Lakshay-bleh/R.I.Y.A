"""The local HTTP API the CLI and voice loop talk to.

Bound to 127.0.0.1 only, on a random port, behind a random bearer token that
lives in ~/.riya/daemon.json (0600). The Host header is checked too, so a
web page cannot reach it through DNS rebinding.
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from urllib.parse import parse_qs, urlparse

from riya import __version__
from riya.daemon import api as management_api
from riya.daemon import ui
from riya.daemon.scheduler import Scheduler
from riya.paths import riya_home

CONFIRM_TIMEOUT = 120.0
MAX_BODY = 1_000_000
MAX_EVENTS = 500


def info_path():
    return riya_home() / "daemon.json"


class JobCancelled(Exception):
    """Raised inside a running job's thread once the owner has stopped it."""


class Job:
    def __init__(self, goal: str, autonomous: bool):
        self.id = uuid.uuid4().hex[:12]
        self.goal = goal
        self.autonomous = autonomous
        self.status = "running"  # running | done | error | cancelled
        self.events: list[dict] = []
        self.summary = ""
        self.success = False
        self.pending: dict | None = None
        self._answer: bool | None = None
        self.cancelled = False
        self._notes: list[str] = []
        self._cond = threading.Condition()

    def cancel(self) -> bool:
        """Stop the job: it ends now as far as everyone watching is concerned, any waiting question is
        declined, and its worker is told to stop at the next step."""

        with self._cond:
            if self.status != "running":
                return False

            self.cancelled = True
            self.status, self.summary, self.success = "cancelled", "Stopped.", False
            self._answer = False
            self.pending = None
            self._cond.notify_all()

            return True

    def add_note(self, text: str) -> None:
        """An instruction merged from something the user added while this runs; the agent picks it up at its next step."""

        with self._cond:
            self._notes.append(text)

    def take_notes(self) -> list[str]:
        with self._cond:
            notes, self._notes = self._notes, []

            return notes

    def event(self, kind: str, **data) -> None:
        if self.cancelled:
            raise JobCancelled("stopped")

        with self._cond:
            self.events.append({"kind": kind, **data})
            del self.events[:-MAX_EVENTS]

    def ask(self, prompt: str, timeout: float, speak: bool = False) -> bool:
        with self._cond:
            self.pending = {"prompt": prompt, "speak": speak}
            self._answer = None
            deadline = time.monotonic() + timeout

            while self._answer is None:
                remaining = deadline - time.monotonic()

                if remaining <= 0:
                    break

                self._cond.wait(remaining)

            answer = bool(self._answer)
            self.pending = None

            return answer

    def answer(self, approve: bool) -> bool:
        with self._cond:
            if self.pending is None:
                return False

            self._answer = bool(approve)
            self._cond.notify_all()

            return True

    def to_dict(self, since: int = 0) -> dict:
        with self._cond:
            return {
                "id": self.id,
                "goal": self.goal,
                "status": self.status,
                "summary": self.summary,
                "success": self.success,
                "pending": self.pending,
                "events": self.events[since:],
                "event_count": len(self.events),
            }


class DaemonState:
    def __init__(self, agent_runner, scheduler: Scheduler | None = None, confirm_timeout: float = CONFIRM_TIMEOUT,
                 manager=None, guard=None, tool_service_factory=None, device_port: int = 0, notify=None):
        """agent_runner(goal, confirm, autonomous, on_event) -> result with .summary/.success."""

        from riya.automation.engine import AutomationEngine
        from riya.connect.manager import ConnectionManager
        from riya.devices.registry import DeviceStore, Pairing
        from riya.approvals import Approvals

        self.manager = manager or ConnectionManager()
        self.guard = guard or Approvals()
        self._service_factory = tool_service_factory
        self.devices = DeviceStore()
        self.pairing = Pairing()
        self.device_port = device_port
        from riya.phone.service import PhoneService

        self.phone = PhoneService(self)
        self.assistant = None  # the wake word + popup; created by serve() so tests never open a microphone
        self.autos = AutomationEngine(self._auto_goal, self._auto_tool, notify=notify or self._auto_notify)
        self.agent_runner = agent_runner
        self.jobs: dict[str, Job] = {}
        self.started = time.time()
        self.confirm_timeout = confirm_timeout
        self.stopping = threading.Event()
        self.scheduler = scheduler or Scheduler(self.run_scheduled)
        self.scheduler.run_goal = self.run_scheduled

    # -- shared services for the API, automations and devices ----------------------

    def tool_service(self):
        if self._service_factory:
            return self._service_factory()

        from riya.agent.toolset import build_tool_service

        return build_tool_service(connections=self.manager)

    def _auto_goal(self, goal: str, autonomous: bool, event: dict) -> str:
        job = self.submit(goal, autonomous, interactive=False, source="automation")
        deadline = time.monotonic() + 900

        while job.status == "running" and time.monotonic() < deadline:
            time.sleep(0.2)

        return job.summary

    def _auto_tool(self, tool: str, arguments: dict, autonomous: bool):
        return self.run_tool(tool, arguments, "automation", autonomous)

    def _auto_notify(self, title: str, text: str, speak: bool) -> None:
        try:
            from riya.osctl import get_backend

            get_backend().notify(title, text)

        except Exception:
            pass

        if speak:
            try:
                from riya.voice.tts import TextToSpeech

                TextToSpeech().speak(text)

            except Exception:
                pass

    def run_tool(self, name: str, arguments: dict, source: str, autonomous: bool = False):
        """Run a tool for a non-interactive caller: dangerous ones become holds."""

        from riya.guarded import run_tool

        return run_tool(self.tool_service(), self.guard, name, arguments, source, autonomous)

    def submit(self, goal: str, autonomous: bool = False, interactive: bool = True, source: str = "daemon", fast: bool = False, quick=None) -> Job:
        """`quick(goal)` may return a ready spoken-style answer (the same fast path as the popup) or None to use the agent."""

        job = Job(goal, autonomous)
        self.jobs[job.id] = job

        # Keep memory bounded: forget the oldest finished jobs.
        finished = [j for j in self.jobs.values() if j.status != "running"]

        for old in finished[:-50]:
            self.jobs.pop(old.id, None)

        def confirm(tool, arguments):
            if job.cancelled:
                return False

            if not interactive:
                # Nobody to ask: park it for approval instead of refusing.
                return self.guard.hold_confirm(source)(tool, arguments)

            args = ", ".join(f"{k}={v!r}" for k, v in arguments.items())

            return job.ask(f"Allow {tool.name}({args})?", self.confirm_timeout)

        def work():
            try:
                intent = quick(goal) if quick is not None else None

                if intent is not None:
                    job.event("call", tool=intent.name)
                    stream = getattr(intent, "stream", None)
                    text = ("".join(v for k, v in stream() if k == "text").strip() if stream is not None else intent.run()) or "Done."

                    if job.cancelled:
                        return

                    job.summary = text
                    job.event("result", ok=True)
                    job.success, job.status = True, "done"

                    return

                kwargs = {"fast": True} if fast and _accepts(self.agent_runner, "fast") else {}

                if _accepts(self.agent_runner, "inbox"):
                    kwargs["inbox"] = job.take_notes

                if source == "popup" and interactive and _accepts(self.agent_runner, "gate"):
                    from riya.autonomy import Gate
                    from riya.wake.voicelog import log_turn

                    kwargs["gate"] = Gate(goal, lambda prompt, timeout: job.ask(prompt, timeout, speak=True), log=log_turn)

                result = self.agent_runner(goal, confirm, autonomous, job.event, **kwargs)

                if job.cancelled:
                    return

                job.summary = result.summary
                job.success = bool(result.success)
                job.status = "done"

            except Exception as error:
                if job.cancelled:
                    return

                job.summary = f"Failed: {error}"
                job.status = "error"

        threading.Thread(target=work, daemon=True, name=f"riya-job-{job.id}").start()

        return job

    def run_scheduled(self, goal: str, autonomous: bool, name: str) -> None:
        self.submit(goal, autonomous, interactive=False)


def _accepts(function, name: str) -> bool:
    import inspect

    try:
        return name in inspect.signature(function).parameters

    except (TypeError, ValueError):
        return False


class Handler(BaseHTTPRequestHandler):
    server_version = "RIYA"
    state: DaemonState
    token: str

    def log_message(self, *args):  # keep the terminal clean
        pass

    # -- plumbing --------------------------------------------------------

    def _send(self, code: int, payload) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]

        if host not in ("127.0.0.1", "localhost"):
            return False

        given = self.headers.get("Authorization", "")
        expected = f"Bearer {self.server.token}"

        if hmac.compare_digest(given.encode(), expected.encode()):
            return True

        # The web UI carries the token in a cookie. A cookie is sent by the
        # browser on any request to this host, so state-changing requests must
        # also come from our own page (custom header + same-origin).
        cookie = self.headers.get("Cookie", "")
        value = next((c.split("=", 1)[1] for c in (x.strip() for x in cookie.split(";")) if c.startswith("riya_token=")), "")

        if not value or not hmac.compare_digest(value.encode(), self.server.token.encode()):
            return False

        if self.command in ("GET", "HEAD"):
            return True

        origin = self.headers.get("Origin")

        return self.headers.get("X-Riya-UI") == "1" and (origin is None or urlparse(origin).netloc == self.headers.get("Host"))

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)

        if length > MAX_BODY:
            raise ValueError("body too large")

        if not length:
            return {}

        data = json.loads(self.rfile.read(length).decode("utf-8"))

        if not isinstance(data, dict):
            raise ValueError("body must be a JSON object")

        return data

    def _html(self, code: int, text: str, headers: dict | None = None) -> None:
        body = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))

        for key, value in (headers or {}).items():
            self.send_header(key, value)

        self.end_headers()
        self.wfile.write(body)

    def _route(self, method: str) -> None:
        path, _, query = self.path.partition("?")
        parts = [p for p in path.split("/") if p]
        state: DaemonState = self.server.state
        params = {k: v[0] for k, v in parse_qs(query).items()}

        # Webhooks have their own per-automation secret, not the daemon token.
        if parts[:1] == ["hook"] and len(parts) == 2 and method == "POST":
            host = (self.headers.get("Host") or "").split(":")[0]

            if host not in ("127.0.0.1", "localhost"):
                return self._send(401, {"error": "unauthorized"})

            try:
                payload = self._body()
                state.autos.check_webhook(parts[1], params.get("token", ""))
                # Answer at once; the automation can take minutes.
                threading.Thread(target=state.autos.run, args=(parts[1], {"webhook": True, "payload": payload}),
                                 daemon=True, name="riya-webhook").start()

                return self._send(202, {"ok": True, "queued": True})

            except PermissionError:
                return self._send(403, {"error": "bad token"})

            except Exception as error:
                return self._send(404, {"error": str(error)})

        # Opening the UI: the one-time ?token= becomes a cookie, then we redirect.
        if parts[:1] == ["ui"] and method == "GET" and "token" in params:
            host = (self.headers.get("Host") or "").split(":")[0]

            if host in ("127.0.0.1", "localhost") and hmac.compare_digest(params["token"].encode(), self.server.token.encode()):
                self.send_response(302)
                self.send_header("Set-Cookie", f"riya_token={self.server.token}; HttpOnly; SameSite=Strict; Path=/")
                self.send_header("Location", "/ui/connections")
                self.send_header("Content-Length", "0")
                self.end_headers()

                return

        if not self._authorized():
            return self._send(401, {"error": "unauthorized"})

        if parts[:1] == ["ui"] and method == "GET":
            code, page = ui.render(parts[1] if len(parts) > 1 else "connections", state, params)

            return self._html(code, page)

        try:
            body = self._body() if method in ("POST", "DELETE") else {}

            extended = management_api.handle(state, method, parts, body, params)

            if extended is not None:
                return self._send(*extended)

            if method == "GET" and parts == ["status"]:
                return self._send(200, {
                    "version": __version__,
                    "uptime": round(time.time() - state.started),
                    "jobs": len(state.jobs),
                    "schedules": len(state.scheduler.load()),
                    "pid": os.getpid(),
                })

            if method == "POST" and parts == ["do"]:
                goal = str(body.get("goal", "")).strip()

                if not goal:
                    return self._send(400, {"error": "goal is required"})

                job = state.submit(goal, bool(body.get("autonomous")))

                return self._send(202, {"job": job.id})

            if method == "GET" and parts == ["jobs"]:
                return self._send(200, [
                    {"id": j.id, "goal": j.goal, "status": j.status} for j in state.jobs.values()
                ])

            if len(parts) >= 2 and parts[0] == "jobs":
                job = state.jobs.get(parts[1])

                if job is None:
                    return self._send(404, {"error": "no such job"})

                if method == "GET" and len(parts) == 2:
                    since = 0

                    for pair in query.split("&"):
                        if pair.startswith("since="):
                            since = max(0, int(pair[6:] or 0))

                    return self._send(200, job.to_dict(since))

                if method == "POST" and parts[2:] == ["confirm"]:
                    return self._send(200, {"ok": job.answer(bool(body.get("approve")))})

                if method == "POST" and parts[2:] == ["cancel"]:
                    return self._send(200, {"ok": job.cancel()})

            if method == "GET" and parts == ["schedules"]:
                return self._send(200, state.scheduler.load())

            if method == "POST" and parts == ["schedules"]:
                item = state.scheduler.add(
                    str(body["name"]), str(body["goal"]), body.get("every_minutes"),
                    body.get("cron"), bool(body.get("autonomous")),
                )

                return self._send(200, item)

            if method == "DELETE" and len(parts) == 2 and parts[0] == "schedules":
                return self._send(200, {"removed": state.scheduler.remove(parts[1])})

            if method == "POST" and parts == ["stop"]:
                self._send(200, {"stopping": True})
                state.stopping.set()

                return None

            return self._send(404, {"error": "not found"})

        except (KeyError, ValueError, TypeError) as error:
            return self._send(400, {"error": str(error)})

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_DELETE(self):
        self._route("DELETE")


class DaemonServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, state: DaemonState, token: str | None = None, port: int = 0):
        super().__init__(("127.0.0.1", port), Handler)
        self.state = state
        self.token = token or secrets.token_urlsafe(32)

    @property
    def port(self) -> int:
        return self.server_address[1]

    def write_info(self, device_port: int = 0) -> None:
        path = info_path()
        payload = json.dumps({"port": self.port, "token": self.token, "pid": os.getpid(), "device_port": device_port})
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)

        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)

        try:
            os.chmod(path, 0o600)
        except OSError:
            pass

    def clear_info(self) -> None:
        try:
            info_path().unlink()
        except OSError:
            pass


def serve(agent_runner, announce=print, lan: bool = False, manager=None, supervise: bool = True) -> None:
    """Run the daemon until /stop or Ctrl+C."""

    from riya.daemon.supervisor import McpSupervisor
    from riya.devices.server import DeviceServer, serve_discovery

    state = DaemonState(agent_runner, manager=manager)
    server = DaemonServer(state)

    handlers = {
        "tool": lambda name, args, peer: state.run_tool(name, args, f"device:{peer}"),
        "do": lambda goal, peer: state.submit(goal, False, False, source=f"device:{peer}").id,
        "job": lambda job_id: state.jobs[job_id].to_dict() if job_id in state.jobs else {"status": "unknown"},
        "tool_count": lambda: len(state.tool_service().list_tools()),
    }
    devices = DeviceServer(handlers, state.devices, "0.0.0.0" if lan else "127.0.0.1", 0, state.pairing)
    state.device_port = devices.port
    threading.Thread(target=devices.serve_forever, daemon=True, name="riya-devices").start()

    if lan:
        try:
            serve_discovery(state.devices.identity(), devices.port)
        except OSError:
            pass

    server.write_info(device_port=devices.port)
    state.scheduler.start()
    state.autos.start()
    state.phone.autostart()

    if not os.environ.get("RIYA_NO_USB_WATCH"):
        try:
            from riya.connectivity.usbwatch import start_watcher

            start_watcher(state._auto_notify)  # says "a phone was plugged in" and so on

        except Exception as error:
            announce(f"USB watching unavailable: {error}")

    try:
        from riya.wake.assistant import Assistant

        state.assistant = Assistant(state)
        state.assistant.start()

    except Exception as error:
        announce(f"Wake word unavailable: {error}")

    supervisor = McpSupervisor(state.manager)

    if supervise:
        supervisor.run()

    threading.Thread(target=server.serve_forever, daemon=True).start()
    announce(f"RIYA daemon listening on 127.0.0.1:{server.port} (pid {os.getpid()}); "
             f"devices on {'0.0.0.0' if lan else '127.0.0.1'}:{devices.port}")

    try:
        while not state.stopping.wait(0.5):
            pass

    except KeyboardInterrupt:
        pass

    finally:
        state.scheduler.stop()
        state.autos.stop()
        supervisor.stop()
        state.phone.close_tunnel()

        try:
            from riya.connectivity.usbwatch import stop_watcher

            stop_watcher()
        except Exception:
            pass

        if state.assistant is not None:
            state.assistant.stop()

        state.manager.close()
        server.shutdown()
        devices.shutdown()
        server.clear_info()

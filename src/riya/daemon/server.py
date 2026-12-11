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

from riya import __version__
from riya.daemon.scheduler import Scheduler
from riya.paths import riya_home

CONFIRM_TIMEOUT = 120.0
MAX_BODY = 1_000_000
MAX_EVENTS = 500


def info_path():
    return riya_home() / "daemon.json"


class Job:
    def __init__(self, goal: str, autonomous: bool):
        self.id = uuid.uuid4().hex[:12]
        self.goal = goal
        self.autonomous = autonomous
        self.status = "running"  # running | done | error
        self.events: list[dict] = []
        self.summary = ""
        self.success = False
        self.pending: dict | None = None
        self._answer: bool | None = None
        self._cond = threading.Condition()

    def event(self, kind: str, **data) -> None:
        with self._cond:
            self.events.append({"kind": kind, **data})
            del self.events[:-MAX_EVENTS]

    def ask(self, prompt: str, timeout: float) -> bool:
        with self._cond:
            self.pending = {"prompt": prompt}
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
    def __init__(self, agent_runner, scheduler: Scheduler | None = None, confirm_timeout: float = CONFIRM_TIMEOUT):
        """agent_runner(goal, confirm, autonomous, on_event) -> result with .summary/.success."""

        self.agent_runner = agent_runner
        self.jobs: dict[str, Job] = {}
        self.started = time.time()
        self.confirm_timeout = confirm_timeout
        self.stopping = threading.Event()
        self.scheduler = scheduler or Scheduler(self.run_scheduled)
        self.scheduler.run_goal = self.run_scheduled

    def submit(self, goal: str, autonomous: bool = False, interactive: bool = True) -> Job:
        job = Job(goal, autonomous)
        self.jobs[job.id] = job

        # Keep memory bounded: forget the oldest finished jobs.
        finished = [j for j in self.jobs.values() if j.status != "running"]

        for old in finished[:-50]:
            self.jobs.pop(old.id, None)

        def confirm(tool, arguments):
            if not interactive:
                return False

            args = ", ".join(f"{k}={v!r}" for k, v in arguments.items())

            return job.ask(f"Allow {tool.name}({args})?", self.confirm_timeout)

        def work():
            try:
                result = self.agent_runner(goal, confirm, autonomous, job.event)
                job.summary = result.summary
                job.success = bool(result.success)
                job.status = "done"

            except Exception as error:
                job.summary = f"Failed: {error}"
                job.status = "error"

        threading.Thread(target=work, daemon=True, name=f"riya-job-{job.id}").start()

        return job

    def run_scheduled(self, goal: str, autonomous: bool, name: str) -> None:
        self.submit(goal, autonomous, interactive=False)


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

        return hmac.compare_digest(given.encode(), expected.encode())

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

    def _route(self, method: str) -> None:
        if not self._authorized():
            return self._send(401, {"error": "unauthorized"})

        path, _, query = self.path.partition("?")
        parts = [p for p in path.split("/") if p]
        state: DaemonState = self.server.state

        try:
            body = self._body() if method in ("POST", "DELETE") else {}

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

    def write_info(self) -> None:
        path = info_path()
        payload = json.dumps({"port": self.port, "token": self.token, "pid": os.getpid()})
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


def serve(agent_runner, announce=print) -> None:
    """Run the daemon until /stop or Ctrl+C."""

    state = DaemonState(agent_runner)
    server = DaemonServer(state)
    server.write_info()
    state.scheduler.start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    announce(f"RIYA daemon listening on 127.0.0.1:{server.port} (pid {os.getpid()})")

    try:
        while not state.stopping.wait(0.5):
            pass

    except KeyboardInterrupt:
        pass

    finally:
        state.scheduler.stop()
        server.shutdown()
        server.clear_info()

"""Talk to a running daemon."""

from __future__ import annotations

import json
import time

from riya.daemon.server import info_path


class DaemonError(RuntimeError):
    pass


class DaemonClient:
    def __init__(self, info: dict | None = None, session=None):
        self.info = info if info is not None else self._read_info()
        self._session = session

    @staticmethod
    def _read_info() -> dict | None:
        try:
            return json.loads(info_path().read_text(encoding="utf-8"))

        except (OSError, ValueError):
            return None

    @property
    def session(self):
        if self._session is None:
            import requests

            self._session = requests.Session()

        return self._session

    def request(self, method: str, path: str, body: dict | None = None, timeout: float = 10):
        if not self.info:
            raise DaemonError("The RIYA daemon is not running (start it with: riya daemon).")

        url = f"http://127.0.0.1:{self.info['port']}{path}"

        try:
            response = self.session.request(
                method, url, json=body, timeout=timeout,
                headers={"Authorization": f"Bearer {self.info['token']}"},
            )

        except Exception as error:
            raise DaemonError(f"Could not reach the RIYA daemon: {error}") from error

        if response.status_code >= 400:
            raise DaemonError(f"Daemon said {response.status_code}: {response.text[:200]}")

        return response.json()

    def is_running(self) -> bool:
        try:
            self.request("GET", "/status", timeout=2)

            return True

        except DaemonError:
            return False

    def run_goal(self, goal: str, confirm, autonomous: bool = False, on_event=None,
                 poll: float = 0.4, timeout: float = 1800):
        """Submit a goal and follow it, answering confirmations through `confirm`."""

        job_id = self.request("POST", "/do", {"goal": goal, "autonomous": autonomous})["job"]
        seen = 0
        deadline = time.monotonic() + timeout
        asked = False

        while time.monotonic() < deadline:
            job = self.request("GET", f"/jobs/{job_id}?since={seen}")

            for event in job["events"]:
                if on_event:
                    on_event(event["kind"], **{k: v for k, v in event.items() if k != "kind"})

            seen = job["event_count"]

            if job["pending"] and not asked:
                asked = True
                approved = bool(confirm(_PendingTool(job["pending"]["prompt"]), {}))
                self.request("POST", f"/jobs/{job_id}/confirm", {"approve": approved})

            elif not job["pending"]:
                asked = False

            if job["status"] != "running":
                return _Outcome(job["summary"], job["success"], job["status"])

            time.sleep(poll)

        raise DaemonError("Timed out waiting for the daemon")


class _PendingTool:
    """Stand-in so confirm callbacks can show the daemon's prompt text."""

    def __init__(self, prompt: str):
        self.name = prompt
        self.prompt = prompt


class _Outcome:
    def __init__(self, summary: str, success: bool, status: str):
        self.summary = summary
        self.success = success
        self.stopped = "done" if status == "done" else "error"
        self.steps = []

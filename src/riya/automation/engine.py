"""Automations.

Triggers
    every:<minutes>   cron:<5 fields>     schedule
    file:<path>[:glob]                    a file or folder changed
    webhook                               POST /hook/<name>?token=... on the daemon
    poll:<tool>                           a connector tool returns new items
    site:<url>                            a website stops (or resumes) answering

Actions
    goal   an agent goal (runs through the normal safety rules)
    chain  a fixed list of {tool, arguments} steps; {event.x} fills from the event

Unattended runs cannot ask for approval, so writes become holds (see Guardian)
unless the automation is marked autonomous.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import secrets as _secrets
import threading
import time
from datetime import datetime

from riya.connect.secrets import scrub
from riya.daemon.scheduler import cron_matches
from riya.paths import riya_home

TRIGGERS = ("every", "cron", "file", "webhook", "poll", "site")
NAME = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


class AutomationError(ValueError):
    pass


def parse_trigger(text: str) -> dict:
    kind, _, rest = text.partition(":")

    if kind not in TRIGGERS:
        raise AutomationError(f"trigger must start with one of: {', '.join(TRIGGERS)}")

    if kind == "every":
        if not rest.isdigit() or int(rest) < 1:
            raise AutomationError("every:<minutes> needs a whole number of minutes")

        return {"type": "every", "minutes": int(rest)}

    if kind == "cron":
        cron_matches(rest, datetime.now())

        return {"type": "cron", "cron": rest}

    if kind == "file":
        path, _, pattern = rest.partition("::")

        if not path:
            raise AutomationError("file:<path> needs a path (optionally file:<folder>::<glob>)")

        return {"type": "file", "path": os.path.expanduser(path), "glob": pattern or "*"}

    if kind == "webhook":
        return {"type": "webhook"}

    if kind == "poll":
        tool, _, key = rest.partition("@")

        if not tool:
            raise AutomationError("poll:<tool> needs a tool name (poll:github.issues_list@id)")

        return {"type": "poll", "tool": tool, "key": key or "id", "arguments": {}}

    if not rest.startswith(("http://", "https://")):
        raise AutomationError("site:<url> needs an http(s) URL")

    return {"type": "site", "url": rest}


class AutomationStore:
    def __init__(self, path=None):
        self.path = path

    def _file(self):
        return self.path or riya_home() / "automations.json"

    def all(self) -> dict:
        for attempt in range(20):
            try:
                return json.loads(self._file().read_text(encoding="utf-8"))

            except PermissionError:
                # Windows refuses the read for a moment while save_all swaps the file in.
                if attempt == 19:
                    return {}

                time.sleep(0.01)

            except (OSError, ValueError):
                return {}

        return {}

    def save_all(self, data: dict) -> None:
        # Write then swap: a run saving its result must never let a webhook check read
        # a half-written (empty) file and answer "no such webhook".
        path = self._file()
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")

        for attempt in range(20):
            try:
                os.replace(tmp, path)

                return

            except PermissionError:
                # Windows refuses the swap while a reader has the file open.
                if attempt == 19:
                    raise

                time.sleep(0.01)

    def add(self, name: str, trigger: dict, goal: str = "", chain: list | None = None, autonomous: bool = False,
            speak: bool = False, arguments: dict | None = None) -> dict:
        if not NAME.match(name):
            raise AutomationError("name must be 1-40 letters, digits, '-' or '_'")

        if bool(goal) == bool(chain):
            raise AutomationError("give exactly one of a goal or a chain")

        for step in chain or []:
            if not isinstance(step, dict) or "tool" not in step:
                raise AutomationError("each chain step needs a tool")

        trigger = dict(trigger)

        if trigger["type"] == "poll" and arguments:
            trigger["arguments"] = arguments

        entry = {"trigger": trigger, "goal": goal, "chain": chain or [], "autonomous": autonomous, "speak": speak,
                 "enabled": True, "created": time.time(), "runs": 0}

        if trigger["type"] == "webhook":
            entry["token"] = _secrets.token_urlsafe(18)

        data = self.all()
        data[name] = entry
        self.save_all(data)

        return entry

    def remove(self, name: str) -> bool:
        data = self.all()

        if name not in data:
            return False

        del data[name]
        self.save_all(data)

        return True

    def log(self, name: str, event: dict, result: str, ok: bool) -> None:
        line = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "automation": name, "ok": ok,
                "event": event, "result": scrub(result)[:1500]}

        with open(riya_home() / "automations.log.jsonl", "a", encoding="utf-8") as handle:
            handle.write(scrub(json.dumps(line, default=str)) + "\n")

    def history(self, limit: int = 30) -> list[dict]:
        try:
            lines = (riya_home() / "automations.log.jsonl").read_text(encoding="utf-8").splitlines()

        except OSError:
            return []

        out = []

        for line in lines[-limit:]:
            try:
                out.append(json.loads(line))

            except ValueError:
                continue

        return out


def fill(value, event: dict):
    """Replace {event.x.y} in strings (recursively)."""

    if isinstance(value, str):
        def sub(match):
            current = event

            for part in match.group(1).split("."):
                current = current.get(part, "") if isinstance(current, dict) else ""

            return str(current)

        return re.sub(r"\{event\.([\w.]+)\}", sub, value)

    if isinstance(value, dict):
        return {k: fill(v, event) for k, v in value.items()}

    if isinstance(value, list):
        return [fill(v, event) for v in value]

    return value


def snapshot(path: str, pattern: str) -> dict:
    """{file: mtime_ns} for a file or a folder (non-recursive glob)."""

    path = os.path.expanduser(path)

    if os.path.isfile(path):
        try:
            return {path: os.stat(path).st_mtime_ns}

        except OSError:
            return {}

    out = {}

    try:
        for entry in os.scandir(path):
            if entry.is_file() and fnmatch.fnmatch(entry.name, pattern):
                out[entry.path] = entry.stat().st_mtime_ns

    except OSError:
        pass

    return out


class AutomationEngine:
    """Watches triggers and runs actions. `run_goal(goal, autonomous, event)` and
    `run_tool(tool, arguments, autonomous)` are supplied by the daemon."""

    def __init__(self, run_goal, run_tool, store: AutomationStore | None = None, notify=None, clock=time.time,
                 http_get=None, tick_seconds: float = 5.0):
        self.run_goal, self.run_tool = run_goal, run_tool
        self.store = store or AutomationStore()
        self.notify = notify
        self.clock = clock
        self.http_get = http_get
        self.tick_seconds = tick_seconds
        self._state: dict[str, dict] = {}
        self._stop = threading.Event()
        self._lock = threading.Lock()

    # -- running one -----------------------------------------------------------

    def run(self, name: str, event: dict | None = None) -> str:
        """Run an automation now (also what triggers call). Returns the result text."""

        entry = self.store.all().get(name)

        if entry is None:
            raise AutomationError(f"No automation named '{name}'")

        event = event or {"manual": True}
        ok, text = True, ""

        try:
            if entry["goal"]:
                text = str(self.run_goal(fill(entry["goal"], event), bool(entry["autonomous"]), event))
            else:
                parts = []

                for step in entry["chain"]:
                    outcome = self.run_tool(step["tool"], fill(step.get("arguments", {}), event), bool(entry["autonomous"]))
                    parts.append(f"{step['tool']}: {outcome}")

                text = "\n".join(parts)

        except Exception as error:
            ok, text = False, f"{type(error).__name__}: {error}"

        self.store.log(name, event, text, ok)
        data = self.store.all()

        if name in data:
            data[name]["runs"] = data[name].get("runs", 0) + 1
            data[name]["last_run"] = self.clock()
            self.store.save_all(data)

        if self.notify:
            try:
                self.notify(f"RIYA automation: {name}", text[:200], bool(entry.get("speak")))
            except Exception:
                pass

        return text

    # -- webhooks ----------------------------------------------------------------

    def check_webhook(self, name: str, token: str) -> None:
        entry = self.store.all().get(name)

        if not entry or entry["trigger"]["type"] != "webhook" or not entry.get("enabled", True):
            raise AutomationError("no such webhook")

        import hmac

        if not hmac.compare_digest(str(token), entry.get("token", "")):
            raise PermissionError("bad token")

    def webhook(self, name: str, token: str, payload: dict) -> str:
        self.check_webhook(name, token)

        return self.run(name, {"webhook": True, "payload": payload})

    # -- polling the triggers ----------------------------------------------------------

    def due_events(self) -> list[tuple[str, dict]]:
        """Check every trigger once; returns (automation, event) pairs to run."""

        now = self.clock()
        fired = []

        for name, entry in self.store.all().items():
            if not entry.get("enabled", True):
                continue

            trigger = entry["trigger"]
            state = self._state.setdefault(name, {})
            kind = trigger["type"]

            if kind == "every":
                last = state.setdefault("last", entry.get("last_run") or now)

                if now - last >= trigger["minutes"] * 60:
                    state["last"] = now
                    fired.append((name, {"schedule": f"every {trigger['minutes']} min"}))

            elif kind == "cron":
                when = datetime.fromtimestamp(now)

                if state.get("minute") != int(now // 60) and cron_matches(trigger["cron"], when):
                    state["minute"] = int(now // 60)
                    fired.append((name, {"schedule": trigger["cron"]}))

            elif kind == "file":
                current = snapshot(trigger["path"], trigger["glob"])
                previous = state.get("files")
                state["files"] = current

                if previous is None:
                    continue

                for path in sorted(set(current) | set(previous)):
                    if path not in previous:
                        fired.append((name, {"file": path, "change": "created"}))
                    elif path not in current:
                        fired.append((name, {"file": path, "change": "deleted"}))
                    elif current[path] != previous[path]:
                        fired.append((name, {"file": path, "change": "modified"}))

            elif kind == "poll":
                fired.extend((name, event) for event in self._poll(name, trigger, state))

            elif kind == "site":
                fired.extend((name, event) for event in self._site(trigger, state, now))

        return fired

    def _poll(self, name: str, trigger: dict, state: dict) -> list[dict]:
        if self.clock() - state.get("polled", 0) < trigger.get("interval", 60):
            return []

        state["polled"] = self.clock()

        try:
            result = self.run_tool(trigger["tool"], trigger.get("arguments", {}), False)

        except Exception:
            return []

        items = result if isinstance(result, list) else []

        if not items and isinstance(result, str):
            try:
                items = json.loads(result)

            except ValueError:
                items = []

        keys = {str(item.get(trigger["key"])) if isinstance(item, dict) else str(item) for item in items}
        seen = state.get("seen")
        state["seen"] = (seen or set()) | keys

        if seen is None:
            return []  # first look: remember what exists, fire only for what is new later

        return [{"item": item, "key": str(item.get(trigger["key"]) if isinstance(item, dict) else item)}
                for item in items if (str(item.get(trigger["key"])) if isinstance(item, dict) else str(item)) not in seen]

    def _site(self, trigger: dict, state: dict, now: float) -> list[dict]:
        if now - state.get("checked", 0) < trigger.get("interval", 60):
            return []

        state["checked"] = now
        get = self.http_get or self._default_get

        try:
            code = get(trigger["url"])
            up = code < 500

        except Exception as error:
            code, up = f"{type(error).__name__}", False

        previous = state.get("up")
        state["up"] = up

        if previous is None or previous == up:
            return []

        return [{"url": trigger["url"], "status": "up" if up else "down", "detail": str(code)}]

    @staticmethod
    def _default_get(url: str) -> int:
        import requests

        return requests.get(url, timeout=10).status_code

    # -- thread ---------------------------------------------------------------------------

    def tick(self) -> int:
        count = 0

        for name, event in self.due_events():
            self.run(name, event)
            count += 1

        return count

    def start(self) -> None:
        def loop():
            while not self._stop.wait(self.tick_seconds):
                try:
                    self.tick()
                except Exception:
                    pass

        threading.Thread(target=loop, daemon=True, name="riya-automations").start()

    def stop(self) -> None:
        self._stop.set()

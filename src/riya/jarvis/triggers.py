"""Event watchers: "when X happens, do Y" without being asked.

A watcher pairs a condition (battery low, a file appears, a process starts, a
device goes offline, a smart-home entity changes...) with a goal for the
agent. Conditions fire on the edge (false -> true), then respect a cooldown,
so a flat battery does not produce a message every ten seconds. Fired goals
run unattended: they cannot approve anything.
"""

from __future__ import annotations

import fnmatch
import json
import os
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .settings import jarvis_dir

# kind -> (required params, description)
KINDS = {
    "battery_below": (["percent"], "battery under N percent and not charging"),
    "battery_above": (["percent"], "battery over N percent while charging"),
    "cpu_above": (["percent", "minutes"], "CPU over N percent for M minutes"),
    "memory_above": (["percent"], "memory over N percent"),
    "disk_above": (["percent"], "disk over N percent full (optional path)"),
    "file_appears": (["directory"], "a new file appears in a folder (optional pattern like *.pdf)"),
    "process_started": (["process"], "a program starts running"),
    "process_stopped": (["process"], "a program stops running"),
    "host_down": (["host"], "a device on the network stops answering"),
    "host_up": (["host"], "a device on the network starts answering"),
    "home_state": (["entity", "state"], "a smart-home entity reaches a state (e.g. light.hall is on)"),
}


@dataclass
class Watcher:
    id: str
    name: str
    kind: str
    goal: str
    params: dict = field(default_factory=dict)
    cooldown_s: float = 600.0

    def describe(self) -> str:
        detail = ", ".join(f"{k}={v}" for k, v in self.params.items())

        return f"{self.id}  {self.name}: when {self.kind}({detail}) -> {self.goal[:60]}"


class Context:
    """What conditions look at. Replaceable, so tests need no real machine."""

    def __init__(self, ha=None, now=time.time):
        import psutil

        self.psutil = psutil
        self.ha = ha
        self.now = now

    def ping(self, host: str) -> bool:
        from riya.tools.builtin.devices import net_ping

        return bool(net_ping(host)["up"])


def evaluate(watcher: Watcher, state: dict, ctx: Context) -> str | None:
    """Return a description if the watcher should fire now, else None.
    `state` is the watcher's private memory between checks."""

    p = watcher.params
    kind = watcher.kind
    ps = ctx.psutil

    def edge(active: bool, detail: str) -> str | None:
        was = state.get("was", False)
        state["was"] = active

        return detail if active and not was else None

    if kind in ("battery_below", "battery_above"):
        battery = ps.sensors_battery() if hasattr(ps, "sensors_battery") else None

        if battery is None:
            return None

        limit = float(p["percent"])
        active = (battery.percent < limit and not battery.power_plugged) if kind == "battery_below" \
            else (battery.percent > limit and battery.power_plugged)

        return edge(active, f"battery is at {round(battery.percent)}%")

    if kind == "cpu_above":
        load = ps.cpu_percent(interval=None)
        now = ctx.now()

        if load > float(p["percent"]):
            state.setdefault("since", now)
            held = now - state["since"]

            if held >= float(p["minutes"]) * 60:
                return edge(True, f"CPU has been above {p['percent']}% for {round(held / 60, 1)} minutes")

            return None

        state.pop("since", None)

        return edge(False, "")

    if kind == "memory_above":
        used = ps.virtual_memory().percent

        return edge(used > float(p["percent"]), f"memory is {round(used)}% full")

    if kind == "disk_above":
        used = ps.disk_usage(p.get("path") or os.path.abspath(os.sep)).percent

        return edge(used > float(p["percent"]), f"the disk is {round(used)}% full")

    if kind == "file_appears":
        folder = Path(p["directory"]).expanduser()
        pattern = p.get("pattern") or "*"

        try:
            current = {f.name for f in folder.iterdir() if f.is_file() and fnmatch.fnmatch(f.name, pattern)}
        except OSError:
            return None

        if "seen" not in state:
            state["seen"] = current  # existing files are the baseline

            return None

        new = sorted(current - state["seen"])
        state["seen"] = current

        return f"new file(s) in {folder}: {', '.join(new[:5])}" if new else None

    if kind in ("process_started", "process_stopped"):
        wanted = p["process"].lower()
        running = any(wanted in (proc.info.get("name") or "").lower()
                      for proc in ps.process_iter(["name"]))
        active = running if kind == "process_started" else not running
        word = "started" if kind == "process_started" else "stopped"

        return edge(active, f"{p['process']} {word}")

    if kind in ("host_down", "host_up"):
        # Pinging is slow; look at most every 30 seconds.
        now = ctx.now()

        if now - state.get("checked", 0) < 30:
            return None

        state["checked"] = now
        up = ctx.ping(p["host"])
        active = (not up) if kind == "host_down" else up

        return edge(active, f"{p['host']} is {'up' if up else 'not answering'}")

    if kind == "home_state":
        if ctx.ha is None:
            return None

        try:
            current = ctx.ha.state(p["entity"])["state"]
        except Exception:
            return None

        return edge(current == str(p["state"]), f"{p['entity']} is now {current}")

    return None


class WatcherStore:
    def __init__(self, path=None):
        self.path = path or (jarvis_dir() / "watchers.json")
        self._lock = threading.Lock()
        self.items: list[Watcher] = self._load()

    def _load(self) -> list[Watcher]:
        try:
            return [Watcher(**w) for w in json.loads(self.path.read_text("utf-8"))]
        except (OSError, ValueError, TypeError):
            return []

    def _save(self) -> None:
        self.path.write_text(json.dumps([asdict(w) for w in self.items]), "utf-8")

    def add(self, name: str, kind: str, goal: str, params: dict, cooldown_minutes: float = 10) -> Watcher:
        if kind not in KINDS:
            raise ValueError(f"kind must be one of: {', '.join(KINDS)}")

        missing = [k for k in KINDS[kind][0] if params.get(k) in (None, "")]

        if missing:
            raise ValueError(f"'{kind}' needs: {', '.join(missing)}")

        if not goal.strip():
            raise ValueError("A watcher needs a goal")

        watcher = Watcher(uuid.uuid4().hex[:6], name.strip() or kind, kind, goal.strip(),
                          {k: v for k, v in params.items() if v not in (None, "")},
                          max(1.0, float(cooldown_minutes)) * 60)

        with self._lock:
            self.items.append(watcher)
            self._save()

        return watcher

    def remove(self, watcher_id: str) -> bool:
        with self._lock:
            before = len(self.items)
            self.items = [w for w in self.items if w.id != watcher_id]
            self._save()

            return len(self.items) < before


class WatcherRunner:
    def __init__(self, store: WatcherStore, handler, ctx: Context | None = None, interval: float = 10.0,
                 clock=time.time):
        self.store = store
        self.handler = handler
        self.ctx = ctx
        self.interval = interval
        self.clock = clock
        self._state: dict[str, dict] = {}
        self._last_fired: dict[str, float] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def tick(self) -> int:
        fired = 0

        if self.ctx is None:
            self.ctx = Context()

        for watcher in list(self.store.items):
            state = self._state.setdefault(watcher.id, {})

            try:
                detail = evaluate(watcher, state, self.ctx)
            except Exception:
                continue

            if not detail:
                continue

            now = self.clock()

            if now - self._last_fired.get(watcher.id, -1e12) < watcher.cooldown_s:
                continue

            self._last_fired[watcher.id] = now
            fired += 1
            threading.Thread(target=self._run, args=(watcher, detail), daemon=True).start()

        return fired

    def _run(self, watcher, detail) -> None:
        try:
            self.handler(watcher, detail)
        except Exception:
            pass

    def start(self) -> None:
        if self._thread is not None:
            return

        def loop():
            while not self._stop.wait(self.interval):
                self.tick()

        self._thread = threading.Thread(target=loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

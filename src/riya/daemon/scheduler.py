"""Cron-style and "every N minutes" triggers that run agent goals."""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime

from riya.paths import riya_home, write_text_atomic


def _field_matches(field: str, value: int, low: int, high: int) -> bool:
    for part in field.split(","):
        step = 1

        if "/" in part:
            part, _, step_text = part.partition("/")
            step = int(step_text)

            if step < 1:
                raise ValueError("cron step must be >= 1")

        if part in ("*", ""):
            start, end = low, high

        elif "-" in part:
            a, _, b = part.partition("-")
            start, end = int(a), int(b)

        else:
            start = end = int(part)

            if step != 1:
                end = high

        if start <= value <= end and (value - start) % step == 0:
            return True

    return False


def cron_matches(expr: str, when: datetime) -> bool:
    """5-field cron: minute hour day-of-month month day-of-week (0 or 7 = Sunday)."""

    fields = expr.split()

    if len(fields) != 5:
        raise ValueError("cron needs 5 fields: minute hour day month weekday")

    minute, hour, day, month, weekday = fields
    dow = (when.weekday() + 1) % 7  # Python Monday=0 -> cron Sunday=0

    weekday_ok = _field_matches(weekday, dow, 0, 7) or (dow == 0 and _field_matches(weekday, 7, 0, 7))

    return (
        _field_matches(minute, when.minute, 0, 59)
        and _field_matches(hour, when.hour, 0, 23)
        and _field_matches(day, when.day, 1, 31)
        and _field_matches(month, when.month, 1, 12)
        and weekday_ok
    )


class Scheduler:
    """Schedules live in ~/.riya/schedules.json.

    {"name", "goal", "every_minutes" | "cron", "autonomous", "last_run"}
    Goals run with nobody to confirm, so dangerous actions are declined
    unless the schedule was created with autonomous=True.
    """

    def __init__(self, run_goal, path=None, clock=time.time, tick_seconds: float = 20.0):
        self.run_goal = run_goal
        self.path = path
        self.clock = clock
        self.tick_seconds = tick_seconds
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _path(self):
        return self.path or riya_home() / "schedules.json"

    def load(self) -> list[dict]:
        try:
            return json.loads(self._path().read_text(encoding="utf-8"))

        except (OSError, ValueError):
            return []

    def _save(self, items: list[dict]) -> None:
        write_text_atomic(self._path(), json.dumps(items, indent=2))

    def add(self, name: str, goal: str, every_minutes: int | None = None, cron: str | None = None,
            autonomous: bool = False) -> dict:
        if bool(every_minutes) == bool(cron):
            raise ValueError("give exactly one of every_minutes or cron")

        if cron:
            cron_matches(cron, datetime.now())  # validates

        elif int(every_minutes) < 1:
            raise ValueError("every_minutes must be at least 1")

        item = {"name": name, "goal": goal, "autonomous": bool(autonomous), "last_run": self.clock()}

        if cron:
            item["cron"] = cron

        else:
            item["every_minutes"] = int(every_minutes)

        with self._lock:
            items = [i for i in self.load() if i["name"] != name]
            items.append(item)
            self._save(items)

        return item

    def remove(self, name: str) -> bool:
        with self._lock:
            items = self.load()
            kept = [i for i in items if i["name"] != name]

            if len(kept) == len(items):
                return False

            self._save(kept)

            return True

    def due(self, now: float | None = None) -> list[dict]:
        now = self.clock() if now is None else now
        when = datetime.fromtimestamp(now)
        out = []

        for item in self.load():
            last = item.get("last_run", 0)

            if "cron" in item:
                same_minute = int(last // 60) == int(now // 60)

                if not same_minute and cron_matches(item["cron"], when):
                    out.append(item)

            elif now - last >= item["every_minutes"] * 60:
                out.append(item)

        return out

    def tick(self, now: float | None = None) -> list[str]:
        """Run everything that is due. Returns the names that ran."""

        now = self.clock() if now is None else now
        ran = []

        for item in self.due(now):
            with self._lock:
                items = self.load()

                for stored in items:
                    if stored["name"] == item["name"]:
                        stored["last_run"] = now

                self._save(items)

            ran.append(item["name"])

            try:
                self.run_goal(item["goal"], bool(item.get("autonomous")), item["name"])

            except Exception:
                pass

        return ran

    def start(self) -> None:
        def loop():
            while not self._stop.wait(self.tick_seconds):
                self.tick()

        self._thread = threading.Thread(target=loop, daemon=True, name="riya-scheduler")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

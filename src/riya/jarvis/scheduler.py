"""Things to do later: reminders, recurring goals, proactive check-ins.

A task's goal is handed to the agent when it comes due, so "remind me to
stretch" and "every morning summarise my disk usage" are the same mechanism.
Due tasks are advanced *before* they run, so a crash mid-run can lose one
firing but never repeat it forever.
"""

from __future__ import annotations

import datetime
import json
import re
import threading
import time
import uuid
from dataclasses import asdict, dataclass

from .settings import jarvis_dir


@dataclass
class Task:
    id: str
    goal: str
    next_run: float
    every: float | None = None  # seconds
    daily_at: str | None = None  # "HH:MM", local time

    def describe(self) -> str:
        when = datetime.datetime.fromtimestamp(self.next_run).strftime("%a %d %b %H:%M")

        if self.daily_at:
            return f"{self.id}  daily {self.daily_at}  {self.goal}"

        if self.every:
            return f"{self.id}  every {int(self.every // 60)}m (next {when})  {self.goal}"

        return f"{self.id}  {when}  {self.goal}"


_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_duration(text: str) -> float:
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([smhd])\s*", text.lower())

    if not match:
        raise ValueError(f"'{text}' is not a duration like 10m, 2h or 30s")

    return float(match.group(1)) * _UNITS[match.group(2)]


def parse_hhmm(text: str) -> tuple[int, int]:
    match = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", text)

    if not match or int(match.group(1)) > 23 or int(match.group(2)) > 59:
        raise ValueError(f"'{text}' is not a time like 07:30")

    return int(match.group(1)), int(match.group(2))


def parse_when(words: list[str]) -> tuple[dict, list[str]]:
    """Parse a leading schedule phrase; returns (add() kwargs, remaining words).

    in 10m | at 18:30 | every 30m | daily 07:30
    """

    if len(words) < 2:
        raise ValueError("Expected: in <10m> | at <18:30> | every <30m> | daily <07:30>")

    kind, value = words[0].lower(), words[1]

    if kind == "in":
        return {"in_seconds": parse_duration(value)}, words[2:]

    if kind == "every":
        return {"every_seconds": parse_duration(value)}, words[2:]

    if kind == "at":
        parse_hhmm(value)
        return {"at": value}, words[2:]

    if kind == "daily":
        parse_hhmm(value)
        return {"daily_at": value}, words[2:]

    raise ValueError(f"Unknown schedule '{kind}'")


def _next_at(hhmm: str, now: float) -> float:
    hour, minute = parse_hhmm(hhmm)
    moment = datetime.datetime.fromtimestamp(now).replace(
        hour=hour, minute=minute, second=0, microsecond=0
    )

    if moment.timestamp() <= now:
        moment += datetime.timedelta(days=1)

    return moment.timestamp()


class Scheduler:
    def __init__(self, path=None, clock=time.time):
        self.path = path or (jarvis_dir() / "tasks.json")
        self.clock = clock
        self._lock = threading.Lock()
        self._tasks: list[Task] = self._load()

    def _load(self) -> list[Task]:
        try:
            return [Task(**item) for item in json.loads(self.path.read_text("utf-8"))]
        except (OSError, ValueError, TypeError):
            return []

    def _save(self) -> None:
        self.path.write_text(json.dumps([asdict(t) for t in self._tasks]), "utf-8")

    def add(
        self,
        goal: str,
        *,
        in_seconds: float | None = None,
        at: str | None = None,
        every_seconds: float | None = None,
        daily_at: str | None = None,
        task_id: str | None = None,
    ) -> Task:
        if not goal.strip():
            raise ValueError("A task needs a goal")

        chosen = [x for x in (in_seconds, at, every_seconds, daily_at) if x is not None]

        if len(chosen) != 1:
            raise ValueError("Give exactly one of: in, at, every, daily")

        now = self.clock()
        task = Task(task_id or uuid.uuid4().hex[:6], goal.strip(), now)

        if in_seconds is not None:
            task.next_run = now + float(in_seconds)
        elif at is not None:
            task.next_run = _next_at(at, now)
        elif every_seconds is not None:
            if float(every_seconds) < 60:
                raise ValueError("Recurring tasks must be at least a minute apart")

            task.every = float(every_seconds)
            task.next_run = now + task.every
        else:
            task.daily_at = daily_at
            task.next_run = _next_at(daily_at, now)

        with self._lock:
            self._tasks = [t for t in self._tasks if t.id != task.id] + [task]
            self._save()

        return task

    def list(self) -> list[Task]:
        with self._lock:
            return sorted(self._tasks, key=lambda t: t.next_run)

    def cancel(self, task_id: str) -> bool:
        with self._lock:
            before = len(self._tasks)
            self._tasks = [t for t in self._tasks if t.id != task_id]
            self._save()

            return len(self._tasks) < before

    def due(self) -> list[Task]:
        now = self.clock()
        ready = []

        with self._lock:
            keep = []

            for task in self._tasks:
                if task.next_run > now:
                    keep.append(task)
                    continue

                ready.append(Task(**asdict(task)))

                if task.daily_at:
                    task.next_run = _next_at(task.daily_at, now)
                    keep.append(task)
                elif task.every:
                    task.next_run = now + task.every
                    keep.append(task)

            self._tasks = keep

            if ready:
                self._save()

        return ready


class SchedulerRunner:
    """Background thread that hands due tasks to `handler(task)`."""

    def __init__(self, scheduler: Scheduler, handler, interval: float = 2.0):
        self.scheduler = scheduler
        self.handler = handler
        self.interval = interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def tick(self) -> int:
        tasks = self.scheduler.due()

        for task in tasks:
            threading.Thread(target=self._run, args=(task,), daemon=True).start()

        return len(tasks)

    def _run(self, task: Task) -> None:
        try:
            self.handler(task)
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

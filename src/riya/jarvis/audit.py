"""Append-only record of everything the agent did."""

from __future__ import annotations

import json
import threading
import time

from .settings import jarvis_dir

_LIMIT = 2000


def _clip(value):
    if isinstance(value, str) and len(value) > _LIMIT:
        return value[:_LIMIT] + f"... [{len(value) - _LIMIT} more chars]"

    if isinstance(value, dict):
        return {k: _clip(v) for k, v in value.items() if k != "_image"}

    if isinstance(value, (list, tuple)):
        return [_clip(v) for v in value]

    return value


class AuditLog:
    def __init__(self, path=None):
        self.path = path or (jarvis_dir() / "audit.jsonl")
        self._lock = threading.Lock()

    def record(self, event: str, **data) -> None:
        entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": event}
        entry.update(_clip(data))

        line = json.dumps(entry, default=str)

        with self._lock:
            with open(self.path, "a", encoding="utf-8") as file:
                file.write(line + "\n")

    def tail(self, count: int = 20) -> list[dict]:
        if not self.path.exists():
            return []

        with open(self.path, "r", encoding="utf-8") as file:
            lines = file.readlines()[-count:]

        entries = []

        for line in lines:
            try:
                entries.append(json.loads(line))
            except ValueError:
                continue

        return entries

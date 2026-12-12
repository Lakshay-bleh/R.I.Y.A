"""Append-only audit log of everything the agent did.

One JSON object per line in ~/.riya/audit.jsonl. Secret-looking argument
values are redacted before they are written.
"""

from __future__ import annotations

import json
import re
import time

from riya.paths import riya_home

_SECRET = re.compile(r"(key|token|secret|password|passwd|authorization|auth)", re.I)


def redact(value, key: str = ""):
    if isinstance(value, dict):
        return {k: redact(v, k) for k, v in value.items()}

    if isinstance(value, (list, tuple)):
        return [redact(v, key) for v in value]

    if isinstance(value, str) and _SECRET.search(key):
        return "***"

    if isinstance(value, str):
        from riya.connect.secrets import scrub

        return scrub(value)

    return value


class AuditLog:
    def __init__(self, path=None):
        self.path = path

    def _path(self):
        return self.path or riya_home() / "audit.jsonl"

    def record(self, event: str, **fields) -> None:
        entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "event": event}
        entry.update(redact(fields))

        try:
            with open(self._path(), "a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, default=str) + "\n")

        except OSError:
            # Auditing must never take the agent down.
            pass

    def tail(self, count: int = 20) -> list[dict]:
        try:
            lines = self._path().read_text(encoding="utf-8").splitlines()

        except OSError:
            return []

        out = []

        for line in lines[-count:]:
            try:
                out.append(json.loads(line))

            except ValueError:
                continue

        return out

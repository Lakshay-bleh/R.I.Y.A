"""One line per voice turn in ~/.riya/voice.log, for debugging. Never audio."""

from __future__ import annotations

import json
import time

from riya.connect.secrets import scrub
from riya.paths import riya_home

MAX_BYTES = 512 * 1024


def log_turn(**fields) -> None:
    entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), **fields}
    path = riya_home() / "voice.log"

    try:
        if path.exists() and path.stat().st_size > MAX_BYTES:
            path.replace(path.with_suffix(".log.1"))

        with open(path, "a", encoding="utf-8") as handle:
            handle.write(scrub(json.dumps(entry, default=str)) + "\n")

    except OSError:
        pass  # a debug log must never break the assistant

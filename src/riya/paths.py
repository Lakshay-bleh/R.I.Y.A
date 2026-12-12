"""Where RIYA keeps its per-user files.

Resolved at call time (not import time) so tests and the daemon can point
RIYA_HOME somewhere else.
"""

import os
from pathlib import Path


def riya_home() -> Path:
    override = os.environ.get("RIYA_HOME")

    path = Path(override) if override else Path.home() / ".riya"
    path.mkdir(parents=True, exist_ok=True)

    return path


def write_text_atomic(path, text: str) -> None:
    """Write a file so a reader never sees half of it (replace a temp file in place)."""

    import os

    path = Path(path)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)

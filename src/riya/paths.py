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
    import threading

    path = Path(path)
    # One temp file per thread: two threads saving at once must not rename each other's file away.
    tmp = path.with_name(path.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    _retry_locked(lambda: os.replace(tmp, path))


def read_text(path) -> str:
    """Read a file written by write_text_atomic, waiting out a replace in progress."""

    return _retry_locked(lambda: Path(path).read_text(encoding="utf-8"))


def _retry_locked(action, tries: int = 50):
    # Windows refuses to replace a file another thread has open (and to open one
    # mid-replace) with PermissionError; the lock lasts only milliseconds.
    import time

    for _ in range(tries - 1):
        try:
            return action()

        except PermissionError:
            time.sleep(0.01)

    return action()

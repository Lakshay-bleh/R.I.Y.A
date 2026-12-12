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

    import threading
    import time

    path = Path(path)
    tmp = path.with_name(path.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8")

    for attempt in range(20):
        try:
            os.replace(tmp, path)

            return

        except PermissionError:
            # Windows refuses the swap while a reader has the file open.
            if attempt == 19:
                raise

            time.sleep(0.01)

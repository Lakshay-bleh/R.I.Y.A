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

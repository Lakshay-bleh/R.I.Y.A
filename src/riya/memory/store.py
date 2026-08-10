import json
import os
from pathlib import Path


RIYA_DIR = Path.home() / ".riya"
MEMORY_FILE = RIYA_DIR / "memory.json"

# Lets tests (and users) point memory storage somewhere else.
MEMORY_FILE_ENV = "RIYA_MEMORY_FILE"

STORE_VERSION = 1


def default_path():
    """Return the file memories are stored in."""

    override = os.environ.get(MEMORY_FILE_ENV)

    if override:
        return Path(override).expanduser()

    return MEMORY_FILE


def empty_store():
    """Return the contents of a store that holds nothing."""

    return {
        "version": STORE_VERSION,
        "memories": {},
    }


class MemoryStore:
    """Persists memory records as JSON on disk."""

    def __init__(self, path=None):
        if path is None:
            path = default_path()

        self.path = Path(path).expanduser()

    def load(self):
        """Return the stored data, or an empty store."""

        if not self.path.exists():
            return empty_store()

        try:
            with self.path.open("r") as file:
                data = json.load(file)

        except (json.JSONDecodeError, OSError):
            return empty_store()

        if not isinstance(data, dict):
            return empty_store()

        memories = data.get("memories")

        if not isinstance(memories, dict):
            return empty_store()

        return {
            "version": data.get("version", STORE_VERSION),
            "memories": memories,
        }

    def save(self, memories):
        """Write the given memory records to disk."""

        self.path.parent.mkdir(parents=True, exist_ok=True)

        data = {
            "version": STORE_VERSION,
            "memories": memories,
        }

        temporary = self.path.with_name(
            self.path.name + ".tmp"
        )

        with temporary.open("w") as file:
            json.dump(data, file, indent=4)

        os.replace(temporary, self.path)

    def clear(self):
        """Remove every stored memory."""

        self.save({})

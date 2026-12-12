#Handle persistent storage

from pathlib import Path
import json
import os


# RIYA's home (RIYA_HOME when set, so a second daemon or a test run never shares the real memories)
DEFAULT_MEMORY_DIR = (
    Path(os.environ.get("RIYA_HOME") or Path.home() / ".riya")
    / "memory"
)

DEFAULT_MEMORY_FILE = (
    DEFAULT_MEMORY_DIR
    / "memories.json"
)


class MemoryStore:

    def __init__(self, path=None):

        self.path = Path(
            path or DEFAULT_MEMORY_FILE
        ).expanduser()

        self._ensure_storage()

    def _ensure_storage(self):

        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        if not self.path.exists():

            self._write(
                {
                    "version": 1,
                    "memories": {},
                }
            )

    def _read(self) -> dict:

        if not self.path.exists():
            return {
                "version": 1,
                "memories": {},
            }

        try:

            content = self.path.read_text(
                encoding="utf-8"
            )

            if not content.strip():

                return {
                    "version": 1,
                    "memories": {},
                }

            data = json.loads(content)

        except (
            OSError,
            json.JSONDecodeError,
        ):

            return {
                "version": 1,
                "memories": {},
            }

        if not isinstance(data, dict):

            return {
                "version": 1,
                "memories": {},
            }

        if "memories" not in data:
            data["memories"] = {}

        return data

    def _write(self, data: dict):

        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        temporary = self.path.with_suffix(
            ".tmp"
        )

        temporary.write_text(
            json.dumps(
                data,
                indent=4,
                sort_keys=True,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        temporary.replace(self.path)

    def load(self) -> dict:

        return self._read()

    def save(self, memories: dict):

        data = {
            "version": 1,
            "memories": memories,
        }

        self._write(data)

    def clear(self):

        self._write(
            {
                "version": 1,
                "memories": {},
            }
        )
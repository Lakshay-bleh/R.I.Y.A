import pytest

from riya.memory.store import MEMORY_FILE_ENV


@pytest.fixture(autouse=True)
def isolated_memory_store(tmp_path, monkeypatch):
    """Point the default MemoryStore at a fresh file for every test.

    Without this a MemoryManager() built with no arguments would read
    and write the real ~/.riya/memory.json.
    """

    monkeypatch.setenv(
        MEMORY_FILE_ENV,
        str(tmp_path / "memory.json"),
    )

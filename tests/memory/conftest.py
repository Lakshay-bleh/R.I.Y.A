import pytest

from riya.memory import store


@pytest.fixture(autouse=True)
def isolated_memory_store(tmp_path, monkeypatch):
    """Point the default MemoryStore at a fresh file for every test.

    Without this a MemoryManager() built with no arguments would read
    and write the real ~/.riya/memory/memories.json.
    """

    monkeypatch.setattr(
        store,
        "DEFAULT_MEMORY_FILE",
        tmp_path / "memories.json",
    )

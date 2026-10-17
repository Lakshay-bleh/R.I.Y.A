import pytest

from riya.memory import store


@pytest.fixture(autouse=True)
def isolated_memory_store(tmp_path, monkeypatch):
    """Point the default MemoryStore at a fresh file for every test.

    Without this, any test that builds a MemoryManager() or a
    MemoryIntegration() with no store/manager injected reads and
    writes the real ~/.riya/memory/memories.json. That was previously
    only guarded for tests/memory/ — tests/ai/test_memory_integration.py
    and several tests/ai/test_chat.py cases build a bare
    MemoryIntegration(), and one of them calls memory.clear() first,
    so running the suite could silently wipe a user's real memories
    and leave test data behind in their place. This fixture is at the
    top level so every test directory is covered.
    """

    monkeypatch.setattr(
        store,
        "DEFAULT_MEMORY_FILE",
        tmp_path / "memories.json",
    )


@pytest.fixture(autouse=True)
def isolated_riya_home(tmp_path, monkeypatch):
    """Jarvis settings, audit log, tasks and screenshots live under RIYA_HOME."""

    monkeypatch.setenv("RIYA_HOME", str(tmp_path / "riya-home"))

    for variable in (
        "RIYA_BRAIN", "RIYA_MODEL", "RIYA_EFFORT", "RIYA_AUTONOMY",
        "RIYA_HA_URL", "RIYA_HA_TOKEN", "RIYA_USER_NAME", "RIYA_TTS_COMMAND",
    ):
        monkeypatch.delenv(variable, raising=False)

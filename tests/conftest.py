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
    """Keep RIYA's per-user files (audit log, secrets, connections,
    schedules, daemon token) out of the real ~/.riya during tests."""

    monkeypatch.setenv("RIYA_HOME", str(tmp_path / "riya-home"))
    # The model router plans for a fixed machine (the owner's laptop), not whatever runs the tests.
    monkeypatch.setenv("RIYA_HW_PROFILE", "this-laptop")

    for name in ("RIYA_FORCE_MODEL", "RIYA_FORCE_MODEL_HEAVY", "RIYA_FORCE_MODEL_LIGHT"):
        monkeypatch.delenv(name, raising=False)

    # Never let a developer's real keys or Ollama change what auto-pick does.
    for name in (
        "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
        "GEMINI_API_KEY", "GOOGLE_API_KEY", "RIYA_AI_PROVIDER", "RIYA_AI_MODEL",
        "RIYA_AI_BASE_URL", "RIYA_AI_API_KEY", "RIYA_AUTONOMOUS", "RIYA_OFFLINE", "RIYA_CLOUD",
        "RIYA_PLANNER_MODEL", "RIYA_PIPER_VOICE",
    ):
        monkeypatch.delenv(name, raising=False)

    yield

    # --offline sets the variable directly and installs a process-wide socket guard.
    import os

    from riya.local import policy

    policy.remove_guard()
    os.environ.pop("RIYA_OFFLINE", None)


@pytest.fixture(autouse=True)
def no_real_browser(monkeypatch):
    """open_url must never start the real default browser from a test (it would open windows on the owner's screen)."""

    monkeypatch.setattr("riya.wake.intents._chromium_for", lambda url: None)

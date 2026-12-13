import pytest

from riya.connect import secrets


@pytest.fixture(autouse=True)
def fernet_file_vault(monkeypatch):
    """CI has no keyring: force the encrypted-file path, in a temp RIYA_HOME (tests/conftest.py)."""

    monkeypatch.setattr(secrets, "_keyring", lambda: None)
    secrets._known.clear()

    yield

    secrets._known.clear()

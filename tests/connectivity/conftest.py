import pytest


class Fake:
    """A command runner that answers by command prefix and remembers every call."""

    def __init__(self, answers=None):
        self.answers = answers or {}
        self.calls = []

    def __call__(self, cmd, timeout=20, input=None, check=True):
        from riya.connectivity.base import ConnError

        self.calls.append(list(cmd))

        for prefix, out in self.answers.items():
            if " ".join(cmd).startswith(prefix):
                if isinstance(out, Exception):
                    raise out

                return out(cmd) if callable(out) else out

        raise ConnError(f"unexpected command: {cmd}")

    def ran(self, prefix: str) -> bool:
        return any(" ".join(c).startswith(prefix) for c in self.calls)


@pytest.fixture
def fake():
    return Fake


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("RIYA_HOME", str(tmp_path / "riya"))

    return tmp_path

import pytest


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("RIYA_HOME", str(tmp_path / "riya"))

    return tmp_path


class MemVault:
    def __init__(self):
        self.data = {}

    def set_secret(self, name, value):
        self.data[name] = value

    def get_secret(self, name):
        return self.data.get(name)

    def delete_secret(self, name):
        return self.data.pop(name, None) is not None

"""Config carries over across the JARVIS -> RIYA rename."""

import json

import pytest

from riya.core import config as config_module


@pytest.fixture
def config_at(tmp_path, monkeypatch):
    """Point the config module at a temp config.json."""

    path = tmp_path / "config.json"

    monkeypatch.setattr(config_module, "riya_dir", tmp_path)
    monkeypatch.setattr(config_module, "config_file", path)

    def write(data):
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    return write, path


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("stale", ["JARVIS", "Jarvis", "jarvis", "riya"])
def test_stale_product_name_is_migrated(config_at, stale):
    # A pre-rename install kept "prompt": "Jarvis" forever, because
    # load_config only ever filled in *missing* keys.
    write, path = config_at
    write({**config_module.DEFAULT_CONFIG, "prompt": stale})

    config_module.load_config()

    assert config_module.config["prompt"] == "RIYA"
    assert read(path)["prompt"] == "RIYA"


def test_custom_prompt_is_preserved(config_at):
    write, path = config_at
    write({**config_module.DEFAULT_CONFIG, "prompt": "boss"})

    config_module.load_config()

    assert config_module.config["prompt"] == "boss"
    assert read(path)["prompt"] == "boss"


def test_missing_keys_are_still_added(config_at):
    write, path = config_at
    write({"prompt": "boss"})

    config_module.load_config()

    for key in config_module.DEFAULT_CONFIG:
        assert key in config_module.config

    assert read(path)["prompt"] == "boss"


def test_default_config_uses_the_new_name():
    assert config_module.DEFAULT_CONFIG["prompt"] == "RIYA"

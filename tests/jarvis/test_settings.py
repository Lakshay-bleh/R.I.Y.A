import json
import sys

import pytest

from riya.jarvis.settings import (
    JarvisSettings,
    load_settings,
    redacted,
    save_setting,
    settings_path,
)


def test_defaults():
    settings = load_settings()

    assert settings.autonomy == "supervised"
    assert settings.model == settings.vision_model == settings.fast_model == "auto"
    assert "riya" in settings.wake_words


def test_file_overrides_defaults_and_env_overrides_file(monkeypatch):
    save_setting("autonomy", "autonomous")
    save_setting("max_steps", "7")

    assert load_settings().autonomy == "autonomous"
    assert load_settings().max_steps == 7

    monkeypatch.setenv("RIYA_AUTONOMY", "supervised")

    assert load_settings().autonomy == "supervised"


def test_list_and_bool_values_are_coerced():
    save_setting("wake_words", "riya, jarvis")
    save_setting("think", "on")

    settings = load_settings()

    assert settings.wake_words == ["riya", "jarvis"]
    assert settings.think is True


def test_invalid_values_are_rejected_and_not_saved():
    with pytest.raises(ValueError):
        save_setting("autonomy", "yolo")

    with pytest.raises(ValueError):
        save_setting("tool_mode", "magic")

    with pytest.raises(ValueError):
        save_setting("max_tools", "2")

    with pytest.raises(KeyError):
        save_setting("brain", "claude")  # there is no cloud brain

    with pytest.raises(KeyError):
        save_setting("nonsense", "1")

    assert not settings_path().exists()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_secrets_are_redacted_and_file_is_owner_only():
    save_setting("ha_token", "supersecret")

    assert redacted(load_settings())["ha_token"] == "********"
    assert "supersecret" in settings_path().read_text()
    assert oct(settings_path().stat().st_mode & 0o777) == "0o600"


def test_corrupt_file_falls_back_to_defaults():
    settings_path().parent.mkdir(parents=True, exist_ok=True)
    settings_path().write_text("{not json")

    assert load_settings() == JarvisSettings()


def test_unknown_keys_in_file_are_ignored():
    settings_path().parent.mkdir(parents=True, exist_ok=True)
    settings_path().write_text(json.dumps({"bogus": 1, "max_steps": 3}))

    assert load_settings().max_steps == 3

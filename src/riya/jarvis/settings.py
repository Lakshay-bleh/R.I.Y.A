"""Jarvis settings: defaults < ~/.riya/jarvis.json < environment."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, fields
from pathlib import Path


def riya_home() -> Path:
    """RIYA's data directory. RIYA_HOME overrides ~/.riya (used by tests)."""

    override = os.environ.get("RIYA_HOME")

    return Path(override) if override else Path.home() / ".riya"


def jarvis_dir() -> Path:
    path = riya_home() / "jarvis"
    path.mkdir(parents=True, exist_ok=True)

    return path


def settings_path() -> Path:
    return riya_home() / "jarvis.json"


# environment variable -> setting name
ENV_MAP = {
    "RIYA_BRAIN": "brain",
    "RIYA_MODEL": "model",
    "RIYA_EFFORT": "effort",
    "RIYA_AUTONOMY": "autonomy",
    "RIYA_HA_URL": "ha_url",
    "RIYA_HA_TOKEN": "ha_token",
    "RIYA_USER_NAME": "user_name",
    "RIYA_TTS_COMMAND": "tts_command",
}

SECRET_KEYS = {"ha_token"}


@dataclass
class JarvisSettings:
    # "auto" picks Claude when an API key is present, else the local model.
    brain: str = "auto"
    model: str = "claude-opus-5-5"
    # "" leaves the model's own default; otherwise low|medium|high|xhigh|max.
    effort: str = ""
    # Ask the API to retry safety-classifier refusals on another model.
    fallbacks: bool = True

    # supervised: dangerous tools ask first. autonomous: only the hard-confirm
    # set (power, door locks, ...) still asks.
    autonomy: str = "supervised"
    max_steps: int = 25
    max_tokens: int = 8000

    user_name: str = ""

    wake_words: list = field(
        default_factory=lambda: ["riya", "ria", "reya", "rhea", "riyah"]
    )
    follow_up_seconds: float = 8.0
    stt_model: str = "base.en"
    # Custom speech command; the text is written to its stdin.
    tts_command: str = ""
    speak_replies: bool = True

    ha_url: str = ""
    ha_token: str = ""

    # >0: every N minutes RIYA reviews the machine and speaks only if
    # something needs attention.
    proactive_minutes: int = 0

    def validate(self) -> None:
        if self.autonomy not in ("supervised", "autonomous"):
            raise ValueError("autonomy must be 'supervised' or 'autonomous'")

        if self.brain not in ("auto", "claude", "local"):
            raise ValueError("brain must be 'auto', 'claude' or 'local'")

        if self.effort not in ("", "low", "medium", "high", "xhigh", "max"):
            raise ValueError("effort must be low, medium, high, xhigh or max")

        if self.max_steps < 1:
            raise ValueError("max_steps must be at least 1")


def _coerce(current, text: str):
    if isinstance(current, bool):
        return text.strip().lower() in ("1", "true", "yes", "on")

    if isinstance(current, int):
        return int(text)

    if isinstance(current, float):
        return float(text)

    if isinstance(current, list):
        return [part.strip() for part in text.split(",") if part.strip()]

    return text


def load_settings() -> JarvisSettings:
    settings = JarvisSettings()
    known = {f.name for f in fields(JarvisSettings)}
    path = settings_path()

    if path.exists():
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            stored = {}

        for key, value in stored.items():
            if key in known:
                setattr(settings, key, value)

    for variable, key in ENV_MAP.items():
        if os.environ.get(variable):
            setattr(
                settings,
                key,
                _coerce(getattr(settings, key), os.environ[variable]),
            )

    settings.validate()

    return settings


def save_setting(key: str, text: str) -> JarvisSettings:
    """Persist one setting. The file is created owner-only: it can hold tokens."""

    known = {f.name for f in fields(JarvisSettings)}

    if key not in known:
        raise KeyError(f"Unknown setting '{key}'")

    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        stored = {}

    stored[key] = _coerce(getattr(JarvisSettings(), key), text)

    candidate = JarvisSettings(**{
        k: v for k, v in stored.items() if k in known
    })
    candidate.validate()

    path.write_text(json.dumps(stored, indent=2), encoding="utf-8")

    try:
        os.chmod(path, 0o600)
    except OSError:
        pass

    return load_settings()


def redacted(settings: JarvisSettings) -> dict:
    data = {f.name: getattr(settings, f.name) for f in fields(settings)}

    for key in SECRET_KEYS:
        if data.get(key):
            data[key] = "********"

    return data

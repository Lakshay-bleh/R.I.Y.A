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
    "RIYA_MODEL": "model",
    "RIYA_VISION_MODEL": "vision_model",
    "RIYA_FAST_MODEL": "fast_model",
    "RIYA_AUTONOMY": "autonomy",
    "RIYA_HA_URL": "ha_url",
    "RIYA_HA_TOKEN": "ha_token",
    "RIYA_USER_NAME": "user_name",
    "RIYA_TTS_COMMAND": "tts_command",
}

SECRET_KEYS = {"ha_token", "mail_password", "calendar_password"}


@dataclass
class JarvisSettings:
    # Models are chosen automatically from what is installed locally, the
    # biggest that fits this machine. Name one to override ("auto" = choose).
    model: str = "auto"
    vision_model: str = "auto"
    fast_model: str = "auto"
    # Extra model servers to probe, beyond the usual local ports.
    servers: list = field(default_factory=list)
    # Extra folders to scan for .gguf files.
    model_dirs: list = field(default_factory=list)
    # Context window; 0 = choose from memory and the model's limit.
    num_ctx: int = 0
    # Let reasoning models think before answering (slower, often better).
    think: bool = False
    # auto | native | schema: how tools are called (see brain.ChatBrain).
    tool_mode: str = "auto"
    # Tools shown to the model per request; small models do better with fewer.
    max_tools: int = 20

    # The browser RIYA drives: path or name of Chrome/Chromium/Edge ("" = find one),
    # "auto" shows a window when there is a display, and the debugging port.
    browser: str = ""
    browser_headless: str = "auto"
    browser_port: int = 9222

    # supervised: dangerous tools ask first. autonomous: only the hard-confirm
    # set (power, door locks, ...) still asks.
    autonomy: str = "supervised"
    max_steps: int = 25
    max_tokens: int = 1024

    user_name: str = ""

    wake_words: list = field(
        default_factory=lambda: ["riya", "ria", "reya", "rhea", "riyah"]
    )
    follow_up_seconds: float = 8.0
    # Speech recognition: "auto" picks by hardware (tiny/base on weak CPUs,
    # large on a GPU). `wake_model` is the cheap one that listens for "Riya".
    stt_model: str = "auto"
    wake_model: str = "tiny.en"
    language: str = "en"
    # Piper neural voice (.onnx). Empty = look in ~/.riya/voices, else the OS voice.
    piper_voice: str = ""
    # Custom speech command; the text is written to its stdin.
    tts_command: str = ""
    speak_replies: bool = True
    # Talking over RIYA stops her and she listens. Works best with headphones;
    # on loudspeakers she learns her own echo level first.
    barge_in: bool = True

    ha_url: str = ""
    ha_token: str = ""

    # Mail (IMAP to read, SMTP to send): "host" or "host:port"; 993 and 465 use TLS.
    mail_imap: str = ""
    mail_smtp: str = ""
    mail_user: str = ""
    mail_password: str = ""
    mail_from: str = ""
    # CalDAV calendar (Nextcloud, Radicale, iCloud...). Empty = a local calendar file.
    calendar_url: str = ""
    calendar_user: str = ""
    calendar_password: str = ""

    # >0: every N minutes RIYA reviews the machine and speaks only if
    # something needs attention.
    proactive_minutes: int = 0

    def validate(self) -> None:
        if self.autonomy not in ("supervised", "autonomous"):
            raise ValueError("autonomy must be 'supervised' or 'autonomous'")

        if self.tool_mode not in ("auto", "native", "schema"):
            raise ValueError("tool_mode must be 'auto', 'native' or 'schema'")

        if self.max_tools < 4:
            raise ValueError("max_tools must be at least 4")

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

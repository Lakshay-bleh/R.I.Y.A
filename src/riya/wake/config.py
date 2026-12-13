"""Wake-word and popup settings (~/.riya/wake.json)."""

from __future__ import annotations

import json

from riya.paths import riya_home, write_text_atomic

DEFAULTS = {
    "enabled": True,          # listen for the wake word while the daemon runs (needs voice models)
    "paused": False,          # the "mic paused" switch: closes the microphone completely
    "sensitivity": 0.5,       # 0 (strict) .. 1 (eager)
    "follow_up_seconds": 8,   # keep listening for a next command, without the wake word
    "popup_hotkey": "<Super>r",
    "speak": True,            # speak answers aloud
    "chime": True,
    "stt_model": "auto",      # faster-whisper model for commands: "auto" = small (any language) with a GPU, base without one
    "languages": "auto",      # languages understood: "auto" (any), "en", or a list like "en,hi"
    "autonomy": "ask",        # "ask" = check with me first (default); "auto" = work on its own, with spoken approval for anything irreversible
    "voice_model": "",        # small local model for voice requests that need the agent ("" = pick a small one)
}


def load() -> dict:
    try:
        data = json.loads((riya_home() / "wake.json").read_text(encoding="utf-8"))

    except (OSError, ValueError):
        data = {}

    if data.get("stt_model") == "base.en" and "languages" not in data:
        data.pop("stt_model")  # 1.4 saved its English-only default; 1.5 understands every language

    return {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}


def has_gpu() -> bool:
    try:
        import ctranslate2

        return ctranslate2.get_cuda_device_count() > 0

    except Exception:
        return False


def command_model(settings: dict | None = None, gpu=has_gpu) -> str:
    """The speech model for commands. Measured on a GTX 1650 for a 3-4 s command: small 1.0-1.2 s (GPU),
    base 0.4 s (GPU) but it writes Hindi in Urdu script; on a busy CPU small takes ~2.5 s, base ~1.5 s."""

    settings = settings or load()
    chosen = settings.get("stt_model") or "auto"

    if chosen != "auto":
        return chosen

    from riya.local.profiles import effective_machine

    machine = effective_machine()

    if not machine.profile or gpu is not has_gpu:
        # the speech library's own check for a usable card (or one a caller supplied) beats nvidia-smi
        if gpu() and machine.vram_gb < 2:
            machine.vram_gb = 4.0  # a card exists that nvidia-smi did not report; assume a small one
        elif not gpu():
            machine.vram_gb = 0.0

    from riya.local.router import stt_model

    return stt_model(machine, english_only=settings.get("languages") == "en")


def save(**changes) -> dict:
    data = {**load(), **{k: v for k, v in changes.items() if k in DEFAULTS}}

    if data["autonomy"] not in ("ask", "auto"):
        raise ValueError('autonomy must be "ask" or "auto"')

    if not 0.0 <= float(data["sensitivity"]) <= 1.0:
        raise ValueError("sensitivity must be between 0 and 1")

    write_text_atomic(riya_home() / "wake.json", json.dumps(data, indent=2))

    return data

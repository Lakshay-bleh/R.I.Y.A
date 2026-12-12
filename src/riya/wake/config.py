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
    "stt_model": "base.en",   # faster-whisper model for commands (tiny.en is faster, small.en is more accurate)
    "voice_model": "",        # small local model for voice requests that need the agent ("" = pick a small one)
}


def load() -> dict:
    try:
        data = json.loads((riya_home() / "wake.json").read_text(encoding="utf-8"))

    except (OSError, ValueError):
        data = {}

    return {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}


def save(**changes) -> dict:
    data = {**load(), **{k: v for k, v in changes.items() if k in DEFAULTS}}

    if not 0.0 <= float(data["sensitivity"]) <= 1.0:
        raise ValueError("sensitivity must be between 0 and 1")

    write_text_atomic(riya_home() / "wake.json", json.dumps(data, indent=2))

    return data

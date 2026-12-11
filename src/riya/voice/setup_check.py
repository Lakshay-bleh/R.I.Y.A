"""Pick the offline wake-word detector if it is installed and its model is present."""

from __future__ import annotations

import os

from riya.voice.stt import WAKE_ALIASES, VoskWakeWord


def make_wake_detector(wake_words: list[str]):
    """A Vosk keyword spotter, or None (the assistant then falls back to the speech recogniser)."""

    try:
        import vosk  # noqa: F401

        from riya.local.voice_setup import vosk_path

        path = os.environ.get("RIYA_VOSK_MODEL") or vosk_path()

        if not os.path.isdir(path):
            return None

        words = []

        for wake in wake_words:
            words.extend(WAKE_ALIASES.get(wake.lower(), [wake.lower()]))

        return VoskWakeWord(words, model_path=path)

    except Exception:
        return None

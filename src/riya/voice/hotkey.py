"""Push-to-talk: block until a global hotkey is pressed."""

from __future__ import annotations

import threading

from riya.voice.errors import VoiceUnavailable


def to_pynput(combo: str) -> str:
    """'ctrl+alt+space' -> '<ctrl>+<alt>+<space>'."""

    keys = []

    for part in combo.lower().split("+"):
        part = part.strip()
        keys.append(part if len(part) == 1 else f"<{part}>")

    return "+".join(keys)


def make_hotkey_wait(combo: str, listener_factory=None):
    event = threading.Event()

    if listener_factory is None:
        try:
            from pynput import keyboard

        except ImportError as error:
            raise VoiceUnavailable("Push-to-talk needs pynput.") from error

        listener_factory = keyboard.GlobalHotKeys

    listener = listener_factory({to_pynput(combo): event.set})
    listener.start()

    def wait() -> None:
        event.clear()
        event.wait()

    return wait

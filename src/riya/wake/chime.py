"""The little sound that says "I heard you"."""

from __future__ import annotations

import math
import struct
import wave

from riya.paths import riya_home


def make_chime(path, rate: int = 22050) -> None:
    """Two soft rising tones, generated (no audio file ships with RIYA)."""

    frames = bytearray()

    for freq, length in ((660.0, 0.11), (880.0, 0.16)):
        count = int(rate * length)

        for i in range(count):
            envelope = min(1.0, i / (rate * 0.01)) * (1.0 - i / count) ** 1.5
            frames += struct.pack("<h", int(9000 * envelope * math.sin(2 * math.pi * freq * i / rate)))

    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(bytes(frames))


def chime_path():
    path = riya_home() / "chime.wav"

    if not path.exists():
        make_chime(path)

    return path


def play_chime(play=None) -> bool:
    from riya.voice.tts import play_audio

    try:
        return (play or play_audio)(str(chime_path()))

    except Exception:
        return False

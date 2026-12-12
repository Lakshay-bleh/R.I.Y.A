"""The wake-word detector: a cheap loudness gate in front of Vosk's keyword grammar.

Silence costs almost nothing: blocks only reach the recogniser while something
loud is being said (plus a short run-up and tail). The recogniser is limited to
a tiny grammar: the wake word, "hey", a list of look-alike words (so that
"Korea" or "area" is recognised as itself instead of being forced into
"Riya"), and [unk] for everything else. Nothing is stored: audio lives in
memory for the length of one utterance and is dropped.
"""

from __future__ import annotations

import json
from array import array
from collections import deque

RATE = 16000
BLOCK = 1600  # 100 ms of 16-bit samples, 3200 bytes
BLOCK_BYTES = BLOCK * 2

# What the small English model hears when someone says "Riya" (it has no "riya" entry).
TARGETS = ("ria", "rhea")
GREETING = ("hey", "hi", "okay")

# Look-alikes. Tuned against synthesised speech: with these in the grammar, ordinary
# words and names that sound similar are not mistaken for the wake word.
# Words like "real", "rear" and "radio" are deliberately NOT here: they sit so close to "Riya open ..." /
# "Riya remind ..." that they swallowed the wake word when a command followed it.
DECOYS = ("korea", "area", "reality", "aria", "arya", "mariah", "mario", "leah", "lia", "mia", "ready",
          "really", "sofia", "ryan", "yeah", "dear", "diary", "serious", "yearly", "idea", "hearing")


# What a lone "Riya" turns into in the small model. Only checked further (never woken on directly) when one
# of these opens the utterance, so "Korea" in the middle of a sentence still never wakes anything.
LOOKALIKES = ("korea", "area", "aria", "arya", "leah", "lia", "mia", "ready", "idea", "dear")


def rms(block: bytes) -> float:
    """Loudness of a 16-bit block (every 4th sample is plenty for a gate)."""

    samples = array("h")
    samples.frombytes(block[: len(block) // 2 * 2])
    sampled = samples[::4]

    if not sampled:
        return 0.0

    return (sum(s * s for s in sampled) / len(sampled)) ** 0.5


class WakeDetector:
    """feed() blocks of PCM. It returns the utterance (bytes) when it contained the
    wake word, else None. The utterance may already include the command ("Riya, what's
    my battery"); the caller decides whether more listening is needed."""

    def __init__(self, recognizer, targets=TARGETS, sensitivity: float = 0.5, min_rms: float = 120.0,
                 hangover_blocks: int = 8, preroll_blocks: int = 15, max_utterance_blocks: int = 150,
                 calibration_blocks: int = 8):
        self.recognizer = recognizer
        self.targets = {w.lower() for w in targets}
        self.sensitivity = max(0.0, min(1.0, float(sensitivity)))
        self.min_rms = min_rms
        self.hangover_blocks, self.max_utterance_blocks = hangover_blocks, max_utterance_blocks
        self.floor = min_rms
        self.calibrating = calibration_blocks
        self._calibration: list[float] = []
        self._open = 0
        self._preroll: deque[bytes] = deque(maxlen=preroll_blocks)
        self._utterance = bytearray()
        self.fed_blocks = 0
        self.total_blocks = 0
        self.last_hit: dict = {}  # what the last wake looked like (words and confidence; never audio)
        self.verify = None        # verify(pcm) -> bool: a second opinion from the full speech model (set by the service)
        self.verified = 0

    @property
    def threshold(self) -> float:
        # more sensitive = the gate opens for quieter sounds
        return max(self.min_rms, self.floor * (2.2 - 1.2 * self.sensitivity))

    @property
    def min_confidence(self) -> float:
        return max(0.05, 0.55 - 0.5 * self.sensitivity)  # 0.30 by default

    def _track_floor(self, level: float) -> None:
        """Follow the room's background noise: down fast, up slowly (speech must not raise it much)."""

        if level < self.floor:
            self.floor = 0.9 * self.floor + 0.1 * level
        else:
            self.floor = min(level, self.floor * 1.003)

        self.floor = max(self.floor, self.min_rms * 0.5)

    def feed(self, block: bytes) -> bytes | None:
        self.total_blocks += 1
        level = rms(block)

        if self.calibrating > 0:
            # the first moments just measure the room (a noisy laptop mic can sit at 1000+)
            self._calibration.append(level)
            self.calibrating -= 1

            if self.calibrating == 0:
                self.floor = max(self.min_rms * 0.5, sorted(self._calibration)[len(self._calibration) // 2])

            return None

        self._track_floor(level)

        if self._open == 0 and level < self.threshold:
            self._preroll.append(block)

            return None

        if self._open == 0:
            for old in self._preroll:
                self._take(old)

            self._preroll.clear()

        self._open = self.hangover_blocks if level >= self.threshold else self._open - 1
        hit = self._take(block)

        if hit is None and (self._open == 0 or len(self._utterance) >= self.max_utterance_blocks * BLOCK_BYTES):
            hit = self._finish()

        if hit is not None or self._open == 0:
            self._reset()

        return hit

    def _take(self, block: bytes) -> bytes | None:
        self.fed_blocks += 1
        self._utterance += block

        if self.recognizer.AcceptWaveform(block):
            return self._utterance_if(json.loads(self.recognizer.Result()))

        return None

    def _finish(self) -> bytes | None:
        return self._utterance_if(json.loads(self.recognizer.FinalResult()))

    def _utterance_if(self, result: dict) -> bytes | None:
        words = result.get("result") or []
        found = any(item.get("word") in self.targets and float(item.get("conf", 1.0)) >= self.min_confidence for item in words)

        if not words:
            found = bool(self.targets & set((result.get("text") or "").split()))

        if not found and self.verify is not None:
            # Said on its own, "Riya" usually comes out of the small model as "Korea" or "area". When a
            # look-alike opens the utterance, ask the full speech model (first 2.5 s only) what was said.
            spoken = [item.get("word") for item in words] or (result.get("text") or "").split()
            first = next((w for w in spoken if w not in GREETING), "")

            if first in LOOKALIKES or (first in self.targets):
                try:
                    found = bool(self.verify(bytes(self._utterance[: int(2.5 * RATE) * 2])))
                except Exception:
                    found = False

                self.verified += 1

        if found:
            self.last_hit = {"words": [(i.get("word"), round(float(i.get("conf", 1.0)), 2)) for i in words],
                             "seconds": round(len(self._utterance) / 2 / RATE, 1), "floor": round(self.floor), "threshold": round(self.threshold)}

        return bytes(self._utterance) if found else None

    def _reset(self) -> None:
        self._open = 0
        self._utterance = bytearray()
        reset = getattr(self.recognizer, "Reset", None)

        if reset:
            reset()


def build_recognizer(model_path: str, targets=TARGETS, decoys=DECOYS):
    from vosk import KaldiRecognizer, Model, SetLogLevel

    SetLogLevel(-1)
    grammar = json.dumps(sorted(set(targets) | set(GREETING) | set(decoys)) + ["[unk]"])
    recognizer = KaldiRecognizer(Model(model_path), RATE, grammar)
    recognizer.SetWords(True)

    return recognizer


class SpeechVAD:
    """Is this block speech? WebRTC's voice-activity detector (when installed), but only
    counted when the block is also clearly above the room's noise, because on a noisy
    laptop microphone the detector alone calls everything speech."""

    def __init__(self, floor_fn=lambda: 0.0, min_rms: float = 120.0, factor: float = 1.5, aggressiveness: int = 2, vad=None):
        self.floor_fn, self.min_rms, self.factor = floor_fn, min_rms, factor
        self._vad = vad

        if vad is None:
            try:
                import webrtcvad

                self._vad = webrtcvad.Vad(aggressiveness)

            except Exception:
                self._vad = None

    def __call__(self, block: bytes) -> bool:
        loud = rms(block) >= max(self.min_rms, self.floor_fn() * self.factor)

        if not loud or self._vad is None:
            return loud

        frame = 480 * 2  # 30 ms at 16 kHz

        try:
            voiced = sum(1 for i in range(0, len(block) - frame + 1, frame) if self._vad.is_speech(block[i:i + frame], RATE))

        except Exception:
            return loud

        return voiced >= 1

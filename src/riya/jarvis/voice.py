"""Voice: wake word, listening, speaking, and the spoken conversation loop.

Everything that needs hardware (microphone, speakers, a speech model) sits
behind small seams (Listener, Transcriber, Speaker) so the logic around them
-- wake words, silence detection, spoken confirmation, the session state
machine -- is plain code that runs and tests without any audio device.
"""

from __future__ import annotations

import difflib
import os
import re
import shlex
import subprocess
import threading
import time
from array import array
from typing import Iterable

# ----------------------------------------------------------------------
# text helpers
# ----------------------------------------------------------------------

_GREETING = r"(?:hey|hi|hello|ok|okay|yo)"
_WAKE_RE = re.compile(
    rf"^\W*(?:{_GREETING}\W+)?(\w+)\W*(.*)$", re.I | re.S
)
_SLEEP = re.compile(
    r"\b(stop listening|go to sleep|goodbye|good bye|that'?s all|standby)\b", re.I
)
_YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "confirm", "confirmed",
        "affirmative", "proceed"}
_YES_PHRASES = ("go ahead", "do it", "please do", "that's fine", "sounds good")
_NO = {"no", "nope", "nah", "cancel", "stop", "negative", "don't", "dont", "never"}
_NO_PHRASES = ("never mind", "do not", "don't do")


def match_wake(text: str, wake_words, cutoff: float = 0.8) -> tuple[bool, str]:
    """Is `text` addressed to RIYA? Returns (matched, the rest of the sentence).

    Tolerates the way speech recognition mangles a short name ("ria",
    "rhea", "riya,") and an optional greeting in front.
    """

    found = _WAKE_RE.match(text.strip())

    if not found:
        return False, ""

    word = found.group(1).lower()
    names = [w.lower() for w in wake_words]

    if word in names or difflib.get_close_matches(word, names, n=1, cutoff=cutoff):
        return True, found.group(2).strip()

    return False, ""


def is_sleep_phrase(text: str) -> bool:
    # Short utterances only: "say goodbye to mom" is a command, not "goodbye".
    return len(text.split()) <= 4 and bool(_SLEEP.search(text))


def parse_yes_no(text: str | None) -> bool | None:
    if not text:
        return None

    lowered = text.lower()
    words = set(re.findall(r"[a-z']+", lowered))

    if words & _NO or any(p in lowered for p in _NO_PHRASES):
        return False

    if words & _YES or any(p in lowered for p in _YES_PHRASES):
        return True

    return None


_MARKDOWN = re.compile(r"[*_`#>|~]+|\[([^\]]*)\]\([^)]*\)")
_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️]")


def clean_for_speech(text: str, max_chars: int = 600) -> str:
    text = _MARKDOWN.sub(lambda m: m.group(1) or "", text)
    text = _EMOJI.sub("", text)
    text = " ".join(text.split())

    if len(text) <= max_chars:
        return text

    cut = text[:max_chars]
    stop = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))

    return cut[: stop + 1] if stop > 80 else cut.rstrip() + "..."


# ----------------------------------------------------------------------
# speaking
# ----------------------------------------------------------------------

def plan_speech(system: str, have, text: str, custom: str = ""):
    """Pick a text-to-speech backend. Returns (args, stdin, env) or None."""

    if custom:
        return shlex.split(custom), text, None

    if system == "mac" and have("say"):
        return ["say"], text, None

    if system == "windows":
        shell = "pwsh" if have("pwsh") else "powershell"
        script = (
            "Add-Type -AssemblyName System.Speech;"
            "(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak($env:RIYA_SAY)"
        )
        return [shell, "-NoProfile", "-Command", script], None, {"RIYA_SAY": text}

    if system == "linux":
        for command in ("espeak-ng", "espeak"):
            if have(command):
                return [command, "--stdin"], text, None

        if have("spd-say"):
            return ["spd-say", "-w", "--", text], None, None

    return None


class Speaker:
    def __init__(self, custom_command: str = ""):
        self.custom = custom_command
        self._process: subprocess.Popen | None = None
        # A reminder firing mid-answer waits its turn instead of cutting
        # the answer off.
        self._lock = threading.Lock()

    @staticmethod
    def _system() -> str:
        from riya.tools.builtin.desktop import current_os

        return current_os()

    @staticmethod
    def _have(command: str) -> bool:
        from riya.tools.builtin.desktop import have

        return have(command)

    def available(self) -> bool:
        return plan_speech(self._system(), self._have, "x", self.custom) is not None

    def speak(self, text: str, block: bool = True) -> bool:
        text = clean_for_speech(text)

        if not text:
            return False

        plan = plan_speech(self._system(), self._have, text, self.custom)

        if plan is None:
            return False

        args, stdin, env = plan

        with self._lock:
            self._process = subprocess.Popen(
                args,
                stdin=subprocess.PIPE if stdin is not None else None,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                text=True,
                env={**os.environ, **env} if env else None,
            )

            if stdin is not None:
                try:
                    self._process.stdin.write(stdin)
                    self._process.stdin.close()
                except OSError:
                    pass

            if block:
                self._process.wait()

        return True

    def stop(self) -> None:
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()

        self._process = None


# ----------------------------------------------------------------------
# listening
# ----------------------------------------------------------------------

def rms(chunk: bytes) -> float:
    samples = array("h")
    samples.frombytes(chunk[: len(chunk) - len(chunk) % 2])

    if not samples:
        return 0.0

    return (sum(x * x for x in samples) / len(samples)) ** 0.5


def segment_utterance(
    chunks: Iterable[bytes],
    rate: int = 16000,
    *,
    threshold: float = 500.0,
    silence_s: float = 0.8,
    max_s: float = 15.0,
    min_speech_s: float = 0.25,
    idle_timeout_s: float | None = None,
    pre_roll: int = 4,
) -> bytes | None:
    """Cut one spoken phrase out of a stream of 16-bit mono PCM chunks.

    Waits for the level to rise above `threshold`, keeps recording until
    `silence_s` of quiet (or `max_s`), and returns the audio. Returns None
    if the stream ends, or `idle_timeout_s` passes, without any speech.
    """

    history: list[bytes] = []
    captured: list[bytes] = []
    started = False
    quiet = 0.0
    speech = 0.0
    total = 0.0
    idle = 0.0

    for chunk in chunks:
        length = len(chunk) / 2 / rate
        loud = rms(chunk) >= threshold

        if not started:
            history.append(chunk)
            history = history[-pre_roll:]
            idle += length

            if loud:
                started = True
                captured = list(history)
                speech = length
                total = length * len(captured)
            elif idle_timeout_s is not None and idle >= idle_timeout_s:
                return None

            continue

        captured.append(chunk)
        total += length

        if loud:
            quiet = 0.0
            speech += length
        else:
            quiet += length

        if quiet >= silence_s or total >= max_s:
            break

    if not started or speech < min_speech_s:
        return None

    return b"".join(captured)


def voice_requirements() -> list[str]:
    """Names of missing optional packages needed for microphone input."""

    missing = []

    for module, package in (("sounddevice", "sounddevice"),
                            ("faster_whisper", "faster-whisper"),
                            ("numpy", "numpy")):
        try:
            __import__(module)
        except Exception:
            missing.append(package)

    return missing


class WhisperTranscriber:
    """Offline speech-to-text (faster-whisper). Audio never leaves the machine."""

    def __init__(self, model: str = "base.en"):
        self.model_name = model
        self._model = None

    def transcribe(self, pcm: bytes, rate: int = 16000) -> str:
        import numpy as np

        if self._model is None:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(self.model_name, compute_type="int8")

        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        language = "en" if self.model_name.endswith(".en") else None
        segments, _ = self._model.transcribe(
            audio, language=language, beam_size=1, vad_filter=True
        )

        return " ".join(segment.text.strip() for segment in segments).strip()


class MicListener:
    """Microphone -> speech segmentation -> transcript."""

    def __init__(self, transcriber, rate: int = 16000, block_ms: int = 30):
        self.transcriber = transcriber
        self.rate = rate
        self.block = int(rate * block_ms / 1000)
        self.threshold = 500.0

    def _chunks(self):
        import sounddevice

        with sounddevice.RawInputStream(
            samplerate=self.rate, channels=1, dtype="int16", blocksize=self.block
        ) as stream:
            while True:
                data, _ = stream.read(self.block)
                yield bytes(data)

    def calibrate(self, seconds: float = 0.6) -> None:
        """Set the speech threshold from the room's background noise."""

        levels = []
        elapsed = 0.0

        for chunk in self._chunks():
            levels.append(rms(chunk))
            elapsed += len(chunk) / 2 / self.rate

            if elapsed >= seconds:
                break

        self.threshold = max(300.0, 3.0 * (sum(levels) / len(levels)))

    def listen(self, timeout: float | None = None) -> str | None:
        pcm = segment_utterance(
            self._chunks(), self.rate, threshold=self.threshold, idle_timeout_s=timeout
        )

        if pcm is None:
            return None

        return self.transcriber.transcribe(pcm, self.rate) or None


# ----------------------------------------------------------------------
# the conversation
# ----------------------------------------------------------------------

def describe_action(tool, arguments: dict) -> str:
    detail = ", ".join(f"{k} {v}" for k, v in arguments.items())
    name = tool.name.replace(".", " ").replace("_", " ")

    return f"{name} {detail}".strip()


class VoiceSession:
    """Wake word -> command -> agent -> spoken answer.

    After an answer RIYA stays attentive for `follow_up_s` seconds, so a
    conversation does not need the wake word on every sentence.
    """

    def __init__(
        self,
        agent,
        listener,
        speaker,
        *,
        wake_words,
        follow_up_s: float = 8.0,
        clock=time.monotonic,
        on_text=None,
    ):
        self.agent = agent
        self.listener = listener
        self.speaker = speaker
        self.wake_words = list(wake_words)
        self.follow_up_s = follow_up_s
        self.clock = clock
        self.on_text = on_text
        self.stopped = threading.Event()
        self._attentive_until = 0.0

    def _say(self, text: str) -> None:
        if self.on_text:
            self.on_text(text)

        self.speaker.speak(text)

    def _confirm(self, tool, arguments) -> bool:
        question = f"Shall I {describe_action(tool, arguments)}?"

        for _ in range(2):
            self._say(question)
            answer = parse_yes_no(self.listener.listen(timeout=8))

            if answer is not None:
                return answer

        self._say("I'll take that as a no.")

        return False

    def handle(self, heard: str | None) -> str:
        """Process one heard phrase. Returns what happened (for tests/logs)."""

        if not heard:
            return "silence"

        attentive = self.clock() < self._attentive_until
        woke, command = match_wake(heard, self.wake_words)

        if not woke and not attentive:
            return "ignored"

        if not woke:
            command = heard.strip()

        if is_sleep_phrase(command or heard):
            self._attentive_until = 0.0
            self._say("Standing by.")
            return "sleep"

        if not command:
            self._attentive_until = self.clock() + self.follow_up_s
            self._say("Yes?")
            return "woke"

        previous = self.agent.confirm
        self.agent.confirm = self._confirm

        try:
            result = self.agent.run(command)
            answer = result.answer or "Done."
        except Exception:
            answer = "Sorry, something went wrong with that."
        finally:
            self.agent.confirm = previous

        self._say(answer)
        self._attentive_until = self.clock() + self.follow_up_s

        return "answered"

    def run(self) -> None:
        while not self.stopped.is_set():
            self.handle(self.listener.listen(timeout=1.0))

    def stop(self) -> None:
        self.stopped.set()

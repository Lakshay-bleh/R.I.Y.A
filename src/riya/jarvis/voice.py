"""Voice: wake word, listening, speaking, and the spoken conversation loop.

Everything that needs hardware (microphone, speakers, a speech model) sits
behind small seams (Listener, Transcriber, Speaker) so the logic around them
-- wake words, silence detection, spoken confirmation, the session state
machine -- is plain code that runs and tests without any audio device.
"""

from __future__ import annotations

import difflib
import itertools
import os
import queue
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


def find_piper_voice(configured: str = "") -> str:
    """Path of a Piper voice (.onnx): the configured one, else ~/.riya/voices."""

    if configured and os.path.isfile(configured):
        return configured

    from .settings import riya_home

    voices = sorted((riya_home() / "voices").glob("*.onnx"))

    return str(voices[0]) if voices else ""


def plan_playback(system: str, have, wav: str):
    """(args, env) that play a wav file, or None."""

    if system == "mac" and have("afplay"):
        return ["afplay", wav], None

    if system == "windows":
        shell = "pwsh" if have("pwsh") else "powershell"
        return [shell, "-NoProfile", "-Command",
                "(New-Object Media.SoundPlayer $env:RIYA_WAV).PlaySync()"], {"RIYA_WAV": wav}

    for player in (["paplay"], ["aplay", "-q"], ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"]):
        if have(player[0]):
            return player + [wav], None

    return None


class Speaker:
    """Text to speech. Neural Piper voice if installed, else the OS voice."""

    def __init__(self, custom_command: str = "", piper_voice: str = ""):
        self.custom = custom_command
        self.piper_voice = piper_voice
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

    def _piper(self) -> tuple[str, str] | None:
        if self.custom:
            return None

        voice = find_piper_voice(self.piper_voice)
        binary = "piper" if self._have("piper") else ""

        if voice and binary and plan_playback(self._system(), self._have, "x.wav"):
            return binary, voice

        return None

    def available(self) -> bool:
        return self._piper() is not None or (
            plan_speech(self._system(), self._have, "x", self.custom) is not None
        )

    def _run(self, args, stdin=None, env=None, block=True) -> None:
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

    def _speak_piper(self, text: str, binary: str, voice: str) -> bool:
        import tempfile

        handle, wav = tempfile.mkstemp(suffix=".wav")
        os.close(handle)

        try:
            self._run([binary, "--model", voice, "--output_file", wav], stdin=text)
            player = plan_playback(self._system(), self._have, wav)

            if player is None or not os.path.getsize(wav):
                return False

            self._run(player[0], env=player[1])

            return True
        finally:
            try:
                os.unlink(wav)
            except OSError:
                pass

    def speak(self, text: str, block: bool = True) -> bool:
        text = clean_for_speech(text)

        if not text:
            return False

        with self._lock:
            piper = self._piper()

            if piper and self._speak_piper(text, *piper):
                return True

            plan = plan_speech(self._system(), self._have, text, self.custom)

            if plan is None:
                return False

            args, stdin, env = plan
            self._run(args, stdin, env, block)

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


def choose_stt_model(budget, language: str = "en") -> str:
    """The most accurate Whisper model this machine runs in real time."""

    if budget.gpu and budget.vram_mb >= 6000:
        return "large-v3-turbo"

    if budget.gpu:
        name = "small"
    elif budget.cores >= 8 and budget.ram_mb >= 16000:
        name = "small"
    elif budget.cores >= 4:
        name = "base"
    else:
        name = "tiny"

    return name + ".en" if language == "en" else name


class WhisperTranscriber:
    """Offline speech-to-text (faster-whisper). Audio never leaves the machine."""

    _loaded: dict = {}

    def __init__(self, model: str = "base.en", language: str = "en", gpu: bool = False):
        self.model_name = model
        self.language = language if language and not model.endswith(".en") else (
            "en" if model.endswith(".en") else None
        )
        self.gpu = gpu

    def _model(self):
        key = (self.model_name, self.gpu)

        if key not in self._loaded:
            from faster_whisper import WhisperModel

            self._loaded[key] = WhisperModel(
                self.model_name,
                device="cuda" if self.gpu else "cpu",
                compute_type="float16" if self.gpu else "int8",
            )

        return self._loaded[key]

    def transcribe(self, pcm: bytes, rate: int = 16000) -> str:
        import numpy as np

        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        segments, _ = self._model().transcribe(
            audio, language=self.language, beam_size=1, vad_filter=True
        )

        return " ".join(segment.text.strip() for segment in segments).strip()


class BargeInDetector:
    """Notices you talking over RIYA.

    Her own voice reaches the microphone too (loudspeakers), so the trigger
    level is set from the loudest echo heard so far in this answer. Only a
    voice well above that, sustained for a moment, counts as an interruption.
    """

    def __init__(self, floor: float = 400.0, factor: float = 3.0, min_s: float = 0.3,
                 rate: int = 16000, smooth: int = 3, grace_s: float = 1.2):
        self.floor = floor
        self.factor = factor
        self.min_s = min_s
        self.rate = rate
        self.smooth = smooth
        self.grace = grace_s  # her own voice ramps up; learn its level before listening for yours
        self.heard = 0.0
        self.echo = 0.0
        self.loud = 0.0
        self.quiet = 1.0
        self.levels: list[float] = []
        self.recent: list[bytes] = []

    @property
    def trigger(self) -> float:
        return max(self.floor, self.factor * self.echo)

    def feed(self, chunk: bytes) -> bool:
        """True once a sustained interruption has been heard."""

        self.levels = (self.levels + [rms(chunk)])[-self.smooth:]
        self.recent = (self.recent + [chunk])[-40:]
        level = sum(self.levels) / len(self.levels)
        length = len(chunk) / 2 / self.rate
        self.heard += length

        if self.heard <= self.grace:
            self.echo = max(self.echo, level)

            return False

        if level >= self.trigger:
            self.loud += length
            self.quiet = 0.0

            return self.loud >= self.min_s

        # Words have gaps: a short dip does not end an interruption in progress.
        self.quiet += length

        if self.quiet >= 0.15:
            self.loud = 0.0

        # After the first moments her echo is only allowed to drift slowly. A
        # voice that ramps up fast must never be learned as echo.
        if level < 1.3 * self.echo:
            self.echo += 0.02 * (level - self.echo) if level > self.echo else 0.0

        return False

    def spoken(self) -> list[bytes]:
        """The audio since the interruption began, plus a little before it."""

        keep = int(self.loud / (len(self.recent[-1]) / 2 / self.rate)) + 4 if self.recent else 0

        return self.recent[-keep:]


class MicListener:
    """Microphone -> speech segmentation -> transcript.

    Two stages keep a laptop cool: a tiny model screens every utterance for
    the wake word, and the accurate model only runs once RIYA is addressed.
    """

    def __init__(self, accurate, wake=None, wake_words=(), rate: int = 16000,
                 block_ms: int = 30):
        self.accurate = accurate
        self.wake = wake or accurate
        self.wake_words = list(wake_words)
        self.rate = rate
        self.block = int(rate * block_ms / 1000)
        self.threshold = 500.0
        # Set by VoiceSession: is RIYA in the middle of a conversation?
        self.attentive = lambda: False
        self._reader: threading.Thread | None = None
        self._pending: queue.Queue = queue.Queue()
        self._stop_reader = threading.Event()

    def chunks(self):
        return self._chunks()

    def open(self) -> None:
        """Keep one microphone stream running, so no audio is lost between
        phrases and a barge-in can start listening the instant RIYA speaks."""

        if self._reader is not None:
            return

        self._pending = queue.Queue(maxsize=int(10 * self.rate / self.block))
        self._stop_reader = threading.Event()
        ready = threading.Event()
        failure: list = []

        def read():
            try:
                for chunk in self._raw_chunks(ready):
                    if self._stop_reader.is_set():
                        return

                    try:
                        self._pending.put_nowait(chunk)
                    except queue.Full:
                        try:
                            self._pending.get_nowait()  # drop the oldest
                        except queue.Empty:
                            pass

                        self._pending.put_nowait(chunk)
            except Exception as error:
                failure.append(error)
            finally:
                ready.set()

        self._reader = threading.Thread(target=read, daemon=True, name="riya-mic")
        self._reader.start()
        ready.wait(10)

        if failure:
            self._reader = None
            raise RuntimeError(f"Could not open the microphone: {failure[0]}")

    def close(self) -> None:
        if self._reader is not None:
            self._stop_reader.set()
            self._reader.join(2)
            self._reader = None

    def flush(self) -> None:
        """Forget audio captured so far (what RIYA herself just said)."""

        if self._reader is not None:
            while True:
                try:
                    self._pending.get_nowait()
                except queue.Empty:
                    return

    def _chunks(self):
        if self._reader is None:
            yield from self._raw_chunks()
            return

        while self._reader is not None and self._reader.is_alive():
            try:
                yield self._pending.get(timeout=0.5)
            except queue.Empty:
                continue

    def _raw_chunks(self, ready=None):
        import sounddevice

        with sounddevice.RawInputStream(
            samplerate=self.rate, channels=1, dtype="int16", blocksize=self.block
        ) as stream:
            if ready is not None:
                ready.set()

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

    def listen(self, timeout: float | None = None, accurate: bool = False, prefix=()) -> str | None:
        """`prefix` is audio already captured (the start of a barge-in)."""

        stream = itertools.chain(prefix, self._chunks()) if prefix else self._chunks()
        pcm = segment_utterance(
            stream, self.rate, threshold=self.threshold, idle_timeout_s=timeout
        )

        if pcm is None:
            return None

        quick = self.wake.transcribe(pcm, self.rate)

        if not quick:
            return None

        addressed = accurate or self.attentive() or match_wake(quick, self.wake_words)[0]

        if addressed and self.accurate is not self.wake:
            return self.accurate.transcribe(pcm, self.rate) or quick

        return quick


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
        barge_in: bool = False,
    ):
        self.agent = agent
        self.listener = listener
        self.speaker = speaker
        self.wake_words = list(wake_words)
        self.follow_up_s = follow_up_s
        self.clock = clock
        self.on_text = on_text
        self.barge_in = barge_in and hasattr(listener, "chunks")
        self.stopped = threading.Event()
        self._attentive_until = 0.0
        self._carry: list[bytes] = []  # the start of what you said over RIYA

        if hasattr(listener, "attentive"):
            listener.attentive = lambda: self.clock() < self._attentive_until

    def _say(self, text: str) -> None:
        if self.on_text:
            self.on_text(text)

        if self.barge_in:
            self._speak_interruptibly(text)
        else:
            self.speaker.speak(text)

    def _speak_interruptibly(self, text: str) -> None:
        """Speak, but stop the moment you start talking."""

        detector = BargeInDetector(floor=max(400.0, self.listener.threshold * 1.2), rate=self.listener.rate)

        if hasattr(self.listener, "flush"):
            self.listener.flush()

        worker = threading.Thread(target=self.speaker.speak, args=(text,), daemon=True)
        worker.start()
        chunks = self.listener.chunks()

        try:
            for chunk in chunks:
                if not worker.is_alive():
                    return

                if detector.feed(chunk):
                    self.speaker.stop()
                    self._carry = detector.spoken()
                    return
        except Exception:
            pass  # no microphone stream: just let her finish
        finally:
            chunks.close()
            worker.join(10)

    def _hear(self, timeout: float | None = None, accurate: bool = False) -> str | None:
        """Listen, starting with whatever you already began saying."""

        carry, self._carry = self._carry, []

        if carry:
            return self.listener.listen(timeout=timeout, accurate=accurate, prefix=carry)

        return self.listener.listen(timeout=timeout, accurate=accurate)

    # Things that must be read on screen before approving: code RIYA wrote
    # for itself or JavaScript for a logged-in page cannot be judged by ear.
    SCREEN_ONLY = {"skills.create", "browser.eval"}

    def _confirm(self, tool, arguments) -> bool:
        if tool.name in self.SCREEN_ONLY:
            self._say("That needs you to read the code on screen. Ask me again from the terminal.")

            return False

        question = f"Shall I {describe_action(tool, arguments)}?"

        for _ in range(2):
            self._say(question)
            answer = parse_yes_no(self._hear(timeout=8, accurate=True))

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
        if hasattr(self.listener, "open"):
            self.listener.open()

        try:
            while not self.stopped.is_set():
                if self._carry:
                    # You spoke over her answer: what you said is the next request.
                    self._attentive_until = self.clock() + self.follow_up_s
                    self.handle(self._hear(timeout=3.0, accurate=True))
                else:
                    self.handle(self.listener.listen(timeout=1.0))
        finally:
            if hasattr(self.listener, "close"):
                self.listener.close()

    def stop(self) -> None:
        self.stopped.set()

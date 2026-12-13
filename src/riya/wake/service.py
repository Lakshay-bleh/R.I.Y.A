"""The always-on wake word loop that lives in the daemon.

One thread owns the microphone. It feeds a loudness-gated Vosk keyword spotter;
when the wake word is heard it hands the utterance to the popup session. While
a session runs, the same thread records the user's commands (the audio is kept
in memory only, transcribed, and dropped). Pausing closes the microphone.
"""

from __future__ import annotations

import threading
import time

from riya.wake import config
from riya.wake.detector import BLOCK_BYTES, RATE, SpeechVAD, WakeDetector, build_recognizer, rms
from riya.wake.mic import MicError, choose_source


class WakeUnavailable(RuntimeError):
    pass


class Capture:
    """Collects one spoken command and decides, with a voice-activity check, when it is over.

    - Waits up to `start_timeout` for speech to begin (speech must last `min_speech`).
    - Once speaking, it never stops while the person is still talking; it ends after
      `silence` seconds of quiet, or at `max_seconds`.
    - `initial` is audio that was already heard (the wake utterance), kept in front.
    - `deaf` seconds at the start cannot begin a command (the chime plays there), but
      the audio is still kept, so a word spoken straight after "Riya" is never lost.
    """

    def __init__(self, vad, start_timeout: float = 8.0, silence: float = 1.2, max_seconds: float = 15.0,
                 min_speech: float = 0.6, initial: bytes = b"", deaf: float = 0.0):
        self.vad, self.start_timeout, self.silence = vad, start_timeout, silence
        self.max_seconds, self.min_speech, self.deaf = max_seconds, min_speech, deaf
        self.audio = bytearray(initial)
        self.heard = False
        self.elapsed = 0.0
        self.speech_run = 0.0
        self.gap = 0.0
        self.quiet = 0.0
        self.speech_seconds = 0.0
        self.any_speech = 0.0  # speech-like sound after the start, even if too brief to count as a command
        self.done = threading.Event()

    def add(self, block: bytes) -> None:
        if self.done.is_set():
            return

        step = len(block) / 2 / RATE
        self.elapsed += step
        self.audio += block
        speech = self.vad(block) if self.elapsed > self.deaf else False

        if speech:
            self.any_speech += step

        if not self.heard:
            if speech:
                self.speech_run += step
                self.gap = 0.0

                if self.speech_run >= self.min_speech:
                    self.heard = True
                    self.speech_seconds = self.speech_run
                    self.quiet = 0.0
            else:
                self.gap += step

                if self.gap > 0.3:
                    self.speech_run = 0.0

            if not self.heard and self.elapsed >= self.start_timeout:
                self.done.set()

            return

        if speech:
            self.speech_seconds += step

        self.quiet = 0.0 if speech else self.quiet + step

        if self.quiet >= self.silence or self.elapsed >= self.max_seconds:
            self.done.set()

    def wait(self, timeout: float | None = None, cancel: threading.Event | None = None) -> bytes:
        end = time.monotonic() + (timeout if timeout is not None else self.start_timeout + self.max_seconds + 2)

        while time.monotonic() < end and not self.done.is_set():
            if cancel is not None and cancel.is_set():
                break

            self.done.wait(0.1)

        return bytes(self.audio)


class WakeService:
    def __init__(self, on_wake, source_factory=choose_source, detector_factory=None, clock=time.monotonic, sleep=time.sleep,
                 stall_seconds: float = 6.0):
        self.on_wake = on_wake  # on_wake(utterance_pcm, capture) -> None, called on its own thread
        self._source_factory = source_factory
        self._detector_factory = detector_factory or self._default_detector
        self._clock, self._sleep = clock, sleep
        self.stall_seconds = stall_seconds
        self.detector: WakeDetector | None = None
        self.source = None
        self._thread = None
        self._stop = threading.Event()
        self._resume = threading.Event()
        self._capture: Capture | None = None
        self._busy = False
        self._muted_until = 0.0
        self.last_block = 0.0
        self.error = ""
        self.restarts = 0
        self.wakes = 0
        self.running = False

    # -- configuration -------------------------------------------------------------

    @staticmethod
    def _default_detector() -> WakeDetector:
        import os

        from riya.local.voice_setup import vosk_path

        path = os.environ.get("RIYA_VOSK_MODEL") or vosk_path()

        if not os.path.isdir(path):
            raise WakeUnavailable("The offline wake word needs its speech model. Run: riya setup voice")

        try:
            return WakeDetector(build_recognizer(path), sensitivity=config.load()["sensitivity"])

        except ImportError as error:
            raise WakeUnavailable('The offline wake word needs Vosk. Run: pip install "riya[voice]"') from error

    @property
    def paused(self) -> bool:
        return bool(config.load()["paused"])

    def status(self) -> dict:
        settings = config.load()

        return {"running": self.running, "paused": settings["paused"], "enabled": settings["enabled"], "sensitivity": settings["sensitivity"],
                "microphone": getattr(self.source, "name", None), "wakes": self.wakes, "restarts": self.restarts,
                "error": self.error, "last_hit": getattr(self.detector, "last_hit", {}), "listening": self.running and not settings["paused"] and not self._busy}

    def pause(self) -> None:
        config.save(paused=True)

    def resume(self) -> None:
        config.save(paused=False)
        self._resume.set()

    def set_sensitivity(self, value: float) -> None:
        config.save(sensitivity=float(value))

        if self.detector is not None:
            self.detector.sensitivity = float(value)

    # -- sessions use these -----------------------------------------------------------

    def busy(self, value: bool) -> None:
        """A popup session is running: do not look for the wake word meanwhile."""

        self._busy = value

    def mute_for(self, seconds: float) -> None:
        """Ignore the microphone briefly (while RIYA speaks, so it cannot hear itself)."""

        self._muted_until = max(self._muted_until, self._clock() + seconds)

    def vad(self) -> SpeechVAD:
        return SpeechVAD(lambda: self.detector.floor if self.detector else 0.0)

    def capture(self, start_timeout: float = 8.0, silence: float = 1.2, max_seconds: float = 15.0,
                cancel: threading.Event | None = None, min_speech: float = 0.6) -> bytes:
        """Record the next thing the user says (for follow-ups). Returns b'' if nobody spoke.
        A small `min_speech` also catches a one-word command such as "stop"."""

        request = Capture(self.vad(), start_timeout, silence, max_seconds, min_speech)
        self._capture = request
        request.wait(cancel=cancel)
        self._capture = None

        return bytes(request.audio) if request.heard else b""

    def follow_wake(self, utterance: bytes, start_timeout: float = 6.0) -> Capture:
        """Called the instant the wake word is heard: keep recording from that very moment, with
        the wake utterance in front, so nothing said in the same breath is lost."""

        request = Capture(self.vad(), start_timeout, 1.2, 15.0, 0.2, utterance, deaf=0.35)
        self._capture = request

        return request

    def release(self, request: Capture | None = None) -> None:
        if request is None or self._capture is request:
            self._capture = None

    # -- the loop -------------------------------------------------------------------------

    def start(self) -> None:
        if self._thread is not None:
            return

        self.detector = self._detector_factory()

        if getattr(self, "verifier", None) is not None and hasattr(self.detector, "verify"):
            self.detector.verify = self.verifier
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="riya-wake")
        self._thread.start()
        threading.Thread(target=self._watchdog, daemon=True, name="riya-wake-watchdog").start()

    def stop(self) -> None:
        self._stop.set()
        self._resume.set()

        if self.source is not None:
            self.source.close()

        self._thread = None
        self.running = False

    def _watchdog(self) -> None:
        """A recorder that stops delivering audio (sleep/resume, device unplugged) is restarted."""

        while not self._stop.wait(1.0):
            source = self.source

            if source is not None and self.running and self.last_block and self._clock() - self.last_block > self.stall_seconds:
                self.last_block = 0.0
                source.close()  # unblocks the read; the loop reopens the current default input

    def _loop(self) -> None:
        backoff = 1.0

        while not self._stop.is_set():
            if self.paused:
                self.running = False
                self._resume.wait(1.0)
                self._resume.clear()

                continue

            try:
                self.source = self._source_factory()
                self.source.open()
                self.running, self.error, backoff = True, "", 1.0
                self.last_block = self._clock()
                self._read_blocks()

            except MicError as error:
                self.error = str(error)

            except Exception as error:
                self.error = f"{type(error).__name__}: {error}"

            finally:
                self.running = False

                if self.source is not None:
                    self.source.close()

            if self._stop.is_set():
                break

            self.restarts += 1
            self._sleep(backoff)
            backoff = min(backoff * 2, 15.0)

    def _read_blocks(self) -> None:
        while not self._stop.is_set() and not self.paused:
            block = self.source.read(BLOCK_BYTES)

            if not block:
                self.error = "the microphone stopped delivering audio; reopening it"

                return

            self.last_block = self._clock()

            if self._clock() < self._muted_until:
                continue

            request = self._capture

            if request is not None:
                request.add(block)

                continue

            if self._busy:
                continue

            hit = self.detector.feed(block)

            if hit:
                self.wakes += 1
                request = self.follow_wake(hit)  # recording continues without a gap
                threading.Thread(target=self.on_wake, args=(hit, request), daemon=True, name="riya-wake-session").start()

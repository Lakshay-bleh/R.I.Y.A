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
from riya.wake.detector import BLOCK_BYTES, RATE, WakeDetector, build_recognizer, rms
from riya.wake.mic import MicError, choose_source


class WakeUnavailable(RuntimeError):
    pass


class Capture:
    """Collects one spoken command: waits for speech, ends after a pause."""

    def __init__(self, start_timeout: float, silence: float, max_seconds: float, threshold: float):
        self.start_timeout, self.silence, self.max_seconds, self.threshold = start_timeout, silence, max_seconds, threshold
        self.audio = bytearray()
        self.heard = False
        self.quiet = 0.0
        self.elapsed = 0.0
        self.done = threading.Event()

    def add(self, block: bytes) -> None:
        step = len(block) / 2 / RATE
        self.elapsed += step
        loud = rms(block) >= self.threshold

        if not self.heard:
            if loud:
                self.heard = True
                self.audio += block
            elif self.elapsed >= self.start_timeout:
                self.done.set()

            return

        self.audio += block
        self.quiet = 0.0 if loud else self.quiet + step

        if self.quiet >= self.silence or self.elapsed >= self.max_seconds:
            self.done.set()


class WakeService:
    def __init__(self, on_wake, source_factory=choose_source, detector_factory=None, clock=time.monotonic, sleep=time.sleep,
                 stall_seconds: float = 6.0):
        self.on_wake = on_wake  # on_wake(utterance_pcm) -> None, called on its own thread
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

    def capture(self, start_timeout: float = 8.0, silence: float = 0.9, max_seconds: float = 15.0) -> bytes:
        """Record the next thing the user says. Returns b'' if nobody spoke."""

        threshold = (self.detector.threshold if self.detector else 200.0)
        request = Capture(start_timeout, silence, max_seconds, threshold)
        self._capture = request
        request.done.wait(start_timeout + max_seconds + 2)
        self._capture = None

        return bytes(request.audio) if request.heard else b""

    # -- the loop -------------------------------------------------------------------------

    def start(self) -> None:
        if self._thread is not None:
            return

        self.detector = self._detector_factory()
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
                threading.Thread(target=self.on_wake, args=(hit,), daemon=True, name="riya-wake-session").start()

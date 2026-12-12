"""Microphone sources that follow the system's default input.

On Linux the capture runs through the sound server's own tools (pw-record,
parec, arecord), which follow the default source when it changes and need no
extra Python packages. On Windows and macOS (and Linux without those tools) it
uses sounddevice. Every source delivers 16 kHz, mono, 16-bit blocks.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

RATE = 16000


class MicError(RuntimeError):
    pass


class MicSource:
    name = "mic"

    def open(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def read(self, nbytes: int) -> bytes:
        """Exactly nbytes of audio, or b'' if the stream ended."""

        raise NotImplementedError  # pragma: no cover

    def close(self) -> None:  # pragma: no cover
        pass


class ProcessMic(MicSource):
    """Raw PCM from a recorder process (pw-record, parec, arecord)."""

    COMMANDS = {
        "pw-record": ["pw-record", "--rate", str(RATE), "--channels", "1", "--format", "s16", "-"],
        "parec": ["parec", "--rate", str(RATE), "--channels", "1", "--format", "s16le", "--latency-msec", "50"],
        "arecord": ["arecord", "-q", "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"],
    }

    def __init__(self, tool: str, popen=subprocess.Popen):
        self.tool, self._popen = tool, popen
        self.name = tool
        self.proc = None

    def open(self) -> None:
        self.proc = self._popen(self.COMMANDS[self.tool], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)

    def read(self, nbytes: int) -> bytes:
        if self.proc is None or self.proc.stdout is None:
            return b""

        data = self.proc.stdout.read(nbytes)

        return data if data and len(data) == nbytes else b""

    def close(self) -> None:
        proc, self.proc = self.proc, None

        if proc is not None and proc.poll() is None:
            proc.terminate()

            try:
                proc.wait(timeout=2)

            except Exception:
                proc.kill()


class SoundDeviceMic(MicSource):
    name = "sounddevice"

    def __init__(self, module=None):
        self._module, self.stream = module, None

    def open(self) -> None:
        sd = self._module

        if sd is None:
            try:
                import sounddevice as sd

            except (ImportError, OSError) as error:
                raise MicError(f'No microphone driver: {error}. Install it with: pip install "riya[voice]"') from error

        # A fresh stream on the *current* default device each time, so a changed
        # default (headset plugged in, resume from sleep) is picked up on reopen.
        self.stream = sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=1600)
        self.stream.start()

    def read(self, nbytes: int) -> bytes:
        if self.stream is None:
            return b""

        data, _overflow = self.stream.read(nbytes // 2)

        return bytes(data)

    def close(self) -> None:
        stream, self.stream = self.stream, None

        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass


def choose_source(system: str | None = None, which=shutil.which, env=None) -> MicSource:
    system = system or sys.platform
    env = os.environ if env is None else env

    if system.startswith("linux"):
        for tool in ("pw-record", "parec", "arecord"):
            if which(tool):
                return ProcessMic(tool)

    return SoundDeviceMic()

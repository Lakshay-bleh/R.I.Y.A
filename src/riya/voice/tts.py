"""Text to speech.

Order: Piper (neural, offline, after `riya setup voice`) -> pyttsx3 (SAPI5 on Windows, NSSpeechSynthesizer on macOS, espeak on
Linux) -> the OS's own command (PowerShell System.Speech, `say`, spd-say,
espeak) so `riya speak` works even before any extras are installed.
Optional: edge-tts for natural cloud voices (engine = "edge").
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import tempfile

from riya.voice.errors import VoiceUnavailable


def _run(cmd: list[str], input: str | None = None, timeout: float = 120) -> bool:
    try:
        done = subprocess.run(
            cmd, input=input, text=True, capture_output=True, timeout=timeout, encoding="utf-8", errors="replace"
        )

        return done.returncode == 0

    except (OSError, subprocess.SubprocessError):
        return False


class TextToSpeech:
    def __init__(self, engine: str = "auto", rate: int | None = None, voice: str | None = None,
                 runner=_run, which=shutil.which, system: str | None = None, pyttsx3_module=None):
        self.engine = engine
        self.rate = rate
        self.voice = voice
        self._run = runner
        self._which = which
        self._system = system or platform.system()
        self._pyttsx3_module = pyttsx3_module
        self.used = ""

    # -- engines ---------------------------------------------------------

    # -- Piper: natural offline voice ---------------------------------------

    @staticmethod
    def piper_voice_path() -> str | None:
        override = os.environ.get("RIYA_PIPER_VOICE")

        if override and os.path.exists(override):
            return override

        from riya.paths import riya_home

        voices = sorted((riya_home() / "voices").glob("*.onnx"))

        return str(voices[0]) if voices else None

    def synthesize_to_file(self, text: str, path: str) -> bool:
        """Write speech to a WAV file with Piper. False if Piper or a voice is missing."""

        model = self.piper_voice_path()

        if model is None:
            return False

        try:
            import wave

            from piper import PiperVoice

            voice = PiperVoice.load(model)

            with wave.open(path, "wb") as handle:
                if hasattr(voice, "synthesize_wav"):
                    voice.synthesize_wav(text, handle)
                else:
                    voice.synthesize(text, handle)

            return True

        except Exception:
            return False

    def _piper(self, text: str) -> bool:
        path = os.path.join(tempfile.gettempdir(), "riya-piper.wav")

        return self.synthesize_to_file(text, path) and play_audio(path, self._run, self._which, self._system)

    def _pyttsx3(self, text: str) -> bool:
        try:
            module = self._pyttsx3_module
            if module is None:
                import pyttsx3 as module

            engine = module.init()

            # pyttsx3 silently falls back to a driver that makes no sound
            # when the OS speech library is missing; treat that as failure.
            if getattr(getattr(engine, "proxy", None), "_driverName", "") == "dummy":
                return False

            if self.rate:
                engine.setProperty("rate", self.rate)

            if self.voice:
                for voice in engine.getProperty("voices"):
                    if self.voice.lower() in (voice.name or "").lower():
                        engine.setProperty("voice", voice.id)
                        break

            engine.say(text)
            engine.runAndWait()

            return True

        except Exception:
            return False

    def _native(self, text: str) -> bool:
        if self._system == "Windows":
            script = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "$s.Speak([Console]::In.ReadToEnd())"
            )
            exe = self._which("powershell") or "powershell"

            return self._run([exe, "-NoProfile", "-NonInteractive", "-Command", script], input=text)

        if self._system == "Darwin":
            return self._run(["say", text])

        for tool, cmd in (
            ("spd-say", ["spd-say", "--wait", text]),
            ("espeak-ng", ["espeak-ng", text]),
            ("espeak", ["espeak", text]),
            ("festival", ["festival", "--tts"]),
        ):
            if self._which(tool):
                return self._run(cmd, input=text if tool == "festival" else None)

        return False

    def _edge(self, text: str) -> bool:
        try:
            import asyncio

            import edge_tts

        except ImportError:
            return False

        path = os.path.join(tempfile.gettempdir(), "riya-tts.mp3")

        try:
            asyncio.run(edge_tts.Communicate(text, self.voice or "en-US-AriaNeural").save(path))

            return play_audio(path, self._run, self._which, self._system)

        except Exception:
            return False

    # -- public ----------------------------------------------------------

    def speak(self, text: str) -> str:
        """Speak text; returns the engine used. Raises VoiceUnavailable if none works."""

        text = (text or "").strip()

        if not text:
            return "none"

        order = {
            "piper": ["piper", "pyttsx3", "native"],
            "pyttsx3": ["pyttsx3", "native"],
            "edge": ["edge", "pyttsx3", "native"],
            "native": ["native"],
        }.get(self.engine, ["piper", "pyttsx3", "native"])

        for name in order:
            if getattr(self, "_" + name)(text):
                self.used = name

                return name

        raise VoiceUnavailable("No text-to-speech engine is available on this machine.")


def play_audio(path: str, runner=_run, which=shutil.which, system: str | None = None) -> bool:
    system = system or platform.system()

    if system == "Darwin":
        return runner(["afplay", path])

    if system == "Windows":
        script = (
            "Add-Type -AssemblyName presentationCore; $p = New-Object System.Windows.Media.MediaPlayer; "
            f"$p.Open([uri]'{path}'); $p.Play(); Start-Sleep -Milliseconds 500; "
            "while ($p.NaturalDuration.HasTimeSpan -eq $false) { Start-Sleep -Milliseconds 100 }; "
            "Start-Sleep -Seconds ([int]$p.NaturalDuration.TimeSpan.TotalSeconds + 1)"
        )

        return runner(["powershell", "-NoProfile", "-Command", script])

    for tool, cmd in (
        ("pw-play", ["pw-play", path]),
        ("ffplay", ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path]),
        ("mpv", ["mpv", "--no-video", "--really-quiet", path]),
        ("paplay", ["paplay", path]),
        ("aplay", ["aplay", "-q", path]),
    ):
        if which(tool):
            return runner(cmd)

    return False

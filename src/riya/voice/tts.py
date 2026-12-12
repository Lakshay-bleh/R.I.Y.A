"""Text to speech.

Order: Piper (neural, offline, after `riya setup voice`) -> pyttsx3 (SAPI5 on Windows, NSSpeechSynthesizer on macOS, espeak on
Linux) -> the OS's own command (PowerShell System.Speech, `say`, spd-say,
espeak) so `riya speak` works even before any extras are installed.
Optional: edge-tts for natural cloud voices (engine = "edge").
"""

from __future__ import annotations

import os
import platform
import re
import threading
import shutil
import subprocess
import tempfile

from riya.voice.errors import VoiceUnavailable


_PLAYING: set = set()  # speech/playback processes running now (stop_all() ends them)


def _run(cmd: list[str], input: str | None = None, timeout: float = 120) -> bool:
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")

    except OSError:
        return False

    _PLAYING.add(proc)

    try:
        proc.communicate(input=input, timeout=timeout)

        return proc.returncode == 0

    except subprocess.SubprocessError:
        proc.kill()

        return False

    finally:
        _PLAYING.discard(proc)


_STOP = threading.Event()  # set by stop_all(); cleared when the next speech starts


def split_sentences(text: str, longest: int = 220) -> list[str]:
    """Spoken pieces: sentences (and the parts of a long list), never cut mid-word."""

    pieces = [p.strip() for p in re.split(r"(?<=[.!?;।])\s+", text.strip()) if p.strip()]
    out: list[str] = []

    for piece in pieces:
        while len(piece) > longest:
            cut = piece.rfind(", ", 0, longest)
            cut = cut if cut > 40 else piece.rfind(" ", 0, longest)
            out.append(piece[: cut + 1].strip())
            piece = piece[cut + 1:].strip()

        out.append(piece)

    return out


def stop_all() -> None:
    """Stop speaking now (the popup was closed): ends every running speech/playback process."""

    _STOP.set()

    for proc in list(_PLAYING):
        try:
            proc.terminate()
        except OSError:
            pass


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
        self.language: str | None = None

    # -- engines ---------------------------------------------------------

    # -- Piper: natural offline voice ---------------------------------------

    @staticmethod
    def piper_voice_path(language: str | None = None) -> str | None:
        """The Piper voice to use: RIYA_PIPER_VOICE, else one for the language (English by default).

        A language with no downloaded voice gets None, so another engine speaks it (see `riya setup languages`)."""

        override = os.environ.get("RIYA_PIPER_VOICE")

        if override and os.path.exists(override) and not (language and language.split("_")[0] != "en"):
            return override

        from riya.paths import riya_home

        voices = sorted((riya_home() / "voices").glob("*.onnx"))
        code = (language or "").split("_")[0].lower()

        if code and code != "en":
            mine = [v for v in voices if v.name.lower().startswith(code + "_")]

            return str(mine[0]) if mine else None

        english = [v for v in voices if v.name.lower().startswith("en_")]

        return str((english or voices)[0]) if voices else None

    _loaded: dict = {}

    @classmethod
    def _voice(cls, model: str):
        """Loading a voice takes about a second: keep it, since answers are spoken a sentence at a time."""

        from piper import PiperVoice

        key = (model, id(PiperVoice))

        if key not in cls._loaded:
            cls._loaded.clear()  # one voice in memory at a time
            cls._loaded[key] = PiperVoice.load(model)

        return cls._loaded[key]

    def synthesize_to_file(self, text: str, path: str, language: str | None = None) -> bool:
        """Write speech to a WAV file with Piper. False if Piper or a voice is missing."""

        model = self.piper_voice_path(language)

        if model is None:
            return False

        try:
            import wave

            voice = self._voice(model)

            with wave.open(path, "wb") as handle:
                if hasattr(voice, "synthesize_wav"):
                    voice.synthesize_wav(text, handle)
                else:
                    voice.synthesize(text, handle)

            return True

        except Exception:
            return False

    def _piper(self, text: str) -> bool:
        """Sentence by sentence: the first one is heard sooner, and a stop (the popup was closed) takes effect
        between sentences instead of after the whole answer has been made into sound."""

        path = os.path.join(tempfile.gettempdir(), "riya-piper.wav")
        spoke = False

        for sentence in split_sentences(text):
            if _STOP.is_set():
                return True

            made = self.synthesize_to_file(sentence, path, self.language) if self.language else self.synthesize_to_file(sentence, path)

            if not made:
                return spoke

            if _STOP.is_set():
                return True

            spoke = play_audio(path, self._run, self._which, self._system) or spoke

        return spoke

    def _pyttsx3(self, text: str) -> bool:
        if (self.language or "en").split("_")[0] != "en":
            return False  # its default voice would read another language as English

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

        code = (self.language or "en").split("_")[0]
        foreign = code != "en"

        for tool, cmd in (
            ("spd-say", ["spd-say", "--wait"] + (["-l", code] if foreign else []) + [text]),
            ("espeak-ng", ["espeak-ng"] + (["-v", code] if foreign else []) + [text]),
            ("espeak", ["espeak"] + (["-v", code] if foreign else []) + [text]),
            ("festival", ["festival", "--tts"]),
        ):
            if foreign and tool == "festival":
                continue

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

    def speak(self, text: str, language: str | None = None) -> str:
        """Speak text (in `language`, e.g. "hi", when given); returns the engine used. Raises VoiceUnavailable if none works."""

        self.language = language
        text = (text or "").strip()
        _STOP.clear()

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

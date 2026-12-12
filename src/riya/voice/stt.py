"""Speech to text and microphone capture.

STT engines, best first: faster-whisper (offline), Vosk (offline, small),
the `speech_recognition` library (Google web API unless pocketsphinx is set
up). Audio is 16 kHz mono 16-bit PCM bytes everywhere.
"""

from __future__ import annotations

import json
import os

from riya.voice.errors import VoiceUnavailable

SAMPLE_RATE = 16000


class SpeechToText:
    name = "stt"

    def transcribe(self, pcm: bytes) -> str:  # pragma: no cover - interface
        raise NotImplementedError


def whisper_dir() -> str:
    """Speech models live in ~/.riya/models/whisper: a shared download cache can be cleared by disk cleaners."""

    from riya.paths import riya_home

    return str(riya_home() / "models" / "whisper")


def load_whisper(size: str, device: str = "auto", loader=None):
    """A faster-whisper model: from RIYA's own folder when it is there (no network), else downloaded into it."""

    # The hub's newer download path hangs on some networks; the plain one always finishes.
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

    if loader is None:
        from faster_whisper import WhisperModel as loader

    try:
        return loader(size, device=device, compute_type="int8", download_root=whisper_dir(), local_files_only=True)

    except Exception:
        return loader(size, device=device, compute_type="int8", download_root=whisper_dir())


class FasterWhisperSTT(SpeechToText):
    name = "faster-whisper"

    def __init__(self, model_size: str | None = None, model=None, languages: str = "auto"):
        if model is None:
            model = load_whisper(model_size or os.environ.get("RIYA_WHISPER_MODEL", "base.en"))

        self.model = model
        self.languages = languages  # "auto" (any language), "en", or "en,hi" (only these)

    def transcribe(self, pcm: bytes) -> str:
        return self.transcribe_detailed(pcm)["text"]

    def transcribe_detailed(self, pcm: bytes) -> dict:
        return transcribe_with_details(self.model, pcm, languages=self.languages)


PROMPT = ("Riya, voice commands for Riya: open YouTube and play lofi music, set the volume to thirty percent, brightness, mute, "
          "what is my battery, what time is it, lock the screen, take a screenshot, turn off Wi-Fi, turn on Bluetooth, "
          "open the browser, search for, weather in Delhi, pause, next song.")


def clean_text(text: str) -> str:
    return " ".join(text.split())


# Whisper often writes Hindi in Urdu script and labels Hinglish as Urdu: for an Indian user these are Hindi.
SAME_AS = {"ur": "hi"}
ENGLISH_FLOOR = 0.3  # an Indian accent can make English look like Hindi: English wins unless clearly not English


def _vad_options(**values):
    """detect_language wants VadOptions (transcribe takes a dict)."""

    try:
        from faster_whisper.vad import VadOptions

        return VadOptions(**values)

    except Exception:
        return values


def is_multilingual(model) -> bool:
    inner = getattr(getattr(model, "model", None), "is_multilingual", None)

    return bool(inner) if inner is not None else bool(getattr(model, "multilingual", False))


ENGLISH_GOOD = -0.6  # an English reading at least this sure is kept without asking about other languages
OTHER_LANGUAGE_MIN = 0.8  # Tamil, Bengali, ... only when Whisper is this sure
HINDI_MIN = 0.55


def pick_language(probabilities: list, allowed: str = "auto") -> tuple[str, float]:
    """(language, probability) from Whisper's guesses: English unless another language clearly wins."""

    allowed_set = {a.strip() for a in allowed.split(",") if a.strip()} if allowed and allowed != "auto" else set()
    merged: dict[str, float] = {}

    for code, probability in probabilities:
        code = SAME_AS.get(code, code)
        merged[code] = merged.get(code, 0.0) + probability

    if allowed_set:
        merged = {c: p for c, p in merged.items() if c in allowed_set} or {"en": 1.0}

    best = max(merged, key=merged.get) if merged else "en"

    if best != "en" and merged.get("en", 0.0) >= ENGLISH_FLOOR and "en" in (allowed_set or merged):
        best = "en"

    # Indian English is often guessed as Hindi, Malayalam or Bengali with low confidence (a real "play Talwinder
    # on YouTube" came back as Malayalam and was answered in Bengali). A language other than English or Hindi
    # must be very clear; Hindi must be clearly ahead of English; otherwise it is English.
    if best not in ("en", "hi") and merged.get(best, 0.0) < OTHER_LANGUAGE_MIN:
        best = "hi" if merged.get("hi", 0.0) >= HINDI_MIN and merged.get("hi", 0.0) > merged.get("en", 0.0) else "en"

    if best == "hi" and merged.get("hi", 0.0) < HINDI_MIN:
        best = "en"

    return best, round(merged.get(best, 0.0), 3)


def transcribe_with_details(model, pcm: bytes, prompt: str = PROMPT, languages: str = "auto") -> dict:
    """Whisper with the voice-activity filter and a prompt of common commands.

    Returns text plus how sure the model was: avg_logprob (closer to 0 is better) and
    no_speech_prob (closer to 0 is better), so callers can refuse to act on a guess.
    A multilingual model first works out the language ("language" in the result); English keeps
    the command prompt, other languages are written in their own script.
    """

    import numpy as np

    audio = normalise_level(np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0)

    def run(language: str, confidence: float) -> dict:
        # A laptop's built-in mic is quiet: without the level fix above, and with the voice filter at its
        # default strictness, most of a sentence was cut away and only one word ("video") was left.
        segments, _ = model.transcribe(audio, language=language, beam_size=3, vad_filter=True,
                                       vad_parameters={"threshold": 0.3, "min_silence_duration_ms": 600, "speech_pad_ms": 300},
                                       initial_prompt=prompt if language == "en" else None, condition_on_previous_text=False)
        pieces = list(segments)
        total = sum(max(s.end - s.start, 0.01) for s in pieces) or 1.0
        logprob = sum(s.avg_logprob * max(s.end - s.start, 0.01) for s in pieces) / total if pieces else -9.0

        return {"text": clean_text(" ".join(s.text for s in pieces)), "avg_logprob": round(logprob, 3),
                "no_speech_prob": round(max((s.no_speech_prob for s in pieces), default=1.0), 3),
                "seconds": round(len(audio) / RATE_HZ, 2), "language": language, "language_probability": confidence}

    multilingual = languages not in ("en", "") and is_multilingual(model) and audio.size

    if not multilingual:
        return run("en", 1.0)

    # English first. Whisper's language guess calls Indian English "Hindi" far too often (a real "Riya, what's my
    # favourite colour" came back in Hindi script, was translated as "the capital of Japan" and answered in Hindi).
    # Reading it as English and checking how sure the model is costs one pass and is right for most commands;
    # only an unsure English reading asks which language it really was.
    english = run("en", 1.0)

    if english["avg_logprob"] >= ENGLISH_GOOD and english["text"]:
        return english

    try:
        _, _, guesses = model.detect_language(audio, vad_filter=True, vad_parameters=_vad_options(threshold=0.3))
        language, confidence = pick_language(guesses, languages)

    except Exception:
        return english

    if language == "en":
        return english

    other = run(language, confidence)

    return other if other["avg_logprob"] > english["avg_logprob"] + 0.15 else english


RATE_HZ = 16000


def normalise_level(audio, target_peak: float = 0.7, max_gain: float = 30.0):
    """Bring quiet speech up to a normal level (never louder than target_peak, at most max_gain times)."""

    import numpy as np

    if audio.size == 0:
        return audio

    audio = audio - float(np.mean(audio))  # remove any DC offset first
    peak = float(np.percentile(np.abs(audio), 99.9)) or float(np.max(np.abs(audio)))

    if peak <= 1e-6:
        return audio

    gain = min(max_gain, target_peak / peak)

    return np.clip(audio * max(gain, 1.0), -1.0, 1.0).astype(np.float32)


class VoskSTT(SpeechToText):
    name = "vosk"

    def __init__(self, model_path: str | None = None, recognizer=None):
        if recognizer is None:
            from vosk import KaldiRecognizer, Model

            path = model_path or os.environ.get("RIYA_VOSK_MODEL")
            model = Model(path) if path else Model(lang="en-us")
            recognizer = KaldiRecognizer(model, SAMPLE_RATE)

        self.recognizer = recognizer

    def transcribe(self, pcm: bytes) -> str:
        self.recognizer.AcceptWaveform(pcm)

        return json.loads(self.recognizer.FinalResult()).get("text", "").strip()


class SpeechRecognitionSTT(SpeechToText):
    name = "speech_recognition"

    def __init__(self, module=None):
        if module is None:
            import speech_recognition as module

        self.sr = module
        self.recognizer = module.Recognizer()

    def transcribe(self, pcm: bytes) -> str:
        audio = self.sr.AudioData(pcm, SAMPLE_RATE, 2)

        try:
            return self.recognizer.recognize_google(audio).strip()

        except self.sr.UnknownValueError:
            return ""

        except self.sr.RequestError as error:
            raise VoiceUnavailable(f"Online speech recognition failed: {error}") from error


def select_stt(prefer: str | None = None, factories=None) -> SpeechToText:
    """First engine that is installed and starts. `factories` is for tests."""

    factories = factories or {
        "faster-whisper": FasterWhisperSTT,
        "vosk": VoskSTT,
        "speech_recognition": SpeechRecognitionSTT,
    }
    order = list(factories)

    if prefer and prefer in factories:
        order.remove(prefer)
        order.insert(0, prefer)

    problems = []

    for name in order:
        try:
            return factories[name]()

        except ImportError:
            problems.append(f"{name}: not installed")

        except Exception as error:
            problems.append(f"{name}: {error}")

    raise VoiceUnavailable("No speech recognition engine is available (" + "; ".join(problems) + ").")


class Microphone:
    """Records one spoken phrase: waits for speech, stops after silence."""

    def __init__(self, stream_factory=None, threshold: int = 500, silence_seconds: float = 0.9,
                 max_seconds: float = 15.0, wait_seconds: float = 30.0):
        self._factory = stream_factory
        self.threshold = threshold
        self.silence_seconds = silence_seconds
        self.max_seconds = max_seconds
        self.wait_seconds = wait_seconds

    def _open(self):
        if self._factory is not None:
            return self._factory()

        try:
            import sounddevice
        except (ImportError, OSError) as error:
            raise VoiceUnavailable(f"No microphone driver (sounddevice): {error}") from error

        return sounddevice.RawInputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=1600)

    @staticmethod
    def level(chunk: bytes) -> float:
        samples = memoryview(chunk).cast("h")

        if not len(samples):
            return 0.0

        return (sum(s * s for s in samples) / len(samples)) ** 0.5

    def wait_for(self, detector, timeout: float | None = None) -> bool:
        """Listen continuously until detector.accept(block) is true."""

        stream = self._open()
        waited = 0.0

        with stream:
            while timeout is None or waited < timeout:
                data, _overflow = stream.read(1600)
                waited += 0.1

                if detector.accept(bytes(data)):
                    return True

        return False

    def record(self) -> bytes:
        """Return PCM of one phrase, or b'' if nobody spoke."""

        block = 0.1  # seconds per 1600-sample read
        frames: list[bytes] = []
        speaking = False
        quiet = 0.0
        waited = 0.0
        stream = self._open()

        with stream:
            while True:
                data, _overflow = stream.read(1600)
                chunk = bytes(data)
                loud = self.level(chunk) >= self.threshold

                if not speaking:
                    waited += block

                    if loud:
                        speaking = True
                        frames.append(chunk)

                    elif waited >= self.wait_seconds:
                        return b""

                    continue

                frames.append(chunk)
                quiet = 0.0 if loud else quiet + block

                if quiet >= self.silence_seconds or len(frames) * block >= self.max_seconds:
                    return b"".join(frames)


WAKE_ALIASES = {"riya": ["riya", "ria", "rhea"]}


class VoskWakeWord:
    """Offline wake word: Vosk limited to a tiny grammar, so it only has to
    tell "riya" from everything else. Cheap enough to run all the time."""

    def __init__(self, words: list[str], recognizer=None, model_path: str | None = None):
        self.words = {w.lower() for w in words}

        if recognizer is None:
            from vosk import KaldiRecognizer, Model

            path = model_path or os.environ.get("RIYA_VOSK_MODEL")
            model = Model(path) if path else Model(lang="en-us")
            grammar = json.dumps(sorted(self.words) + ["[unk]"])
            recognizer = KaldiRecognizer(model, SAMPLE_RATE, grammar)

        self.recognizer = recognizer

    def accept(self, pcm: bytes) -> bool:
        """Feed one block of audio; True when the wake word was heard."""

        done = self.recognizer.AcceptWaveform(pcm)
        text = json.loads(self.recognizer.Result() if done else self.recognizer.PartialResult())
        heard = (text.get("text") if done else text.get("partial")) or ""

        if self.words & set(heard.split()):
            reset = getattr(self.recognizer, "Reset", None)

            if reset:
                reset()

            return True

        return False

import json
import os
import struct
import types
import zipfile

import pytest

from riya.local import voice_setup
from riya.voice.assistant import VoiceAssistant
from riya.voice.stt import Microphone, VoskWakeWord
from riya.voice.tts import TextToSpeech


# -- Piper TTS --------------------------------------------------------------------


def fake_piper(monkeypatch, new_api=True):
    written = {}

    class Voice:
        @staticmethod
        def load(path):
            written["model"] = path

            return Voice()

        def synthesize_wav(self, text, handle):
            written["text"] = text
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(16000)
            handle.writeframes(b"\x00\x00" * 160)

        def synthesize(self, text, handle):
            self.synthesize_wav(text, handle)

    if not new_api:
        del Voice.synthesize_wav
        Voice.synthesize = lambda self, text, handle: (written.update(text=text), handle.setnchannels(1),
                                                       handle.setsampwidth(2), handle.setframerate(16000),
                                                       handle.writeframes(b"\x00\x00"))

    monkeypatch.setitem(__import__("sys").modules, "piper", types.SimpleNamespace(PiperVoice=Voice))

    return written


@pytest.mark.parametrize("new_api", [True, False])
def test_piper_writes_a_wav_with_the_downloaded_voice(monkeypatch, tmp_path, new_api):
    from riya.paths import riya_home

    (riya_home() / "voices").mkdir()
    (riya_home() / "voices" / "en_US-lessac-low.onnx").write_bytes(b"x")
    written = fake_piper(monkeypatch, new_api)
    out = tmp_path / "a.wav"

    assert TextToSpeech().synthesize_to_file("hello there", str(out))
    assert written["text"] == "hello there" and written["model"].endswith("en_US-lessac-low.onnx")
    assert out.read_bytes()[:4] == b"RIFF"


def test_piper_without_a_voice_model_is_skipped():
    assert TextToSpeech().piper_voice_path() is None
    assert not TextToSpeech().synthesize_to_file("x", "/tmp/never.wav")


def test_piper_voice_can_be_chosen_by_env(monkeypatch, tmp_path):
    voice = tmp_path / "v.onnx"
    voice.write_bytes(b"x")
    monkeypatch.setenv("RIYA_PIPER_VOICE", str(voice))

    assert TextToSpeech.piper_voice_path() == str(voice)


def test_speak_prefers_piper_then_falls_back(monkeypatch):
    ran = []
    speaker = TextToSpeech(runner=lambda cmd, input=None, timeout=120: ran.append(cmd) or True,
                           which=lambda n: n if n in ("aplay", "espeak") else None, system="Linux",
                           pyttsx3_module=types.SimpleNamespace(init=lambda: (_ for _ in ()).throw(OSError("no"))))
    monkeypatch.setattr(speaker, "synthesize_to_file", lambda text, path: True)

    assert speaker.speak("hi") == "piper" and ran[0][0] == "aplay"
    monkeypatch.setattr(speaker, "synthesize_to_file", lambda text, path: False)
    assert speaker.speak("hi") == "native"


# -- Vosk wake word ------------------------------------------------------------------


class Rec:
    def __init__(self, partials=(), finals=()):
        self.partials, self.finals, self.resets = list(partials), list(finals), 0
        self.done = False

    def AcceptWaveform(self, pcm):
        self.done = bool(self.finals) and not self.partials

        return self.done

    def PartialResult(self):
        return json.dumps({"partial": self.partials.pop(0) if self.partials else ""})

    def Result(self):
        return json.dumps({"text": self.finals.pop(0)})

    def Reset(self):
        self.resets += 1


def test_wake_word_fires_on_a_partial_or_final_hit_and_resets():
    detector = VoskWakeWord(["riya", "ria"], Rec(partials=["", "ria"]))

    assert not detector.accept(b"x") and detector.accept(b"x") and detector.recognizer.resets == 1
    assert VoskWakeWord(["riya"], Rec(finals=["riya"])).accept(b"x")
    assert not VoskWakeWord(["riya"], Rec(finals=["hello there"])).accept(b"x")


def test_vosk_wake_grammar_contains_only_the_wake_words(monkeypatch):
    seen = {}

    class KaldiRecognizer:
        def __init__(self, model, rate, grammar):
            seen["grammar"], seen["rate"] = grammar, rate

    monkeypatch.setitem(__import__("sys").modules, "vosk", types.SimpleNamespace(
        KaldiRecognizer=KaldiRecognizer, Model=lambda path=None, lang=None: "model"))
    VoskWakeWord(["riya", "ria"], model_path="/m")

    assert json.loads(seen["grammar"]) == ["ria", "riya", "[unk]"] and seen["rate"] == 16000


def chunk(a):
    return struct.pack("<1600h", *([a] * 1600))


class Stream:
    def __init__(self, chunks):
        self.chunks = list(chunks)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n):
        return self.chunks.pop(0), False


def test_microphone_wait_for_stops_when_the_detector_fires():
    heard = []

    class Detector:
        def accept(self, block):
            heard.append(1)

            return len(heard) == 3

    assert Microphone(lambda: Stream([chunk(0)] * 10)).wait_for(Detector())
    assert len(heard) == 3
    assert not Microphone(lambda: Stream([chunk(0)] * 10)).wait_for(types.SimpleNamespace(accept=lambda b: False), timeout=0.3)


def test_assistant_uses_the_offline_detector_before_the_big_recogniser():
    events = []

    class Mic:
        def wait_for(self, detector, timeout=None):
            events.append("wake")

            return True

        def record(self):
            events.append("record")

            return b"pcm"

    class STT:
        def transcribe(self, pcm):
            events.append("stt")

            return "what time is it"

    bot = VoiceAssistant(STT(), types.SimpleNamespace(speak=lambda t: events.append("say:" + t)), Mic(),
                         lambda goal, confirm: types.SimpleNamespace(summary="Noon."), emit=lambda *_: None,
                         wake_detector=object())
    bot.step()

    assert events == ["wake", "say:Yes?", "record", "stt", "say:Noon."]


def test_assistant_skips_transcribing_until_the_wake_word():
    class Mic:
        def wait_for(self, detector, timeout=None):
            return False

        def record(self):
            raise AssertionError("must not record before the wake word")

    VoiceAssistant(None, None, Mic(), None, emit=lambda *_: None, wake_detector=object()).step()


# -- voice setup ----------------------------------------------------------------------------


def status(**over):
    base = dict(whisper=True, vosk_lib=True, vosk_model=False, piper_lib=True, piper_voice=False)
    base.update(over)

    return base


def test_voice_setup_lists_sizes_asks_and_downloads(monkeypatch, tmp_path):
    monkeypatch.setattr(voice_setup, "voice_status", lambda: status())
    lines, fetched, hf, whisper = [], [], [], []

    def fetcher(url, dest, out=None):
        fetched.append(url)

        with zipfile.ZipFile(dest, "w") as z:
            z.writestr(f"{voice_setup.VOSK_DIR}/README", "x")

    def hf_download(repo_id, filename):
        hf.append(filename)
        path = tmp_path / os.path.basename(filename)
        path.write_bytes(b"v")

        return str(path)

    code = voice_setup.setup_voice(input_fn=lambda p: "y", out=lines.append, fetcher=fetcher, hf_download=hf_download,
                                   whisper_loader=lambda *a, **k: whisper.append(a))

    assert code == 0 and whisper == [("tiny.en",)] and fetched == [voice_setup.VOSK_URL]
    assert [os.path.basename(h) for h in hf] == ["en_US-lessac-low.onnx", "en_US-lessac-low.onnx.json"]
    assert os.path.isdir(voice_setup.vosk_path()) and any("MB" in l for l in lines)
    from riya.paths import riya_home

    assert (riya_home() / "voices" / "en_US-lessac-low.onnx").exists()


def test_voice_setup_declined_or_already_done_or_offline(monkeypatch):
    monkeypatch.setattr(voice_setup, "voice_status", lambda: status())

    assert voice_setup.setup_voice(input_fn=lambda p: "n", out=lambda *a: None) == 1
    monkeypatch.setattr(voice_setup, "voice_status", lambda: status(vosk_model=True, piper_voice=True, whisper=False))
    assert voice_setup.setup_voice(out=lambda *a: None) == 0
    monkeypatch.setenv("RIYA_OFFLINE", "1")
    lines = []
    assert voice_setup.setup_voice(out=lines.append) == 1 and "offline" in lines[0]


def test_voice_setup_tells_you_to_install_the_extras(monkeypatch):
    monkeypatch.setattr(voice_setup, "voice_status", lambda: status(whisper=False, vosk_lib=False, piper_lib=False))
    lines = []

    voice_setup.setup_voice(out=lines.append)

    assert 'pip install "riya[voice]"' in lines[0]

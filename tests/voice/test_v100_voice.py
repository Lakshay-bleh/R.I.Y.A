import struct
import types

import pytest

from riya.voice import VoiceUnavailable
from riya.voice.assistant import VoiceAssistant, parse_yes_no, split_wake_word
from riya.voice.hotkey import make_hotkey_wait, to_pynput
from riya.voice.stt import (
    FasterWhisperSTT,
    Microphone,
    SpeechRecognitionSTT,
    VoskSTT,
    select_stt,
)
from riya.voice.tts import TextToSpeech


# -- TTS ------------------------------------------------------------------------


class Engine:
    def __init__(self, driver="sapi5"):
        self.said = []
        self.props = {}
        self.proxy = types.SimpleNamespace(_driverName=driver)

    def say(self, text):
        self.said.append(text)

    def runAndWait(self):
        pass

    def setProperty(self, key, value):
        self.props[key] = value

    def getProperty(self, key):
        return [types.SimpleNamespace(name="Zira", id="z1")]


def pyttsx3_module(engine):
    return types.SimpleNamespace(init=lambda: engine)


def tts(system="Linux", tools=("spd-say",), ran=None, engine="auto", module=None, **kw):
    ran = ran if ran is not None else []

    def runner(cmd, input=None, timeout=120):
        ran.append((cmd, input))

        return True

    return TextToSpeech(engine, runner=runner, which=lambda n: n if n in tools else None, system=system,
                        pyttsx3_module=module or types.SimpleNamespace(init=lambda: (_ for _ in ()).throw(OSError("no"))),
                        **kw), ran


def test_pyttsx3_is_preferred_and_gets_rate_and_voice():
    engine = Engine()
    speaker, ran = tts(module=pyttsx3_module(engine), rate=170, voice="zira")

    assert speaker.speak("hello") == "pyttsx3"
    assert engine.said == ["hello"] and engine.props["rate"] == 170 and engine.props["voice"] == "z1"
    assert ran == []


def test_silent_dummy_driver_falls_through_to_native():
    speaker, ran = tts(module=pyttsx3_module(Engine("dummy")), tools=("espeak",))

    assert speaker.speak("hi") == "native"
    assert ran[0][0] == ["espeak", "hi"]


@pytest.mark.parametrize("system,tools,expected_first", [
    ("Linux", ("spd-say", "espeak"), "spd-say"),
    ("Linux", ("espeak-ng",), "espeak-ng"),
    ("Darwin", (), "say"),
    ("Windows", ("powershell",), "powershell")])
def test_native_fallback_per_os(system, tools, expected_first):
    speaker, ran = tts(system=system, tools=tools)

    assert speaker.speak("hello there") == "native"
    assert ran[0][0][0] == expected_first


def test_windows_native_speech_receives_text_on_stdin_not_in_the_command():
    speaker, ran = tts(system="Windows", tools=("powershell",))
    speaker.speak("it's \"quoted\" $(rm)")

    assert ran[0][1] == "it's \"quoted\" $(rm)" and "rm" not in ran[0][0][-1]


def test_no_engine_raises_with_enable_instructions():
    speaker, _ = tts(tools=())

    with pytest.raises(VoiceUnavailable, match=r"riya\[voice\]"):
        speaker.speak("hi")


def test_empty_text_is_not_spoken():
    speaker, ran = tts()

    assert speaker.speak("   ") == "none" and ran == []


# -- STT --------------------------------------------------------------------------


def test_faster_whisper_transcribes_int16_pcm_and_reports_confidence():
    np = pytest.importorskip("numpy")
    seen = {}

    class Model:
        def transcribe(self, audio, **kwargs):
            seen["dtype"], seen["max"], seen["kwargs"] = audio.dtype, float(abs(audio).max()), kwargs
            segment = lambda text, start, end, lp, ns: types.SimpleNamespace(text=text, start=start, end=end, avg_logprob=lp, no_speech_prob=ns)

            return [segment(" open ", 0.0, 1.0, -0.2, 0.01), segment("notepad ", 1.0, 2.0, -0.4, 0.03)], None

    pcm = struct.pack("<2h", 16384, -16384)
    result = FasterWhisperSTT(model=Model()).transcribe_detailed(pcm)

    assert FasterWhisperSTT(model=Model()).transcribe(pcm) == "open notepad"
    assert result["text"] == "open notepad" and result["avg_logprob"] == pytest.approx(-0.3) and result["no_speech_prob"] == 0.03
    # 1.4.1: quiet speech is brought up to a normal level (peak 0.7) before recognition
    assert str(seen["dtype"]) == "float32" and seen["max"] == pytest.approx(0.7, abs=0.01)
    # the voice filter and a prompt of common commands are always on
    assert seen["kwargs"]["vad_filter"] is True and "volume" in seen["kwargs"]["initial_prompt"] and seen["kwargs"]["language"] == "en"


def test_silence_reads_as_not_speech_so_it_is_never_acted_on():
    pytest.importorskip("numpy")

    class Model:
        def transcribe(self, audio, **kwargs):
            return [], None

    result = FasterWhisperSTT(model=Model()).transcribe_detailed(b"\x00\x00" * 100)

    assert result["text"] == "" and result["no_speech_prob"] == 1.0 and result["avg_logprob"] < -1.0


def test_vosk_transcribes():
    class Rec:
        def AcceptWaveform(self, data):
            self.data = data

        def FinalResult(self):
            return '{"text": "turn it up"}'

    assert VoskSTT(recognizer=Rec()).transcribe(b"\x00\x00") == "turn it up"


def test_speech_recognition_handles_unknown_and_errors():
    class UnknownValueError(Exception):
        pass

    class RequestError(Exception):
        pass

    class Recognizer:
        mode = "ok"

        def recognize_google(self, audio):
            if self.mode == "unknown":
                raise UnknownValueError()

            if self.mode == "error":
                raise RequestError("offline")

            return " hello "

    module = types.SimpleNamespace(Recognizer=Recognizer, AudioData=lambda *a: a, UnknownValueError=UnknownValueError,
                                   RequestError=RequestError)
    stt = SpeechRecognitionSTT(module)

    assert stt.transcribe(b"x") == "hello"
    stt.recognizer.mode = "unknown"
    assert stt.transcribe(b"x") == ""
    stt.recognizer.mode = "error"
    with pytest.raises(VoiceUnavailable, match="offline"):
        stt.transcribe(b"x")


def test_select_stt_order_and_fallback():
    def missing():
        raise ImportError("nope")

    class Good:
        name = "vosk"

    assert select_stt(factories={"faster-whisper": missing, "vosk": Good}).name == "vosk"
    assert select_stt("vosk", factories={"faster-whisper": lambda: "fw", "vosk": Good}).name == "vosk"


def test_select_stt_none_available_explains_how_to_install():
    def missing():
        raise ImportError

    with pytest.raises(VoiceUnavailable) as error:
        select_stt(factories={"faster-whisper": missing, "vosk": missing})

    assert "pip install" in str(error.value) and "faster-whisper: not installed" in str(error.value)


# -- microphone --------------------------------------------------------------------


def chunk(amplitude):
    return struct.pack("<1600h", *([amplitude] * 1600))


class Stream:
    def __init__(self, chunks):
        self.chunks = list(chunks)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n):
        return (self.chunks.pop(0) if self.chunks else chunk(0)), False


def test_microphone_records_until_silence():
    quiet, loud = chunk(0), chunk(3000)
    mic = Microphone(lambda: Stream([quiet, quiet, loud, loud, quiet, quiet, quiet, quiet, quiet, quiet, quiet, quiet,
                                     quiet, quiet]), silence_seconds=0.5)

    pcm = mic.record()

    assert len(pcm) == (2 + 5) * 3200  # speech then 0.5 s of trailing silence; leading silence dropped


def test_microphone_gives_up_when_nobody_speaks():
    assert Microphone(lambda: Stream([]), wait_seconds=0.5).record() == b""


def test_microphone_without_driver_explains(monkeypatch):
    import builtins

    real = builtins.__import__
    monkeypatch.setattr(builtins, "__import__",
                        lambda n, *a, **k: (_ for _ in ()).throw(ImportError(n)) if n == "sounddevice" else real(n, *a, **k))

    with pytest.raises(VoiceUnavailable, match="microphone"):
        Microphone().record()


# -- wake word + assistant ---------------------------------------------------------------


@pytest.mark.parametrize("text,woke,rest", [
    ("Riya, what's my battery?", True, "what's my battery"),
    ("hey riya turn it up", True, "turn it up"),
    ("ria open notepad", True, "open notepad"),
    ("the weather is nice", False, ""),
    ("Riya", True, "")])
def test_wake_word(text, woke, rest):
    assert split_wake_word(text, ["riya"]) == (woke, rest)


def test_custom_wake_word():
    assert split_wake_word("jarvis lights on", ["jarvis"]) == (True, "lights on")


@pytest.mark.parametrize("text,answer", [("yes please", True), ("Yeah do it", True), ("go ahead", True),
                                         ("no", False), ("no don't", False), ("maybe later", None), ("", None)])
def test_yes_no(text, answer):
    assert parse_yes_no(text) is answer


class Mic:
    def record(self):
        return b"audio"


class ScriptedSTT:
    def __init__(self, *phrases):
        self.phrases = list(phrases)

    def transcribe(self, pcm):
        return self.phrases.pop(0) if self.phrases else ""


class Mouth:
    def __init__(self):
        self.said = []

    def speak(self, text):
        self.said.append(text)


def assistant(phrases, run_goal, **kw):
    mouth = Mouth()
    lines = []

    return VoiceAssistant(ScriptedSTT(*phrases), mouth, Mic(), run_goal, emit=lines.append, **kw), mouth


def test_wake_then_command_runs_agent_and_speaks_summary():
    goals = []
    bot, mouth = assistant(["Riya what is my battery"],
                           lambda goal, confirm: goals.append(goal) or types.SimpleNamespace(summary="Ninety percent."))

    bot.step()

    assert goals == ["what is my battery"] and mouth.said == ["Ninety percent."]


def test_speech_without_wake_word_is_ignored():
    goals = []
    bot, mouth = assistant(["what a lovely day"], lambda g, c: goals.append(g))

    bot.step()

    assert goals == [] and mouth.said == []


def test_wake_word_alone_prompts_then_listens():
    bot, mouth = assistant(["riya", "lock the screen"], lambda g, c: types.SimpleNamespace(summary="Locked."))

    bot.step()

    assert mouth.said == ["Yes?", "Locked."]


def test_voice_confirmation_asks_and_obeys():
    answers = []

    def run_goal(goal, confirm):
        tool = types.SimpleNamespace(name="os.power")
        answers.append(confirm(tool, {"action": "restart"}))

        return types.SimpleNamespace(summary="ok")

    bot, mouth = assistant(["riya restart", "yes"], run_goal)
    bot.step()

    assert answers == [True] and "OK to os power action restart" in mouth.said[0]


def test_voice_confirmation_defaults_to_no_when_unclear():
    outcome = []
    bot, mouth = assistant(["riya shut down", "hmm", "uh"],
                           lambda g, c: outcome.append(c(types.SimpleNamespace(name="os.power"), {})) or
                           types.SimpleNamespace(summary="ok"))

    bot.step()

    assert outcome == [False] and any("will not do it" in s for s in mouth.said)


def test_stop_listening_ends_the_loop():
    bot, mouth = assistant(["riya stop listening"], lambda g, c: None)

    bot.run(max_turns=5)

    assert not bot.running and "Goodbye" in mouth.said[-1]


def test_agent_errors_are_spoken_not_raised():
    def boom(goal, confirm):
        raise RuntimeError("brain offline")

    bot, mouth = assistant(["riya do it"], boom)
    bot.step()

    assert "brain offline" in mouth.said[0]


def test_hotkey_mode_skips_wake_word():
    goals = []
    bot, mouth = assistant(["open the calculator"], lambda g, c: goals.append(g) or types.SimpleNamespace(summary="Opened."),
                           hotkey_wait=lambda: None)

    bot.step()

    assert goals == ["open the calculator"] and mouth.said == ["Listening.", "Opened."]


def test_no_wake_mode_treats_everything_as_a_command():
    goals = []
    bot, _ = assistant(["lights on"], lambda g, c: goals.append(g) or types.SimpleNamespace(summary="ok"),
                       wake_required=False)

    bot.step()

    assert goals == ["lights on"]


def test_hotkey_combo_translation_and_wait():
    assert to_pynput("ctrl+alt+space") == "<ctrl>+<alt>+<space>" and to_pynput("ctrl+k") == "<ctrl>+k"
    registered = {}

    class Listener:
        def __init__(self, mapping):
            registered.update(mapping)

        def start(self):
            pass

    wait = make_hotkey_wait("ctrl+alt+space", Listener)
    import threading

    threading.Timer(0.1, registered["<ctrl>+<alt>+<space>"]).start()
    wait()  # returns once the hotkey callback fires


def test_piper_speaks_sentence_by_sentence_and_stops_between_them(monkeypatch):
    from riya.voice import tts as T

    made, played = [], []
    speaker = T.TextToSpeech(engine="piper", runner=lambda cmd, **k: played.append(cmd) or True, which=lambda n: "/usr/bin/" + n, system="Linux")
    monkeypatch.setattr(speaker, "synthesize_to_file", lambda text, path, *a: made.append(text) or True)

    assert speaker._piper("One. Two. Three.") and made == ["One.", "Two.", "Three."] and len(played) == 3

    made.clear()
    monkeypatch.setattr(speaker, "synthesize_to_file", lambda text, path, *a: (made.append(text), T.stop_all())[0] is None)
    speaker._piper("One. Two. Three.")
    assert made == ["One."]  # stopped after the first sentence was made

import math
import struct
from types import SimpleNamespace

import sys

import pytest

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="needs tee")

from riya.jarvis.agent import AgentResult
from riya.jarvis.models import Budget
from riya.jarvis.voice import (
    MicListener,
    Speaker,
    choose_stt_model,
    find_piper_voice,
    plan_playback,
    VoiceSession,
    clean_for_speech,
    describe_action,
    is_sleep_phrase,
    match_wake,
    parse_yes_no,
    plan_speech,
    rms,
    segment_utterance,
)

WAKE = ["riya", "ria", "reya", "rhea", "riyah"]


@pytest.mark.parametrize("heard,rest", [
    ("Riya, turn on the lights", "turn on the lights"),
    ("hey riya what time is it", "what time is it"),
    ("Hey Ria. Lock the screen", "Lock the screen"),
    ("OK Rhea open firefox", "open firefox"),
    ("riya", ""),
    ("  RIYA!  ", ""),
    ("Riyah what's the weather", "what's the weather"),
])
def test_wake_word_matches(heard, rest):
    assert match_wake(heard, WAKE) == (True, rest)


@pytest.mark.parametrize("heard", [
    "turn on the lights", "the area is nice", "what time is it riya", "maria called", "", "hey there you",
])
def test_wake_word_rejects(heard):
    assert match_wake(heard, WAKE)[0] is False


def test_sleep_phrases_only_when_short():
    assert is_sleep_phrase("stop listening") and is_sleep_phrase("ok goodbye") and is_sleep_phrase("that's all")
    assert not is_sleep_phrase("say goodbye to my mother in a text message")


@pytest.mark.parametrize("text,expected", [
    ("yes", True), ("Yeah sure", True), ("go ahead", True), ("do it", True),
    ("no", False), ("nope", False), ("never mind", False), ("don't", False), ("cancel that", False),
    ("no, yes, wait", False),  # any refusal wins
    ("maybe", None), ("", None), (None, None),
])
def test_yes_no(text, expected):
    assert parse_yes_no(text) is expected


def test_clean_for_speech():
    assert clean_for_speech("**Done** — see [the docs](http://x.y) `now` 🎉") == "Done — see the docs now"

    long = "First sentence here. " * 50
    cleaned = clean_for_speech(long, max_chars=100)

    assert len(cleaned) <= 100 and cleaned.endswith(".")


# ---- speech backends ----

def have(*present):
    return lambda command: command in present


def test_speech_backend_selection():
    assert plan_speech("mac", have("say"), "hi") == (["say"], "hi", None)
    assert plan_speech("linux", have("espeak-ng", "espeak"), "hi")[0] == ["espeak-ng", "--stdin"]
    assert plan_speech("linux", have("espeak"), "hi")[0] == ["espeak", "--stdin"]
    assert plan_speech("linux", have("spd-say"), "-rf /")[0] == ["spd-say", "-w", "--", "-rf /"]
    assert plan_speech("linux", have(), "hi") is None
    assert plan_speech("mac", have(), "hi") is None


def test_speech_text_is_never_part_of_a_powershell_command():
    args, stdin, env = plan_speech("windows", have("powershell"), "'; calc; '")

    assert env == {"RIYA_SAY": "'; calc; '"} and "calc" not in args[-1]


def test_custom_tts_command_gets_text_on_stdin():
    assert plan_speech("linux", have(), "hello", "piper --model en --output-raw") == (
        ["piper", "--model", "en", "--output-raw"], "hello", None)


@posix_only
def test_speaker_runs_the_backend(tmp_path, monkeypatch):
    out = tmp_path / "said.txt"
    speaker = Speaker(custom_command=f"tee {out}")

    assert speaker.available()
    assert speaker.speak("Hello **world**") is True
    assert out.read_text() == "Hello world"
    assert speaker.speak("   ") is False


@posix_only
def test_overlapping_speech_queues_instead_of_cutting_off(tmp_path):
    import threading

    out = tmp_path / "said.txt"
    speaker = Speaker(custom_command=f"tee -a {out}")
    threads = [threading.Thread(target=speaker.speak, args=(f"line {i}",)) for i in range(4)]

    for t in threads:
        t.start()

    for t in threads:
        t.join()

    assert sorted(out.read_text().split("line ")[1:]) == ["0", "1", "2", "3"]


def test_speaker_without_engine(monkeypatch):
    monkeypatch.setattr(Speaker, "_system", staticmethod(lambda: "linux"))
    monkeypatch.setattr(Speaker, "_have", staticmethod(lambda c: False))

    assert not Speaker().available() and Speaker().speak("hi") is False


# ---- speech segmentation ----

RATE = 16000
BLOCK = 480  # 30 ms


def tone(amplitude, blocks):
    block = struct.pack(f"<{BLOCK}h", *[
        int(amplitude * math.sin(i / 3)) for i in range(BLOCK)
    ])

    return [block] * blocks


def test_rms():
    assert rms(b"") == 0.0
    assert rms(tone(0, 1)[0]) == 0.0
    assert 6000 < rms(tone(10000, 1)[0]) < 8000


def test_segment_cuts_speech_between_silences():
    stream = tone(0, 20) + tone(8000, 30) + tone(0, 40) + tone(8000, 99)
    audio = segment_utterance(iter(stream), RATE, threshold=1000)
    blocks = len(audio) // (BLOCK * 2)

    # pre-roll(4) + speech(30) + trailing silence until 0.8s (27 blocks), then it stops.
    assert 55 < blocks < 70


def test_pure_silence_or_a_click_gives_nothing():
    assert segment_utterance(iter(tone(0, 100)), RATE, threshold=1000) is None
    assert segment_utterance(iter(tone(8000, 2) + tone(0, 100)), RATE, threshold=1000) is None


def test_idle_timeout_returns_none_instead_of_blocking_forever():
    def endless():
        while True:
            yield tone(0, 1)[0]

    assert segment_utterance(endless(), RATE, threshold=1000, idle_timeout_s=0.5) is None


def test_max_length_caps_a_never_ending_speaker():
    def endless():
        while True:
            yield tone(8000, 1)[0]

    audio = segment_utterance(endless(), RATE, threshold=1000, max_s=1.0)

    assert len(audio) / 2 / RATE <= 1.1


# ---- session ----

class FakeAgent:
    def __init__(self, answer="Done.", boom=False):
        self.answer, self.boom = answer, boom
        self.confirm = "original"
        self.goals, self.confirm_during_run = [], None

    def run(self, goal):
        self.goals.append(goal)
        self.confirm_during_run = self.confirm

        if self.boom:
            raise RuntimeError("x")

        return AgentResult(self.answer)


class FakeListener:
    def __init__(self, *heard):
        self.heard = list(heard)
        self.timeouts = []

    def listen(self, timeout=None, accurate=False):
        self.timeouts.append(timeout)
        return self.heard.pop(0) if self.heard else None


class FakeSpeaker:
    def __init__(self):
        self.said = []

    def speak(self, text):
        self.said.append(text)


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


def session(agent=None, listener=None, clock=None):
    speaker = FakeSpeaker()

    return VoiceSession(agent or FakeAgent(), listener or FakeListener(), speaker,
                        wake_words=WAKE, follow_up_s=8, clock=clock or Clock()), speaker


def test_ignores_speech_without_the_wake_word():
    s, speaker = session()

    assert s.handle("turn on the lights") == "ignored" and s.handle(None) == "silence"
    assert s.agent.goals == [] and speaker.said == []


def test_wake_word_with_command_runs_agent_and_speaks_answer():
    s, speaker = session(FakeAgent("Lights are on."))

    assert s.handle("Riya turn on the lights") == "answered"
    assert s.agent.goals == ["turn on the lights"] and speaker.said == ["Lights are on."]


def test_bare_wake_word_prompts_then_next_sentence_needs_no_wake_word():
    s, speaker = session()

    assert s.handle("Riya") == "woke" and speaker.said == ["Yes?"]
    assert s.handle("what time is it") == "answered" and s.agent.goals == ["what time is it"]


def test_follow_up_window_expires():
    clock = Clock()
    s, _ = session(clock=clock)
    s.handle("riya hello")

    clock.now += 5
    assert s.handle("and another thing") == "answered"

    clock.now += 9
    assert s.handle("and another thing") == "ignored"


def test_sleep_phrase_ends_the_attentive_window():
    s, speaker = session()
    s.handle("riya hello")

    assert s.handle("stop listening") == "sleep" and speaker.said[-1] == "Standing by."
    assert s.handle("what time is it") == "ignored"


def test_agent_failure_is_apologised_for_not_raised():
    s, speaker = session(FakeAgent(boom=True))

    assert s.handle("riya do it") == "answered" and "went wrong" in speaker.said[0]


def test_spoken_confirmation_is_wired_in_only_during_the_run():
    agent = FakeAgent()
    s, _ = session(agent)
    s.handle("riya lock the door")

    assert agent.confirm_during_run == s._confirm and agent.confirm == "original"


def tool(name):
    return SimpleNamespace(name=name)


def test_confirm_yes_no_and_unclear():
    s, speaker = session(listener=FakeListener("yes please do"))
    assert s._confirm(tool("power.shutdown"), {}) is True and speaker.said == ["Shall I power shutdown?"]

    s, _ = session(listener=FakeListener("nope"))
    assert s._confirm(tool("home.secure"), {"target": "front door", "action": "unlock"}) is False

    s, speaker = session(listener=FakeListener("mumble", "maybe"))
    assert s._confirm(tool("x.y"), {}) is False and speaker.said[-1] == "I'll take that as a no."

    s, _ = session(listener=FakeListener(None, None))
    assert s._confirm(tool("x.y"), {}) is False  # silence is never consent


def test_describe_action_is_speakable():
    assert describe_action(tool("home.secure"), {"target": "front door", "action": "unlock"}) == \
        "home secure target front door, action unlock"


def test_run_loop_stops_on_request():
    listener = FakeListener("riya hi")
    s, speaker = session(listener=listener)

    original = listener.listen

    def listen(timeout=None, accurate=False):
        heard = original(timeout)

        if heard is None:
            s.stop()

        return heard

    listener.listen = listen
    s.run()

    assert speaker.said == ["Done."]


# ---- better local models ----

def test_whisper_model_scales_with_hardware():
    assert choose_stt_model(Budget(ram_mb=32000, vram_mb=12000, gpu=True, cores=8)) == "large-v3-turbo"
    assert choose_stt_model(Budget(ram_mb=32000, vram_mb=4000, gpu=True, cores=8)) == "small.en"
    assert choose_stt_model(Budget(ram_mb=32000, cores=16)) == "small.en"
    assert choose_stt_model(Budget(ram_mb=8000, cores=4)) == "base.en"
    assert choose_stt_model(Budget(ram_mb=4000, cores=2)) == "tiny.en"
    assert choose_stt_model(Budget(ram_mb=8000, cores=4), language="de") == "base"  # multilingual variant


def test_piper_voice_is_found_in_the_riya_voice_folder(tmp_path, monkeypatch):
    from riya.jarvis.settings import riya_home

    assert find_piper_voice() == ""

    voices = riya_home() / "voices"
    voices.mkdir(parents=True)
    (voices / "en_US-amy-medium.onnx").write_bytes(b"x")

    assert find_piper_voice().endswith("en_US-amy-medium.onnx")

    explicit = tmp_path / "mine.onnx"
    explicit.write_bytes(b"x")

    assert find_piper_voice(str(explicit)) == str(explicit)


def test_playback_commands():
    assert plan_playback("mac", have("afplay"), "a.wav") == (["afplay", "a.wav"], None)
    assert plan_playback("linux", have("aplay"), "a.wav") == (["aplay", "-q", "a.wav"], None)
    assert plan_playback("linux", have("paplay", "aplay"), "a.wav")[0][0] == "paplay"
    assert plan_playback("linux", have(), "a.wav") is None

    args, env = plan_playback("windows", have("powershell"), "C:\\a b.wav")

    assert env == {"RIYA_WAV": "C:\\a b.wav"} and "a b.wav" not in args[-1]


def piper_speaker(monkeypatch, tmp_path, present=("piper", "aplay")):
    voice = tmp_path / "v.onnx"
    voice.write_bytes(b"x")
    monkeypatch.setattr(Speaker, "_system", staticmethod(lambda: "linux"))
    monkeypatch.setattr(Speaker, "_have", staticmethod(lambda c: c in present))

    return Speaker(piper_voice=str(voice)), voice


def test_piper_synthesises_then_plays_and_cleans_up(monkeypatch, tmp_path):
    speaker, voice = piper_speaker(monkeypatch, tmp_path)
    runs = []

    def fake_run(self, args, stdin=None, env=None, block=True):
        runs.append((list(args), stdin))

        if args[0] == "piper":
            open(args[args.index("--output_file") + 1], "wb").write(b"RIFFdata")

    monkeypatch.setattr(Speaker, "_run", fake_run)

    assert speaker.available() and speaker.speak("Hello **there**") is True

    synth, play = runs

    assert synth[0][:3] == ["piper", "--model", str(voice)] and synth[1] == "Hello there"
    assert play[0][:2] == ["aplay", "-q"]

    import os

    assert not os.path.exists(play[0][-1])  # temp wav removed


def test_piper_failure_falls_back_to_the_os_voice(monkeypatch, tmp_path):
    speaker, _ = piper_speaker(monkeypatch, tmp_path, present=("piper", "aplay", "espeak-ng"))
    runs = []

    def fake_run(self, args, stdin=None, env=None, block=True):
        runs.append(args[0])  # piper writes nothing: empty wav

    monkeypatch.setattr(Speaker, "_run", fake_run)
    speaker.speak("hello")

    assert runs == ["piper", "espeak-ng"]


def test_piper_needs_a_voice_and_a_player(monkeypatch, tmp_path):
    speaker, _ = piper_speaker(monkeypatch, tmp_path, present=("piper",))  # no player

    assert speaker._piper() is None

    speaker, _ = piper_speaker(monkeypatch, tmp_path, present=("aplay",))  # no piper binary

    assert speaker._piper() is None


def test_custom_command_beats_piper(monkeypatch, tmp_path):
    speaker, _ = piper_speaker(monkeypatch, tmp_path)
    speaker.custom = "my-tts"

    assert speaker._piper() is None


class Transcriber:
    def __init__(self, text):
        self.text, self.calls = text, 0

    def transcribe(self, pcm, rate=16000):
        self.calls += 1
        return self.text


class StubMic(MicListener):
    def _chunks(self):
        return iter(tone(0, 5) + tone(8000, 20) + tone(0, 40))


def test_the_accurate_model_only_runs_when_riya_is_addressed():
    wake, accurate = Transcriber("riya turn on the lights"), Transcriber("Riya, turn on the lights")
    mic = StubMic(accurate, wake, WAKE)
    mic.threshold = 1000

    assert mic.listen() == "Riya, turn on the lights" and (wake.calls, accurate.calls) == (1, 1)

    wake, accurate = Transcriber("what a lovely day"), Transcriber("never used")
    mic = StubMic(accurate, wake, WAKE)
    mic.threshold = 1000

    assert mic.listen() == "what a lovely day" and accurate.calls == 0  # overheard chatter stays cheap


def test_the_accurate_model_also_runs_mid_conversation_and_for_confirmations():
    wake, accurate = Transcriber("and the kitchen"), Transcriber("And the kitchen too.")
    mic = StubMic(accurate, wake, WAKE)
    mic.threshold = 1000
    mic.attentive = lambda: True

    assert mic.listen() == "And the kitchen too."

    wake, accurate = Transcriber("yes"), Transcriber("Yes.")
    mic = StubMic(accurate, wake, WAKE)
    mic.threshold = 1000

    assert mic.listen(accurate=True) == "Yes."


def test_a_single_model_setup_transcribes_once():
    only = Transcriber("riya hello")
    mic = StubMic(only, None, WAKE)
    mic.threshold = 1000
    mic.listen()

    assert only.calls == 1


def test_session_tells_the_listener_when_it_is_attentive():
    clock = Clock()
    mic = StubMic(Transcriber("x"), None, WAKE)
    s = VoiceSession(FakeAgent(), mic, FakeSpeaker(), wake_words=WAKE, clock=clock)

    assert mic.attentive() is False

    s.handle("riya hello")

    assert mic.attentive() is True


# ---- whisper wrapper ----

def fake_faster_whisper(monkeypatch):
    import sys
    from types import ModuleType

    seen = {"inits": []}

    class WhisperModel:
        def __init__(self, name, device="auto", compute_type="default"):
            seen["inits"].append((name, device, compute_type))

        def transcribe(self, audio, language=None, beam_size=5, vad_filter=False):
            seen["transcribe"] = {"language": language, "beam_size": beam_size,
                                  "vad_filter": vad_filter, "samples": len(audio)}

            return iter([SimpleNamespace(text=" hello "), SimpleNamespace(text="world ")]), None

    module = ModuleType("faster_whisper")
    module.WhisperModel = WhisperModel
    monkeypatch.setitem(sys.modules, "faster_whisper", module)

    from riya.jarvis.voice import WhisperTranscriber

    WhisperTranscriber._loaded.clear()

    return seen, WhisperTranscriber


def test_whisper_wrapper_uses_the_library_correctly(monkeypatch):
    pytest.importorskip("numpy")
    seen, Whisper = fake_faster_whisper(monkeypatch)
    pcm = struct.pack("<4h", 0, 1000, -1000, 5)

    assert Whisper("base.en", "en", gpu=False).transcribe(pcm) == "hello world"
    assert seen["inits"] == [("base.en", "cpu", "int8")]
    assert seen["transcribe"] == {"language": "en", "beam_size": 1, "vad_filter": True, "samples": 4}

    Whisper("large-v3-turbo", "de", gpu=True).transcribe(pcm)

    assert seen["inits"][-1] == ("large-v3-turbo", "cuda", "float16") and seen["transcribe"]["language"] == "de"


def test_whisper_models_are_loaded_once_and_shared(monkeypatch):
    pytest.importorskip("numpy")
    seen, Whisper = fake_faster_whisper(monkeypatch)
    pcm = struct.pack("<2h", 1, 2)

    for _ in range(3):
        Whisper("tiny.en").transcribe(pcm)

    assert len(seen["inits"]) == 1


def test_english_only_models_force_english_and_multilingual_ones_autodetect(monkeypatch):
    seen, Whisper = fake_faster_whisper(monkeypatch)

    assert Whisper("base.en", "fr").language == "en"
    assert Whisper("base", "").language is None and Whisper("base", "fr").language == "fr"


def test_faster_whisper_api_matches_what_we_call():
    """Catches API drift in the real library, when it is installed."""

    import inspect

    faster_whisper = pytest.importorskip("faster_whisper")
    utils = pytest.importorskip("faster_whisper.utils")

    assert {"device", "compute_type"} <= set(inspect.signature(faster_whisper.WhisperModel.__init__).parameters)
    assert {"language", "beam_size", "vad_filter"} <= set(
        inspect.signature(faster_whisper.WhisperModel.transcribe).parameters)

    for name in ("tiny.en", "base.en", "small.en", "tiny", "base", "small", "large-v3-turbo"):
        assert name in utils._MODELS, name


# ---- barge-in: talking over her ----

from riya.jarvis.voice import BargeInDetector  # noqa: E402


def run_detector(stream, **kw):
    detector = BargeInDetector(**kw)

    for number, chunk in enumerate(stream):
        if detector.feed(chunk):
            return number, detector

    return None, detector


def test_her_own_echo_never_interrupts_her_even_when_it_varies():
    # Quiet start, a 3x louder word, pauses: all her.
    echo = tone(1500, 20) + tone(300, 5) + tone(3000, 20) + tone(200, 10) + tone(2800, 40) + tone(100, 30)

    assert run_detector(echo, floor=400)[0] is None


def test_a_sustained_louder_voice_interrupts_after_the_minimum_time():
    stream = tone(1500, 50) + tone(14000, 40)
    hit, detector = run_detector(stream, floor=400)

    assert hit is not None and 50 <= hit <= 50 + 14  # ~0.3 s after the voice began
    assert detector.spoken() and len(detector.spoken()) >= 4


def test_a_cough_or_click_does_not_interrupt():
    stream = tone(1500, 50) + tone(14000, 4) + tone(1500, 50)

    assert run_detector(stream, floor=400)[0] is None


def test_gaps_between_words_do_not_cancel_an_interruption():
    stream = tone(1500, 50) + tone(14000, 6) + tone(1500, 3) + tone(14000, 6) + tone(1500, 3) + tone(14000, 6)

    assert run_detector(stream, floor=400)[0] is not None


def test_a_voice_that_ramps_up_is_not_learned_as_echo():
    ramp = [t for amp in (2000, 3000, 4500, 6500, 9500, 14000) for t in tone(amp, 3)]
    stream = tone(1500, 50) + ramp + tone(14000, 30)

    assert run_detector(stream, floor=400)[0] is not None


def test_the_trigger_has_a_floor_for_headphones():
    # No echo at all: ordinary room noise must not trigger, speech must.
    assert run_detector(tone(150, 80), floor=400)[0] is None
    assert run_detector(tone(150, 40) + tone(3000, 30), floor=400)[0] is not None


class ChunkListener(FakeListener):
    """A listener that can be talked over: `interrupt_after` chunks of quiet echo, then a loud voice."""

    rate = RATE
    threshold = 300.0

    def __init__(self, *heard, interrupt=True):
        super().__init__(*heard)
        self.interrupt = interrupt
        self.flushed = 0
        self.prefixes = []

    def flush(self):
        self.flushed += 1

    def chunks(self):
        yield from tone(1500, 50)

        if self.interrupt:
            yield from tone(14000, 60)
        else:
            yield from tone(1500, 400)

    def listen(self, timeout=None, accurate=False, prefix=()):
        self.prefixes.append(len(prefix))

        return super().listen(timeout, accurate)


class SlowSpeaker(FakeSpeaker):
    """Speaks until stopped (or for a long time)."""

    def __init__(self):
        super().__init__()
        import threading

        self.halt = threading.Event()
        self.stopped = False

    def speak(self, text):
        self.said.append(text)
        self.halt.wait(5)

    def stop(self):
        self.stopped = True
        self.halt.set()


def test_session_stops_talking_when_interrupted_and_hands_over_the_audio():
    listener, speaker = ChunkListener("riya what time is it"), SlowSpeaker()
    voice = VoiceSession(FakeAgent("It is noon."), listener, speaker, wake_words=WAKE, barge_in=True)

    voice._say("A very long answer")

    assert speaker.stopped and listener.flushed == 1 and len(voice._carry) >= 4

    voice.stopped.set()
    voice._attentive_until = 1e12
    voice._hear()

    assert listener.prefixes[-1] >= 4 and voice._carry == []  # your words are used once


def test_session_lets_her_finish_when_nobody_interrupts():
    listener, speaker = ChunkListener(interrupt=False), SlowSpeaker()
    speaker.halt.set()  # she finishes at once
    voice = VoiceSession(FakeAgent(), listener, speaker, wake_words=WAKE, barge_in=True)

    voice._say("Short answer")

    assert not speaker.stopped and voice._carry == []


def test_barge_in_needs_a_listener_with_a_stream():
    voice = VoiceSession(FakeAgent(), FakeListener(), FakeSpeaker(), wake_words=WAKE, barge_in=True)

    assert voice.barge_in is False  # a listener with no chunks() cannot be talked over


def test_an_interrupting_phrase_becomes_the_next_request_in_the_run_loop():
    listener = ChunkListener("what is the weather", None, None)
    speaker = SlowSpeaker()
    agent = FakeAgent("First answer.")
    voice = VoiceSession(agent, listener, speaker, wake_words=WAKE, barge_in=True)
    first = listener.heard[:]

    voice._say("long")  # interrupted
    assert voice._carry

    import threading

    def stop_soon():
        import time

        time.sleep(0.5)
        voice.stop()

    threading.Thread(target=stop_soon, daemon=True).start()
    voice.run()

    assert agent.goals == ["what is the weather"] and first  # handled without a wake word


def test_listener_keeps_one_stream_open_and_drops_old_audio(monkeypatch):
    import itertools

    produced = itertools.count()
    listener = MicListener(SimpleNamespace(transcribe=lambda pcm, rate=16000: ""))

    def fake_raw(ready=None):
        if ready is not None:
            ready.set()

        for number in produced:
            yield number.to_bytes(2, "little") * 480

    monkeypatch.setattr(listener, "_raw_chunks", fake_raw)
    listener.open()

    try:
        first = next(listener.chunks())
        listener.flush()
        after = next(listener.chunks())

        assert first and after and int.from_bytes(after[:2], "little") > int.from_bytes(first[:2], "little")
    finally:
        listener.close()

    assert listener._reader is None
    listener.open()  # reopening works
    listener.close()


def test_a_missing_microphone_is_reported(monkeypatch):
    listener = MicListener(SimpleNamespace(transcribe=lambda pcm, rate=16000: ""))

    def broken(ready=None):
        raise OSError("no input device")
        yield

    monkeypatch.setattr(listener, "_raw_chunks", broken)

    with pytest.raises(RuntimeError, match="microphone"):
        listener.open()


def test_listen_accepts_a_prefix_of_already_captured_audio():
    listener = MicListener(SimpleNamespace(transcribe=lambda pcm, rate=16000: "hello there"), wake_words=WAKE)
    listener.threshold = 1000
    listener._chunks = lambda: iter(tone(8000, 10) + tone(0, 40))
    heard = listener.listen(accurate=True, prefix=tone(8000, 20))

    assert heard == "hello there"

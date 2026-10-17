import math
import struct
from types import SimpleNamespace

import sys

import pytest

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="needs tee")

from riya.jarvis.agent import AgentResult
from riya.jarvis.voice import (
    Speaker,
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

    def listen(self, timeout=None):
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

    def listen(timeout=None):
        heard = original(timeout)

        if heard is None:
            s.stop()

        return heard

    listener.listen = listen
    s.run()

    assert speaker.said == ["Done."]

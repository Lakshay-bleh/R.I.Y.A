"""1.5.3: from the owner's real attempts on 12-13 Dec.

- "Riya, play Talwinder on YouTube" was guessed as Malayalam (weakly), written in Hindi script and answered in Bengali;
- "Riya, close." was refused as too short instead of closing;
- the command took 6-8 s to read: a whole extra speech-model pass ran just to see whether a command followed "Riya".
"""

import types

from riya.voice.stt import pick_language
from riya.wake.session import PopupSession


def test_a_weak_guess_of_another_language_falls_back_to_english():
    assert pick_language([("ml", 0.35), ("hi", 0.3), ("en", 0.2), ("bn", 0.15)])[0] == "en"
    assert pick_language([("hi", 0.45), ("en", 0.4)])[0] == "en"


def test_clear_hindi_and_clear_other_languages_still_win():
    assert pick_language([("hi", 0.85), ("en", 0.1)])[0] == "hi"
    assert pick_language([("ta", 0.9), ("en", 0.05)])[0] == "ta"


def test_close_is_a_goodbye_not_a_fragment():
    assert PopupSession._is_closer("close")


def test_the_wake_listener_answers_whether_a_command_followed():
    from riya.wake.assistant import Assistant

    fake = types.SimpleNamespace(wake=types.SimpleNamespace(detector=types.SimpleNamespace(last_hit={})))
    assert Assistant.wake_had_command(fake) is None
    fake.wake.detector.last_hit = {"words": [("ria", 0.9)]}
    assert Assistant.wake_had_command(fake) is False
    fake.wake.detector.last_hit = {"words": [("hey", 1.0), ("ria", 0.9), ("[unk]", 1.0)]}
    assert Assistant.wake_had_command(fake) is True


class Capture:
    def __init__(self):
        self.audio, self.start_timeout, self.elapsed, self.heard, self.any_speech = bytearray(b"\0\0" * 1600), 6.0, 0.5, True, 1.0

    def wait(self, cancel=None):
        return bytes(self.audio)


def test_no_extra_speech_pass_when_the_wake_listener_already_knows():
    calls = []
    session = PopupSession(listen=None, transcribe=lambda pcm: calls.append(1) or {"text": "x"}, submit=None, speak=None,
                           chime=None, open_view=None, wake_had_command=lambda: True)
    capture = Capture()
    heard, audio = session._after_wake(capture)

    assert calls == [] and heard is None and capture.start_timeout <= 1.5


def test_indian_english_guessed_as_hindi_stays_english_when_the_english_reading_is_sure():
    from riya.voice.stt import transcribe_with_details

    class Model:
        model = types.SimpleNamespace(is_multilingual=True)
        calls = []

        def detect_language(self, audio, **kw):
            raise AssertionError("not needed: the English reading was sure")

        def transcribe(self, audio, **kw):
            self.calls.append(kw["language"])

            return [types.SimpleNamespace(text=" What's my favourite colour?", start=0, end=1, avg_logprob=-0.3, no_speech_prob=0.02)], None

    out = transcribe_with_details(Model(), b"\x10\x00" * 16000)
    assert out["language"] == "en" and out["text"] == "What's my favourite colour?" and Model.calls == ["en"]


def test_what_is_my_x_is_answered_from_what_the_user_said(tmp_path, monkeypatch):
    from riya.wake.learn import USER, Memories

    class Memory:
        def __init__(self, value):
            self.value, self.tags = value, [USER]

    memories = Memories.__new__(Memories)
    monkeypatch.setattr(Memories, "_with_tag", lambda self, tag: [Memory("my favourite colour is red"), Memory("my favourite colour is blue")])

    assert memories.direct_answer("what is my favourite colour") == "Your favourite colour is blue."
    assert memories.direct_answer("What's my favourite colour?") == "Your favourite colour is blue."
    assert memories.direct_answer("what is my car") is None
    assert memories.direct_answer("what is the capital of Japan") is None


def test_closing_while_it_speaks_stops_the_voice_and_the_next_popup_gets_the_typing():
    import threading
    import time as _time

    from riya.wake.intents import Intent

    stop = threading.Event()
    answers = []

    def speak(text):
        stop.wait(5)  # a long spoken answer, until it is stopped

    session = PopupSession(listen=lambda t, c=None: b"", transcribe=lambda pcm: {"text": ""}, submit=None, speak=speak,
                           chime=lambda: None, open_view=lambda mode: None, follow_up_seconds=0, heard_seconds=0,
                           fast=lambda goal: Intent("x", lambda: answers.append(goal) or f"did {goal}"), stop_speaking=stop.set)
    session.start_typed()
    session.act("submit", "first")
    _time.sleep(0.5)
    session.close()  # while "did first" is being spoken
    session.start_typed()  # reopened straight away
    session.act("submit", "second")
    deadline = _time.time() + 5

    while "second" not in answers and _time.time() < deadline:
        _time.sleep(0.05)

    assert stop.is_set() and answers == ["first", "second"]


def test_a_popup_opened_while_a_long_answer_is_still_being_voiced_keeps_its_typing():
    import time as _time

    from riya.wake.intents import Intent

    answers = []
    session = PopupSession(listen=lambda t, c=None: b"", transcribe=lambda pcm: {"text": ""}, submit=None,
                           speak=lambda text: _time.sleep(1.5) if text.startswith("did first") else None,  # voicing that ignores stop
                           chime=lambda: None, open_view=lambda mode: None, follow_up_seconds=0, heard_seconds=0,
                           fast=lambda goal: Intent("x", lambda: answers.append(goal) or f"did {goal}"))
    session._wait_closing = lambda seconds=3.0: None  # don't wait: the old session is certainly still busy here
    session.start_typed()
    session.act("submit", "first")
    _time.sleep(0.3)
    session.close()
    session.start_typed()
    session.act("submit", "second")
    deadline = _time.time() + 6

    while "second" not in answers and _time.time() < deadline:
        _time.sleep(0.05)

    assert answers == ["first", "second"]

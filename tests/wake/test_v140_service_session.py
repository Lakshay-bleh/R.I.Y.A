import json
import threading
import time
import types

import pytest

from riya.wake import config, hotkey
from riya.wake.detector import BLOCK_BYTES
from riya.wake.intents import Intent, match, normalise, to_number, weather_for
from riya.wake.launcher import ViewHost, view_command, view_env
from riya.wake.mic import MicError, MicSource, ProcessMic, SoundDeviceMic, choose_source
from riya.wake.service import WakeService
from riya.wake.session import AGAIN, PopupSession
from riya.wake.views.common import Api, bottom_centre, describe, system_is_dark
from riya.wake.voicelog import log_turn


def block(level=0):
    import struct

    return struct.pack("<1600h", *([level] * 1600))


# ------------------------------------------------------------------ intents


@pytest.mark.parametrize("text,name,changes", [
    ("Riya, set the volume to 30.", "volume", True), ("set the volume to thirty percent", "volume", True), ("Set volume to 100%", "volume", True),
    ("volume up", "volume up", True), ("turn it down", "volume down", True), ("mute", "mute", True), ("unmute", "unmute", True),
    ("set brightness to fifty percent", "brightness", True), ("brighter", "brightness up", True), ("dim the screen", "brightness down", True),
    ("what's my battery level", "battery", False), ("how much battery do I have", "battery", False), ("what time is it?", "time", False),
    ("what's the date today", "date", False), ("what's the weather in Delhi", "weather", False), ("lock the screen", "lock", True),
    ("take a screenshot", "screenshot", True), ("turn off wifi", "wifi", True), ("Turn on Bluetooth", "bluetooth", True), ("pause", "media pause", False),
    ("next song", "media next", False), ("open YouTube and play lofi music", "youtube", False), ("Riya open YouTube and play lofi music", "youtube", False),
    ("play some jazz on youtube", "youtube", False), ("search for python tutorials", "search", False), ("open github.com", "open", False),
    ("open calculator", "open", False), ("Riya re-open YouTube", "open", False),
])
def test_common_commands_take_the_fast_path(text, name, changes):
    found = match(text)

    assert found is not None and found.name == name and found.changes is changes, text


@pytest.mark.parametrize("text", [
    "what's my battery and volume", "turn the volume up and mute", "write me a poem about the sea", "open the file report.pdf",
    "delete everything", "set the volume", "what is the weather", "remind me to call mom tomorrow", "", "um",
    "please explain how photosynthesis works in plain words for a ten year old child",
])
def test_everything_else_goes_to_the_agent(text):
    assert match(text) is None, text


def test_search_queries_may_contain_and():
    assert match("search for cats and dogs").name == "search"


def run_intent(text, results=None, **extra):
    calls = []

    def runner(tool, args):
        calls.append((tool, args))

        return (results or {}).get(tool, {"volume": args.get("level", 50), "percent": 80, "plugged_in": True, "present": True,
                                          "brightness": args.get("level", 50), "muted": False})

    return match(text).run(runner), calls


def test_volume_and_media_actions_call_the_right_tools():
    assert run_intent("set the volume to thirty")[1] == [("os.volume_set", {"level": 30})]
    said, calls = run_intent("volume up", {"os.volume_get": {"volume": 95}})
    assert calls[-1] == ("os.volume_set", {"level": 100}) and said == "Volume 100 percent."
    assert run_intent("set the volume to 500")[1] == [("os.volume_set", {"level": 100})]  # clamped
    assert run_intent("mute")[1] == [("os.mute", {"muted": True})] and run_intent("unmute")[1] == [("os.mute", {"muted": False})]
    assert run_intent("pause")[1] == [("os.media_control", {"action": "pause"})]
    assert run_intent("turn off wifi")[1] == [("os.wifi_set", {"enabled": False})]
    assert run_intent("turn on bluetooth")[1] == [("os.bluetooth_set", {"enabled": True})]
    assert run_intent("lock the screen")[1] == [("os.lock", {})]
    assert run_intent("battery")[0].startswith("Battery is at 80 percent, charging")


def test_time_and_date_need_no_tool():
    said, calls = run_intent("what time is it")

    assert calls == [] and said.startswith("It is ") and run_intent("what's the date")[0].startswith("Today is ")


def test_web_actions_open_only_web_addresses_through_the_browser(monkeypatch):
    opened = []
    monkeypatch.setattr("riya.wake.intents.webbrowser.open", lambda url: opened.append(url) or True)
    # 1.4.3: "play" starts the first result; with YouTube unreachable it falls back to the results page
    monkeypatch.setattr("riya.wake.intents.first_video", lambda query, get=None: None)
    said, _ = run_intent("open youtube and play lofi music")

    assert opened == ["https://www.youtube.com/results?search_query=lofi+music"] and "lofi music" in said
    run_intent("open github.com")
    run_intent("search for python tutorials")
    assert opened[1:] == ["https://github.com", "https://www.google.com/search?q=python+tutorials"]
    from riya.wake.intents import open_url

    with pytest.raises(ValueError):
        open_url("file:///etc/passwd")
    with pytest.raises(ValueError):
        open_url("javascript:alert(1)")


def test_open_app_uses_a_fixed_list_and_never_runs_arbitrary_programs(monkeypatch):
    from riya.wake.intents import _open_thing

    # 1.4.1 also opens installed apps (desktop entries only); none here, so only the fixed list counts
    monkeypatch.setattr("riya.wake.apps.installed_apps", lambda system=None, env=None: [])

    started = []
    go = _open_thing("calculator", "linux", popen=lambda cmd, **kw: started.append(cmd), which=lambda n: "/usr/bin/" + n)
    # the command may be wrapped in `systemd-run` so it survives a daemon restart, but it is still the fixed one
    assert go(None) == "Opening calculator." and started and started[0][-1] == "gnome-calculator"

    with pytest.raises(LookupError):
        _open_thing("rm -rf", "linux", popen=lambda *a, **k: started.append("BAD"), which=lambda n: "/x")(None)

    with pytest.raises(LookupError):
        _open_thing("calculator", "linux", popen=lambda *a, **k: None, which=lambda n: None)(None)

    assert "BAD" not in started


def test_weather_from_open_meteo_with_friendly_failures():
    def get(url, **kw):
        if "geocoding" in url:
            return {"results": [{"name": "Delhi", "latitude": 28.6, "longitude": 77.2}]} if kw["params"]["name"] == "Delhi" else {}

        return {"current_weather": {"temperature": 24.4, "windspeed": 9.6, "weathercode": 2}}

    assert weather_for("Delhi", get) == "In Delhi it is 24 degrees and partly cloudy, wind 10 kilometres per hour."
    assert "could not find" in weather_for("Atlantisville", get)
    assert "could not reach" in weather_for("Delhi", lambda *a, **k: (_ for _ in ()).throw(ConnectionError()))


def test_number_words_and_normalising():
    assert [to_number(x) for x in ("30", "thirty", "forty-five", "fifty percent", "ninety five", "full", "banana")] == [30, 30, 45, 50, 95, 100, None]
    assert normalise("Riya, Hey, set the Wi-Fi...") == "set the wifi"


# -------------------------------------------------------------- microphone sources


def test_linux_uses_the_sound_servers_recorder_and_other_systems_use_sounddevice():
    assert choose_source("linux", which=lambda n: "/bin/" + n if n in ("parec", "arecord") else None).name == "parec"
    assert isinstance(choose_source("linux", which=lambda n: None), SoundDeviceMic)
    assert isinstance(choose_source("win32"), SoundDeviceMic) and isinstance(choose_source("darwin"), SoundDeviceMic)
    assert choose_source("linux", which=lambda n: "/bin/" + n).name == "pw-record"


def test_process_mic_reads_exact_blocks_and_stops_cleanly():
    import io

    class Proc:
        stdout = io.BytesIO(b"x" * 7000)

        def poll(self):
            return None

        def terminate(self):
            Proc.stopped = True

        def wait(self, timeout=None):
            pass

    started = {}
    mic = ProcessMic("pw-record", lambda cmd, **kw: started.setdefault("cmd", cmd) and Proc())
    mic.open()

    assert mic.read(3200) == b"x" * 3200 and mic.read(3200) == b"x" * 3200 and mic.read(3200) == b""  # a short tail means the stream ended
    assert started["cmd"][:2] == ["pw-record", "--rate"] and "16000" in started["cmd"] and "s16" in started["cmd"]
    mic.close()
    assert Proc.stopped


def test_sounddevice_mic_reopens_on_the_current_default_each_time():
    opened = []

    class Stream:
        def __init__(self, **kw):
            opened.append(kw)

        def start(self):
            pass

        def read(self, n):
            return b"\x01\x00" * n, False

        def stop(self):
            pass

        def close(self):
            pass

    sd = types.SimpleNamespace(RawInputStream=Stream)
    mic = SoundDeviceMic(sd)
    mic.open()

    assert mic.read(3200) == b"\x01\x00" * 1600
    mic.close()
    mic.open()
    assert len(opened) == 2 and opened[0]["samplerate"] == 16000 and opened[0]["channels"] == 1 and "device" not in opened[0]
    assert SoundDeviceMic(types.SimpleNamespace()).read(10) == b""


# ----------------------------------------------------------------- the wake service


class ScriptedMic(MicSource):
    name = "scripted"

    def __init__(self, blocks, log):
        self.blocks, self.log, self.closed = list(blocks), log, False

    def open(self):
        self.log.append("open")

    def read(self, n):
        if self.closed:
            return b""

        if self.blocks:
            time.sleep(0.002)

            return self.blocks.pop(0)

        time.sleep(0.01)

        return b"\x00" * n

    def close(self):
        self.closed = True
        self.log.append("close")


class OneShotDetector:
    def __init__(self, at):
        self.at, self.n, self.floor, self.threshold, self.sensitivity, self.last_hit = at, 0, 100.0, 120.0, 0.5, {}

    def feed(self, b):
        self.n += 1

        return b"UTTERANCE" if self.n == self.at else None


def service(blocks, at=3, **kw):
    log, wakes = [], []
    mics = []

    def factory():
        mic = ScriptedMic(blocks if not mics else [], log)
        mics.append(mic)

        return mic

    svc = WakeService(lambda utt, cap: wakes.append((utt, cap)), factory, lambda: OneShotDetector(at), sleep=lambda s: time.sleep(0.01), **kw)

    return svc, log, wakes, mics


def wait_for(condition, timeout=5.0):
    end = time.time() + timeout

    while time.time() < end:
        if condition():
            return True

        time.sleep(0.01)

    return False


def test_a_wake_word_hands_over_with_recording_already_running():
    svc, log, wakes, _ = service([block(0)] * 5 + [block(3000)] * 10)
    svc.start()

    try:
        assert wait_for(lambda: wakes)
        utterance, capture = wakes[0]

        assert utterance == b"UTTERANCE" and svc.wakes == 1
        # blocks that arrive before the session even starts are already being kept: no gap
        assert wait_for(lambda: len(capture.audio) > len(b"UTTERANCE"))
    finally:
        svc.stop()


def test_pause_closes_the_microphone_and_resume_opens_it_again():
    svc, log, wakes, mics = service([block(0)] * 3, at=99)
    svc.start()

    try:
        assert wait_for(lambda: svc.running)
        svc.pause()
        assert wait_for(lambda: "close" in log and not svc.running) and config.load()["paused"] is True
        opens = log.count("open")
        time.sleep(0.2)
        assert log.count("open") == opens and not svc.status()["listening"]
        svc.resume()
        assert wait_for(lambda: log.count("open") == opens + 1)
    finally:
        svc.stop()


def test_a_stalled_microphone_is_restarted_by_the_watchdog():
    now = [100.0]
    svc, log, wakes, mics = service([block(0)] * 2, at=99, clock=lambda: now[0], stall_seconds=5.0)

    class Frozen(ScriptedMic):
        def read(self, n):
            while not self.closed:
                time.sleep(0.01)

            return b""

    first = []

    def factory():
        mic = Frozen([], log) if not first else ScriptedMic([block(0)] * 3, log)
        first.append(mic)

        return mic

    svc._source_factory = factory
    svc.start()

    try:
        assert wait_for(lambda: svc.running)
        now[0] += 10  # time passes with no audio
        assert wait_for(lambda: len(first) >= 2, timeout=6) and svc.restarts >= 1
    finally:
        svc.stop()


def test_a_failing_microphone_is_retried_with_a_message_not_a_crash():
    attempts = []

    def factory():
        attempts.append(1)

        raise MicError("no microphone found")

    svc = WakeService(lambda *a: None, factory, lambda: OneShotDetector(99), sleep=lambda s: time.sleep(0.01))
    svc.start()

    try:
        assert wait_for(lambda: len(attempts) >= 3) and "no microphone found" in svc.error and svc.status()["error"]
    finally:
        svc.stop()


def test_audio_while_riya_speaks_or_during_a_session_is_ignored():
    svc, log, wakes, _ = service([block(0)] * 40, at=2)
    svc.mute_for(0.3)
    svc.start()

    try:
        time.sleep(0.15)
        assert wakes == []  # muted: the detector sees nothing
        assert wait_for(lambda: wakes, timeout=3)
    finally:
        svc.stop()

    svc2, _, wakes2, _ = service([block(0)] * 40, at=2)
    svc2.busy(True)
    svc2.start()

    try:
        time.sleep(0.3)
        assert wakes2 == []
    finally:
        svc2.stop()


def test_follow_up_capture_records_the_next_command():
    svc, _, _, _ = service([], at=99)
    svc.detector = OneShotDetector(99)
    svc.vad = lambda: (lambda b: __import__("riya.wake.detector", fromlist=["rms"]).rms(b) > 1000)
    results = []
    thread = threading.Thread(target=lambda: results.append(svc.capture(start_timeout=3, silence=0.3, max_seconds=5)))
    thread.start()
    time.sleep(0.05)

    for level in [0, 0, 3000, 3000, 3000, 3000, 3000, 3000, 0, 0, 0, 0]:
        request = svc._capture

        if request:
            request.add(block(level))

    thread.join(5)

    assert results and len(results[0]) >= 6 * BLOCK_BYTES


# ------------------------------------------------------------------ the popup session


class Job:
    def __init__(self, summary="done", events=(), pending=None):
        self.status, self.summary, self._events, self._pending, self.answers = "running", summary, list(events), pending, []

    def to_dict(self, since=0):
        return {"events": self._events[since:], "event_count": len(self._events), "pending": self._pending}

    def answer(self, approve):
        self.answers.append(approve)
        self._pending = None
        self.status = "done"

        return True


class Rig:
    def __init__(self, heard=None, listens=(), fast=None, agent=None, **kw):
        self.heard = list(heard or [])
        self.listens, self.fast_map, self.agent = list(listens), fast or {}, agent
        self.spoken, self.logged, self.views, self.chimes, self.jobs = [], [], [], [], []
        self.session = PopupSession(
            listen=self._listen, transcribe=self._transcribe, submit=self._submit, speak=self.spoken.append,
            chime=lambda: self.chimes.append(1), open_view=self.views.append, fast=self._fast,
            log=lambda **f: self.logged.append(f), follow_up_seconds=kw.pop("follow_up", 0), heard_seconds=kw.pop("heard_seconds", 0), **kw)

    def _listen(self, timeout, cancel=None):
        return self.listens.pop(0) if self.listens else b""

    def _transcribe(self, pcm):
        item = self.heard.pop(0)

        return item if isinstance(item, dict) else {"text": item, "avg_logprob": -0.2, "no_speech_prob": 0.02, "seconds": 2}

    def _submit(self, goal):
        self.jobs.append(goal)
        job = self.agent(goal) if self.agent else Job(f"agent: {goal}")
        job.status = "done" if job.status == "running" and not job._pending else job.status

        return job

    def _fast(self, goal):
        if goal in self.fast_map:
            outcome = self.fast_map[goal]

            return Intent(outcome[0], lambda: outcome[1], outcome[2], goal)

        return None

    def run(self, mode="voice", utterance=b"U", capture=None, timeout=5):
        done = threading.Event()
        original = self.session._run
        self.session._run = lambda *a: (original(*a), done.set())
        (self.session.start_voice(utterance, capture) if mode == "voice" else self.session.start_typed())
        assert done.wait(timeout), self.session.snapshot()

        return self.session.snapshot()


class FakeCapture:
    def __init__(self, audio=b"AUDIO", heard=False, any_speech=0.0, elapsed=2.0):
        self.audio, self.heard, self.any_speech, self.elapsed = bytearray(audio), heard, any_speech, elapsed
        self.start_timeout, self.speech_seconds = 6.0, 1.0

    def wait(self, timeout=None, cancel=None):
        return bytes(self.audio)


def test_a_command_said_in_the_same_breath_as_the_wake_word_is_kept_whole():
    rig = Rig(heard=["Riya set the volume to thirty"], fast={"set the volume to thirty": ("volume", "Volume set to 30 percent.", True)})
    capture = FakeCapture()
    rig.run(capture=capture)

    assert rig.spoken == ["Volume set to 30 percent."]
    assert capture.start_timeout <= capture.elapsed + 1.0  # no long wait for more: it acts after a short pause
    assert rig.logged[-1]["path"] == "fast:volume" and rig.logged[-1]["text"] == "set the volume to thirty"


def test_riya_then_a_pause_then_the_command():
    rig = Rig(heard=[{"text": "Riya", "avg_logprob": -0.4, "no_speech_prob": 0.1}], listens=[], fast={"x": ("x", "ok", False)})
    capture = FakeCapture(heard=True)
    rig.heard.append("Riya what's the weather in Delhi")
    rig.run(capture=capture)

    assert rig.jobs == ["what's the weather in Delhi"]  # a pause after the wake word does not lose the command, or its capital letters


def test_wake_word_alone_then_listens_for_the_command():
    rig = Rig(heard=["Maria.", "what time is it"], listens=[b"CMD"], fast={"what time is it": ("time", "It is noon.", False)})
    rig.run(capture=FakeCapture())

    assert rig.spoken == ["It is noon."] and rig.logged[0]["event"] == "wake-only" or rig.logged[0]["event"] == "rejected"


def test_a_fragment_is_never_acted_on_and_the_user_is_asked_again():
    rig = Rig(heard=["video", "open youtube"], listens=[b"AGAIN"], fast={"open youtube": ("open", "Opening youtube.", False)})
    rig.run(capture=FakeCapture())

    assert rig.spoken[0] == AGAIN and rig.spoken[-1] == "Opening youtube."
    assert rig.jobs == [] and any(entry["event"] == "rejected" and entry["reason"] == "fragment" for entry in rig.logged)


def test_a_low_confidence_guess_is_not_acted_on():
    shaky = {"text": "lock the screen please", "avg_logprob": -1.6, "no_speech_prob": 0.1}
    noisy = {"text": "set the volume to ten", "avg_logprob": -0.3, "no_speech_prob": 0.9}
    rig = Rig(heard=[shaky, noisy, "lock the screen"], listens=[b"1", b"2"], fast={"lock the screen": ("lock", "Locked.", True)})
    rig.run(capture=FakeCapture())

    assert [e["reason"] for e in rig.logged if e["event"] == "rejected"] == ["low confidence", "probably not speech"]
    assert rig.spoken.count(AGAIN) == 2 and rig.spoken[-1] == "Locked."


def test_three_failed_attempts_give_up():
    rig = Rig(heard=["a", "b", "c"], listens=[b"1", b"2"])
    snap = rig.run(capture=FakeCapture())

    assert rig.jobs == [] and snap["closed"]


def test_one_word_commands_that_make_sense_are_allowed():
    rig = Rig(heard=["mute"], fast={"mute": ("mute", "Muted.", True)})
    rig.run(capture=FakeCapture())

    assert rig.spoken == ["Muted."]


def test_changes_are_shown_as_i_heard_before_they_run_and_a_typed_correction_wins():
    rig = Rig(heard=["set the volume to ninety"], heard_seconds=1.0, fast={"set the volume to ninety": ("volume", "Volume set to 90 percent.", True),
                                                                          "set the volume to nineteen": ("volume", "Volume set to 19 percent.", True)})
    seen = []
    original = rig.session._set

    def watch(**c):
        seen.append(c.get("hint"))
        result = original(**c)
        if c.get("hint") == "I heard: set the volume to ninety":  # correct it while it is shown, not on a timer that slow CI can beat
            rig.session.act("submit", "set the volume to nineteen")

        return result

    rig.session._set = watch
    rig.run(capture=FakeCapture())

    assert "I heard: set the volume to ninety" in seen and rig.spoken == ["Volume set to 19 percent."]


def test_reads_do_not_wait_but_unknown_requests_go_to_the_agent_with_steps_shown():
    events = [{"kind": "call", "tool": "os.battery"}]
    rig = Rig(heard=["tell me something interesting about cats"], agent=lambda goal: Job("Cats purr.", events))
    snap = rig.run(capture=FakeCapture())

    assert rig.jobs == ["tell me something interesting about cats"] and rig.spoken == ["Cats purr."]
    assert rig.logged[-1]["path"] == "agent" and snap["closed"]


def test_follow_up_turns_need_no_wake_word_and_a_closer_ends_the_session():
    rig = Rig(heard=["what time is it", "what's my battery level", "thanks"], listens=[b"2", b"3"], follow_up=8,
              fast={"what time is it": ("time", "Noon.", False), "what's my battery level": ("battery", "80 percent.", False)})
    rig.run(capture=FakeCapture())

    assert rig.spoken == ["Noon.", "80 percent.", "Bye!"] and rig.session.snapshot()["closed"]  # 1.4.3: a goodbye is answered


def test_silence_after_wake_closes_politely():
    rig = Rig(heard=["Riya"], listens=[b""])
    snap = rig.run(capture=FakeCapture())

    assert "I did not hear anything." in rig.spoken and snap["closed"]


class Waiting(Rig):
    """A rig whose listening blocks briefly (like the real microphone) and whose agent job asks for approval."""

    def __init__(self, **kw):
        self.said_yes = threading.Event()
        super().__init__(heard=["restart the computer now", "yes"], **kw)
        self.job = Job("Restarted.", pending={"prompt": "Allow os.power(action='restart')?"})
        self.job.status = "running"
        self.session.submit = lambda goal: self.job

    def _listen(self, timeout, cancel=None):
        time.sleep(0.05)

        return b"YES" if self.said_yes.is_set() else b""


def start(rig):
    done = threading.Event()
    original = rig.session._run
    rig.session._run = lambda *a: (original(*a), done.set())
    rig.session.start_voice(b"U", FakeCapture())

    return done


def test_a_hold_inside_the_popup_can_be_approved_by_saying_yes():
    rig = Waiting()
    done = start(rig)

    assert wait_for(lambda: rig.session.snapshot()["pending"])
    assert "os.power" in rig.session.snapshot()["pending"] and "approve or deny" in rig.session.snapshot()["hint"]
    rig.said_yes.set()

    assert done.wait(5) and rig.job.answers == [True]


def test_a_hold_can_be_approved_or_rejected_with_the_buttons():
    rig = Waiting()
    done = start(rig)

    assert wait_for(lambda: rig.session.snapshot()["pending"])
    assert rig.session.act("reject") and rig.job.answers == [False] and done.wait(5)
    assert not rig.session.act("approve") and not rig.session.act("nonsense")
    rig2 = Waiting()
    done2 = start(rig2)
    assert wait_for(lambda: rig2.session.snapshot()["pending"]) and rig2.session.act("approve") and rig2.job.answers == [True] and done2.wait(5)


def test_escape_closes_the_popup_even_in_the_middle_of_a_hold():
    rig = Waiting()
    done = start(rig)

    assert wait_for(lambda: rig.session.snapshot()["pending"])
    rig.session.act("close")

    assert done.wait(5) and rig.session.snapshot()["closed"]


def test_hotkey_opens_a_typed_session_and_reopening_does_not_start_a_second():
    rig = Rig(fast={"what time is it": ("time", "Noon.", False)})
    threading.Timer(0.2, lambda: rig.session.act("submit", "what time is it")).start()
    snap = rig.run(mode="type")

    assert rig.spoken == ["Noon."] and rig.views == ["type"] and snap["closed"] and rig.chimes == []
    rig2 = Rig()
    assert rig2.session.start_typed() and not rig2.session.start_typed()
    rig2.session.close()


def test_voice_sessions_play_the_chime_and_open_the_window_and_release_the_microphone():
    released = []
    rig = Rig(heard=["Riya", "stop"], listens=[b"X"], release=lambda cap=None: released.append(cap))
    capture = FakeCapture()
    rig.run(capture=capture)

    assert rig.views == ["voice"] and wait_for(lambda: rig.chimes == [1]) and released == [capture]


def test_busy_flag_is_raised_for_the_length_of_the_session():
    flags = []
    rig = Rig(heard=["Riya"], listens=[b""], busy=flags.append)
    rig.run(capture=FakeCapture())

    assert flags == [True, False]


def test_a_crash_is_logged_and_shown_not_raised():
    rig = Rig(heard=[], listens=[])
    rig.session.transcribe = lambda pcm: (_ for _ in ()).throw(RuntimeError("model missing"))
    snap = rig.run(capture=FakeCapture())

    assert snap["closed"] and any(e["event"] == "error" for e in rig.logged)


def test_second_wake_while_a_session_runs_is_ignored_but_releases_its_capture():
    released = []
    rig = Rig(release=lambda cap=None: released.append(cap))
    rig.session.active = True

    assert rig.session.start_voice(b"U", "CAP") is False and released == ["CAP"]


# ------------------------------------------------------------ log, config, hotkey, windows


def test_voice_log_has_one_line_per_turn_no_audio_and_no_secrets():
    from riya.connect import secrets
    from riya.paths import riya_home

    secrets.set_secret("k", "TOPSECRET-VALUE-99")
    log_turn(event="turn", text="say TOPSECRET-VALUE-99", path="agent", avg_logprob=-0.2)
    line = json.loads((riya_home() / "voice.log").read_text().splitlines()[0])

    assert line["event"] == "turn" and "TOPSECRET" not in json.dumps(line) and set(line) >= {"time", "text", "path"}
    assert not list(riya_home().glob("*.wav")) and not list(riya_home().glob("*.pcm"))


def test_config_defaults_validation_and_unknown_keys():
    assert config.load()["sensitivity"] == 0.5 and config.load()["stt_model"] == "auto" and config.load()["follow_up_seconds"] == 8
    assert config.save(paused=True, bogus=1)["paused"] is True and "bogus" not in config.load()
    with pytest.raises(ValueError):
        config.save(sensitivity=3)


def test_gnome_hotkey_registration_runs_the_right_gsettings_commands():
    calls = []

    def runner(cmd, **kw):
        calls.append(cmd)

        if cmd[1] == "get":
            return types.SimpleNamespace(returncode=0, stdout="['/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/custom0/']\n", stderr="")

        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    message = hotkey.install_gnome("<Super>r", "/home/x/.local/bin/riya popup", runner)
    sets = [c for c in calls if c[1] == "set"]

    assert "Super" in message and any("custom0" in c[4] and "riya-popup" in c[4] for c in sets if c[3] == "custom-keybindings")
    target = f"{hotkey.BINDING_SCHEMA}:{hotkey.PATH}"
    assert ["gsettings", "set", target, "binding", "<Super>r"] in calls and ["gsettings", "set", target, "command", "/home/x/.local/bin/riya popup"] in calls
    with pytest.raises(hotkey.HotkeyError):
        hotkey.install_gnome("not a key!", "x", runner)


def test_hotkey_status_and_remove():
    state = {"list": f"['{hotkey.PATH}']"}

    def runner(cmd, **kw):
        if cmd[1] == "get" and cmd[3] == "custom-keybindings":
            return types.SimpleNamespace(returncode=0, stdout=state["list"], stderr="")

        if cmd[1] == "get":
            return types.SimpleNamespace(returncode=0, stdout="'<Super>r'" if cmd[3] == "binding" else "'riya popup'", stderr="")

        state["list"] = cmd[4]

        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    assert hotkey.gnome_status(runner) == {"installed": True, "binding": "<Super>r", "command": "riya popup"}
    assert hotkey.remove_gnome(runner) is True and hotkey.PATH not in state["list"] and hotkey.remove_gnome(runner) is False

    def failing(cmd, **kw):
        return types.SimpleNamespace(returncode=1, stdout="", stderr="no schema")

    assert hotkey.gnome_status(failing)["installed"] is False


def test_pynput_translation_and_global_registration():
    assert hotkey.to_pynput("<Super>r") == "<cmd>+r" and hotkey.to_pynput("<Control><Alt>space") == "<ctrl>+<alt>+<space>"
    registered = {}

    class Listener:
        def __init__(self, mapping):
            registered.update(mapping)

        def start(self):
            registered["started"] = True

    called = []
    hotkey.register_global("<Super>r", lambda: called.append(1), Listener)
    registered["<cmd>+r"]()

    assert registered["started"] and called == [1]


def test_popup_window_helpers():
    assert bottom_centre(0, 0, 1920, 1080, 560, 200, 72) == (680, 808)
    assert describe({"state": "listening", "hint": "", "mode": "voice"})["status"] == "Listening..."
    view = describe({"state": "working", "steps": ["a", "b", "c", "d", "e"], "pending": "Allow it?", "transcript": "hi", "answer": "ok", "closed": False})
    assert view["steps"].splitlines() == ["- b", "- c", "- d", "- e"] and view["pending"] == "Allow it?" and view["entry"] is True
    assert describe({"state": "closed", "closed": True})["entry"] is False

    def run(cmd, **kw):
        return types.SimpleNamespace(stdout="'prefer-dark'\n")

    assert system_is_dark("linux", run) is True and system_is_dark("darwin", lambda *a, **k: types.SimpleNamespace(stdout="Dark")) is True
    assert system_is_dark("linux", lambda *a, **k: types.SimpleNamespace(stdout="'default'")) is False
    assert system_is_dark("linux", lambda *a, **k: (_ for _ in ()).throw(OSError())) is False


def test_popup_api_client_talks_only_to_the_local_daemon(tmp_path):
    info = tmp_path / "d.json"
    info.write_text(json.dumps({"port": 4321, "token": "tok"}))
    seen = []

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"closed": false, "seq": 1}'

    def opener(request, timeout):
        seen.append((request.full_url, request.get_method(), request.headers["Authorization"], request.data))

        return Reply()

    api = Api(str(info), opener)
    api.state()
    api.act("submit", "hello")

    assert seen[0][:3] == ("http://127.0.0.1:4321/api/popup/state", "GET", "Bearer tok")
    assert seen[1][1] == "POST" and json.loads(seen[1][3]) == {"action": "submit", "text": "hello"}


def test_the_window_scripts_compile_and_the_right_one_is_chosen():
    import py_compile
    from riya.wake.views import __path__ as views

    for name in ("common.py", "gtk_view.py", "tk_view.py"):
        py_compile.compile(f"{views[0]}/{name}", doraise=True)

    ok = lambda cmd, **kw: types.SimpleNamespace(returncode=0)
    bad = lambda cmd, **kw: types.SimpleNamespace(returncode=1)

    assert view_command("linux", ok, lambda p: True)[1].endswith("gtk_view.py")
    assert view_command("linux", lambda cmd, **kw: types.SimpleNamespace(returncode=1 if "gi" in cmd[2] else 0), lambda p: True)[1].endswith("tk_view.py")
    assert view_command("win32", ok)[1].endswith("tk_view.py") and view_command("darwin", bad) is None


def test_view_host_opens_one_window_with_x11_forced_on_wayland(monkeypatch):
    launched = []

    class Proc:
        def poll(self):
            return None

        def terminate(self):
            launched.append("terminated")

    host = ViewHost(command=["/usr/bin/python3", "view.py"], popen=lambda cmd, **kw: launched.append((cmd, kw["env"])) or Proc(),
                    env={"DISPLAY": ":1", "WAYLAND_DISPLAY": "wayland-0"})

    assert host.open("voice") and host.open("voice")
    assert len([x for x in launched if isinstance(x, tuple)]) == 1  # a second wake does not open a second window
    cmd, env = launched[0]
    assert cmd[:2] == ["/usr/bin/python3", "view.py"] and "--info" in cmd and env["RIYA_HOME"]
    if __import__("sys").platform.startswith("linux"):
        assert env["GDK_BACKEND"] == "x11"

    host.close()
    assert "terminated" in launched
    nowhere = ViewHost(probe=lambda: None)

    assert nowhere.open() is False and "toolkit" in nowhere.error


# ------------------------------------------------------------------ barge-in voice control (1.13)


class CancellableJob(Job):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.cancelled = False

    def cancel(self):
        self.cancelled, self.status, self.summary = True, "cancelled", "Stopped."

        return True


class Barge(Rig):
    """A task that keeps running until the owner speaks; every spoken clip is fed through a queue."""

    def __init__(self, said=(), pending=None):
        self.clips = list(said)
        super().__init__(heard=list(said))
        self.job = CancellableJob(pending=pending)
        self.session.submit = lambda goal: self.job
        self.session.listen_short = self._clip

    def _clip(self, timeout, cancel=None):
        time.sleep(0.05)

        return b"CLIP" if self.clips and self.go.is_set() else b""

    go = threading.Event()

    def _transcribe(self, pcm):
        if pcm != b"CLIP":
            return {"text": "do the long task", "avg_logprob": -0.2, "no_speech_prob": 0.02, "seconds": 2}

        return {"text": self.clips.pop(0)}


def run_barge(rig, wait=lambda: True):
    rig.go = threading.Event()
    done = start(rig)
    rig.go.set()

    return done


def test_saying_stop_while_a_task_runs_cancels_it():
    rig = Barge(said=["Riya stop"])
    done = run_barge(rig)

    assert done.wait(5) and rig.job.cancelled and rig.session.snapshot()["answer"] == "Stopped."
    assert any(f.get("event") == "barge" and f.get("command") == "stop" for f in rig.logged)


def test_saying_approve_or_deny_answers_the_hold_and_yes_alone_does_nothing_without_one():
    rig = Barge(said=["approve"], pending={"prompt": "Allow x?"})
    done = run_barge(rig)
    assert done.wait(5) and rig.job.answers == [True]

    rig = Barge(said=["deny"], pending={"prompt": "Allow x?"})
    done = run_barge(rig)
    assert done.wait(5) and rig.job.answers == [False]

    from riya.wake.barge import parse_barge

    assert parse_barge("yes", pending=False) == ("", "") and parse_barge("no", pending=False) == ("", "")


def test_also_adds_a_note_and_chatter_is_ignored():
    from riya.wake.barge import parse_barge

    assert parse_barge("and also turn the volume down") == ("note", "turn the volume down")
    assert parse_barge("add a reminder to call mum") == ("note", "a reminder to call mum")
    assert parse_barge("Riya stop it") == ("stop", "") and parse_barge("that's enough") == ("stop", "")
    assert parse_barge("please don't stop the music from playing at home") == ("", "")
    assert parse_barge("what is the weather today") == ("", "")
    assert parse_barge("go ahead", pending=True) == ("approve", "")


def test_a_note_is_kept_while_the_task_keeps_running_then_stop_ends_it():
    rig = Barge(said=["also check the weather", "stop"])
    done = run_barge(rig)

    assert done.wait(5) and rig.job.cancelled
    assert rig.session.snapshot()["notes"] == ["check the weather"]


def test_job_cancel_stops_the_worker_and_declines_a_waiting_question():
    from riya.daemon.server import DaemonState

    release = threading.Event()
    steps = []

    def runner(goal, confirm, autonomous, on_event):
        on_event("call", tool="a")
        release.wait(5)
        steps.append(confirm(type("T", (), {"name": "t"})(), {}))
        on_event("call", tool="b")  # must raise once stopped
        steps.append("reached")

        return type("R", (), {"summary": "done", "success": True})()

    state = DaemonState(runner, confirm_timeout=5)
    job = state.submit("x")
    assert job.cancel() and job.status == "cancelled" and job.summary == "Stopped."
    release.set()
    time.sleep(0.3)

    assert steps == [False] and job.status == "cancelled" and not job.cancel()


def test_ask_voice_returns_the_spoken_answer_and_no_answer_means_no():
    rig = Barge(said=["approve"])
    rig.go = threading.Event()
    rig.go.set()
    assert rig.session.ask_voice("About to restart the computer. Say approve to go ahead.", timeout=5) is True
    assert rig.spoken and rig.spoken[0].startswith("About to restart")

    quiet = Barge(said=[])
    quiet.go = threading.Event()
    quiet.go.set()
    assert quiet.session.ask_voice("About to restart.", timeout=0.5) is False

    denied = Barge(said=["deny"])
    denied.go = threading.Event()
    denied.go.set()
    assert denied.session.ask_voice("About to restart.", timeout=5) is False


# ------------------------------------------------------------------ the combiner (1.16)


class NoteJob(CancellableJob):
    """A task that takes notes and ends once told to."""

    def __init__(self):
        super().__init__()
        self.notes = []
        self.finish = threading.Event()

    def add_note(self, text):
        self.notes.append(text)

    def take_notes(self):
        notes, self.notes = self.notes, []

        return notes

    def to_dict(self, since=0):
        if self.finish.is_set() and self.status == "running":
            self.status = "done"

        return super().to_dict(since)


def test_a_spoken_note_is_combined_with_the_goal_and_progress_and_handed_to_the_task():
    rig = Barge(said=["also check the weather"])
    rig.job = job = NoteJob()
    rig.session.submit = lambda goal: job
    calls = []
    rig.session.combine = lambda goal, summary, note: calls.append((goal, summary, note)) or f"{goal}; plus {note}"
    rig.go = threading.Event()
    done = start(rig)
    rig.go.set()

    assert wait_for(lambda: job.notes)
    job.finish.set()
    assert done.wait(5)
    assert calls and calls[0][0] == "do the long task" and calls[0][2] == "check the weather"
    assert any(f.get("event") == "combine" and "plus check the weather" in f.get("instruction", "") for f in rig.logged)
    assert any(f.get("event") == "summary" for f in rig.logged)


def test_a_note_that_arrives_after_the_task_finished_restarts_it_cleanly():
    rig = Barge(said=["also check the weather"])
    first, second = NoteJob(), NoteJob()
    second.finish.set()
    goals = []
    jobs = [first, second]
    rig.session.submit = lambda goal: goals.append(goal) or jobs.pop(0)
    rig.session.combine = lambda goal, summary, note: f"RESTART {goal} + {note}"
    first.take_notes = lambda: first.__class__.take_notes(first)
    rig.go = threading.Event()
    original = first.add_note
    first.add_note = lambda text: (original(text), first.finish.set())  # the task ends just as the note arrives
    done = start(rig)
    rig.go.set()

    assert done.wait(8)
    assert len(goals) == 2 and goals[1].startswith("RESTART do the long task + check the weather")

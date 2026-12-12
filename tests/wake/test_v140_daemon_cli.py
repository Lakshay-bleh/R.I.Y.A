import json
import threading
import types

import pytest
import requests

from riya import cli_ext
from riya.connect.manager import ConnectionManager
from riya.daemon.scheduler import Scheduler
from riya.daemon.server import DaemonServer, DaemonState
from riya.phone import app
from riya.wake import config
from riya.wake.assistant import Assistant
from riya.wake.launcher import ViewHost


class FakeWake:
    def __init__(self):
        self.on_wake = None
        self.calls = []
        self.detector = types.SimpleNamespace(sensitivity=0.5)

    def start(self):
        self.calls.append("start")

    def stop(self):
        self.calls.append("stop")

    def status(self):
        return {"running": True, "paused": config.load()["paused"], "enabled": True, "sensitivity": config.load()["sensitivity"],
                "microphone": "fake", "wakes": 2, "restarts": 0, "error": "", "last_hit": {"words": [["ria", 0.5]]}, "listening": True}

    def pause(self):
        config.save(paused=True)

    def resume(self):
        config.save(paused=False)

    def set_sensitivity(self, value):
        config.save(sensitivity=value)

    def busy(self, flag):
        self.calls.append(("busy", flag))

    def release(self, capture=None):
        pass

    def mute_for(self, seconds):
        self.calls.append(("mute", seconds))

    def capture(self, **kw):
        return b""


class FakeStt:
    def transcribe_detailed(self, pcm):
        return {"text": "hello", "avg_logprob": -0.1, "no_speech_prob": 0.0, "seconds": 1}


@pytest.fixture
def api(tmp_path):
    state = DaemonState(lambda *a, **k: types.SimpleNamespace(summary="ok", success=True), Scheduler(lambda *a: None, path=tmp_path / "s.json"),
                        manager=ConnectionManager(), notify=lambda *a: None)
    spoken = []
    state.assistant = Assistant(state, wake=FakeWake(), views=types.SimpleNamespace(open=lambda mode: True, close=lambda: None, error=""),
                                stt=FakeStt(), speaker=types.SimpleNamespace(speak=spoken.append), chime=lambda: None, logger=lambda **f: None)
    server = DaemonServer(state, token="tok")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield types.SimpleNamespace(state=state, base=f"http://127.0.0.1:{server.port}", auth={"Authorization": "Bearer tok"}, spoken=spoken)
    server.shutdown()
    server.server_close()


def test_wake_status_pause_resume_and_sensitivity_over_the_api(api):
    get = lambda path: requests.get(api.base + path, headers=api.auth, timeout=5).json()
    post = lambda path, body=None: requests.post(api.base + path, headers=api.auth, json=body or {}, timeout=5).json()

    assert get("/api/wake")["listening"] is True and get("/api/wake")["last_hit"]["words"][0][0] == "ria"
    assert post("/api/wake/pause")["paused"] is True and config.load()["paused"] is True
    assert post("/api/wake/resume")["paused"] is False
    assert post("/api/wake/sensitivity", {"value": 0.8})["sensitivity"] == 0.8


def test_popup_state_action_and_open_routes(api):
    state = requests.get(api.base + "/api/popup/state", headers=api.auth, timeout=5).json()

    assert state["closed"] is True and state["state"] == "idle"
    assert requests.post(api.base + "/api/popup/open", headers=api.auth, json={"mode": "type"}, timeout=5).json() == {"opened": True}
    assert requests.get(api.base + "/api/popup/state", headers=api.auth, timeout=5).json()["mode"] == "type"
    assert requests.post(api.base + "/api/popup/action", headers=api.auth, json={"action": "close"}, timeout=5).json() == {"ok": True}
    assert requests.get(api.base + "/api/popup/state", headers=api.auth, timeout=5).json()["closed"] is True


def test_the_popup_routes_need_the_token_and_exist_only_when_the_assistant_runs(api, tmp_path):
    assert requests.get(api.base + "/api/popup/state", timeout=5).status_code == 401
    api.state.assistant = None

    assert requests.get(api.base + "/api/wake", headers=api.auth, timeout=5).status_code == 503


def test_a_wake_event_reaches_the_session_with_its_recording_and_transcription_reports_confidence(api):
    assistant = api.state.assistant
    started = []
    assistant.session.start_voice = lambda utterance=None, capture=None: started.append((utterance, capture)) or True
    assistant.on_wake(b"UTT", "CAPTURE")

    assert started == [(b"UTT", "CAPTURE")] and assistant.wake.on_wake == assistant.on_wake
    assert assistant.transcribe(b"x")["text"] == "hello"
    assistant.say("hello there")
    assert api.spoken == ["hello there"] and any(c[0] == "mute" for c in assistant.wake.calls if isinstance(c, tuple))


def test_the_fast_path_runs_tools_through_the_daemon_not_a_model(api):
    ran = []
    api.state.run_tool = lambda tool, args, source, autonomous=False: ran.append((tool, args, source)) or {"volume": 30}
    intent = api.state.assistant.match_fast("set the volume to thirty")

    assert intent.run() == "Volume set to 30 percent." and ran == [("os.volume_set", {"level": 30}, "popup")]
    # 1.4.1: a plain question gets a quick spoken answer; real tasks still go to the agent
    assert api.state.assistant.match_fast("explain quantum computing simply").name == "answer"
    # the popup runs every fast intent with no arguments (1.4.1 crashed here on "how are you")
    assert api.state.assistant.match_fast("how are you").run().startswith(("I'm doing great", "All good"))
    api.state.assistant.quick_chat.stream = lambda messages, **kw: iter(["Quantum computers ", "use qubits."])  # 1.5: answers stream
    assert api.state.assistant.match_fast("explain quantum computing simply").run() == "Quantum computers use qubits."
    assert api.state.assistant.match_fast("organise my downloads folder by file type") is None


def test_voice_requests_for_the_agent_use_the_small_model_flag(tmp_path):
    seen = {}

    def runner(goal, confirm, autonomous, on_event, fast=False):
        seen["fast"] = fast

        return types.SimpleNamespace(summary="ok", success=True)

    state = DaemonState(runner, Scheduler(lambda *a: None, path=tmp_path / "s.json"), manager=ConnectionManager())
    job = state.submit("hello there friend", False, True, source="popup", fast=True)

    import time

    for _ in range(100):
        if job.status != "running":
            break

        time.sleep(0.02)

    assert seen["fast"] is True and job.summary == "ok"


def test_the_small_model_is_preferred_for_voice_and_never_an_unknown_tag_over_a_known_one():
    from riya.ai.providers import pick_local_models

    names = ["qwen3.5:4b-q4_K_M", "qwen3.5:2b-q4_K_M", "custom:1b", "nomic-embed-text:latest"]

    assert pick_local_models(names, small=True)[0] == "qwen3.5:2b-q4_K_M"
    assert pick_local_models(["llama3.1:8b"], small=True)[0] != "x"


def test_wake_commands(api, monkeypatch, capsys):
    from riya.daemon import client as client_module

    class Fake:
        info = {"port": 1, "token": "t"}

        def is_running(self):
            return True

        def request(self, method, path, body=None, timeout=10):
            return api.state.assistant.status() | {"sensitivity": config.load()["sensitivity"], "paused": config.load()["paused"]}

    monkeypatch.setattr(client_module, "DaemonClient", Fake)

    assert cli_ext.dispatch(["riya", "wake", "status"]) == 0
    assert "listening" in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "wake", "pause"]) == 0 and config.load()["paused"] is True
    assert "paused (microphone closed)" in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "wake", "resume"]) == 0 and config.load()["paused"] is False
    assert cli_ext.dispatch(["riya", "wake", "sensitivity", "0.7"]) == 0 and config.load()["sensitivity"] == 0.7
    assert cli_ext.dispatch(["riya", "wake", "sensitivity", "2"]) == 2 and cli_ext.dispatch(["riya", "wake", "sensitivity", "x"]) == 2
    assert cli_ext.dispatch(["riya", "wake", "bogus"]) == 2


def test_wake_works_without_the_daemon_for_settings(capsys):
    assert cli_ext.dispatch(["riya", "wake", "pause"]) == 0 and config.load()["paused"] is True
    assert "daemon is not running" in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "wake", "status"]) == 1


def test_wake_test_command_on_a_recording(capsys, monkeypatch):
    from pathlib import Path

    from tests.wake.test_v140_detector_capture import vosk_model

    model = vosk_model()

    if model is None:
        pytest.skip("Vosk model not installed")

    monkeypatch.setenv("RIYA_VOSK_MODEL", model)
    audio = Path(__file__).resolve().parents[1] / "fixtures" / "audio"

    assert cli_ext.dispatch(["riya", "wake", "test", str(audio / "riya_battery.wav")]) == 0
    assert "WAKE WORD HEARD" in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "wake", "test", str(audio / "korea.wav")]) == 1
    assert cli_ext.dispatch(["riya", "wake", "test"]) == 2


def test_popup_command_opens_the_popup_or_manages_the_hotkey(monkeypatch, capsys):
    from riya.daemon import client as client_module
    from riya.wake import hotkey

    sent = []

    class Fake:
        info = {"port": 1, "token": "t"}

        def is_running(self):
            return True

        def request(self, method, path, body=None, timeout=10):
            sent.append((path, body))

            return {}

    monkeypatch.setattr(client_module, "DaemonClient", Fake)
    assert cli_ext.dispatch(["riya", "popup"]) == 0 and sent[-1] == ("/api/popup/open", {"mode": "type"})
    assert cli_ext.dispatch(["riya", "popup", "--voice"]) == 0 and sent[-1][1] == {"mode": "voice"}

    calls = []
    monkeypatch.setattr(hotkey, "install_gnome", lambda binding, command, runner=None: calls.append((binding, command)) or f"Press {binding}")
    monkeypatch.setattr(hotkey, "remove_gnome", lambda runner=None: True)
    monkeypatch.setattr(hotkey, "gnome_status", lambda runner=None: {"installed": True})

    assert cli_ext.dispatch(["riya", "popup", "--install-hotkey", "--hotkey", "<Control><Alt>r"]) == 0
    assert calls[0][0] == "<Control><Alt>r" and calls[0][1].endswith("popup") and config.load()["popup_hotkey"] == "<Control><Alt>r"
    assert cli_ext.dispatch(["riya", "popup", "--remove-hotkey"]) == 0 and cli_ext.dispatch(["riya", "popup", "--hotkey-status"]) == 0
    assert "installed" in capsys.readouterr().out

    def broken(*a, **k):
        raise hotkey.HotkeyError("no gsettings")

    monkeypatch.setattr(hotkey, "install_gnome", broken)
    assert cli_ext.dispatch(["riya", "popup", "--install-hotkey"]) == 1


def test_popup_without_the_daemon_says_so(capsys):
    assert cli_ext.dispatch(["riya", "popup"]) == 1 and "daemon" in capsys.readouterr().out


def test_both_new_commands_are_registered_with_help():
    from riya.core.help_data import help_data
    from riya.core.registry import commands

    for name in ("wake", "popup"):
        assert name in cli_ext.SUBCOMMANDS and name in commands and name in help_data


def test_the_phone_app_starts_listening_when_opened_and_explains_the_first_time():
    for needle in ("autoListen", "visibilitychange", "permissions.query", "just speak", "Tap and hold the button once to allow the microphone"):
        assert needle in app.PAGE, needle

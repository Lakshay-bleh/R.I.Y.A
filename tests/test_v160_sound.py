"""1.6 SOUND: choose outputs and inputs, per-app volume, mute the mic, record, play, speak to a file."""

import json
import os
import wave

import pytest

from riya.sound import MacSound, PulseSound, Sound, SoundError, WindowsSound, make_backend, pick, wav_seconds
from riya.tools.builtin.hardware import create_sound_tools

SINKS = [
    {"index": 1, "name": "alsa_output.speakers", "description": "Built-in Speakers", "mute": False, "volume": {"front-left": {"value_percent": "70%"}}},
    {"index": 2, "name": "bluez_output.AA_BB.1", "description": "OnePlus Nord Buds 3 Pro", "mute": False, "volume": {"front-left": {"value_percent": "40%"}}},
]
SOURCES = [
    {"index": 5, "name": "alsa_input.mic", "description": "Digital Microphone", "mute": False, "volume": {"front-left": {"value_percent": "90%"}}},
    {"index": 6, "name": "alsa_output.speakers.monitor", "description": "Monitor of Built-in Speakers", "mute": False, "volume": {}},
    {"index": 7, "name": "bluez_input.AA_BB.0", "description": "Buds Microphone", "mute": False, "volume": {"front-left": {"value_percent": "50%"}}},
]
STREAMS = [{"index": 30, "properties": {"application.name": "Google Chrome"}, "volume": {"front-left": {"value_percent": "100%"}}, "mute": False}]


class FakePactl:
    def __init__(self):
        self.default_sink, self.default_source, self.stream_volume, self.mic_mute = "alsa_output.speakers", "alsa_input.mic", 100, False
        self.calls = []

    def __call__(self, cmd, timeout=20):
        self.calls.append(cmd)
        args = cmd[1:]

        if args[:3] == ["-f", "json", "list"]:
            kind = args[3]

            if kind == "sinks":
                return json.dumps(SINKS)

            if kind == "sources":
                return json.dumps([dict(s, mute=self.mic_mute) if s["name"] == self.default_source else s for s in SOURCES])

            return json.dumps([dict(STREAMS[0], volume={"front-left": {"value_percent": f"{self.stream_volume}%"}})])

        if args[0] == "info":
            return f"Default Sink: {self.default_sink}\nDefault Source: {self.default_source}\n"

        if args[0] == "set-default-sink":
            self.default_sink = args[1]

        elif args[0] == "set-default-source":
            self.default_source = args[1]

        elif args[0] == "set-sink-input-volume":
            self.stream_volume = int(args[2].rstrip("%"))

        elif args[0] == "set-source-mute":
            self.mic_mute = args[2] == "1"

        return ""


def test_lists_outputs_and_inputs_without_monitors():
    sound = Sound(PulseSound(FakePactl()))
    devices = sound.devices()
    assert [d["name"] for d in devices["outputs"]] == ["Built-in Speakers", "OnePlus Nord Buds 3 Pro"]
    assert [d["name"] for d in devices["inputs"]] == ["Digital Microphone", "Buds Microphone"]
    assert devices["outputs"][0]["default"] and devices["outputs"][1]["bluetooth"]
    assert "Speakers: Built-in Speakers (current), OnePlus Nord Buds 3 Pro" in devices["summary"]
    assert devices["apps"] == [{"index": 30, "app": "Google Chrome", "volume": 100, "muted": False}]


def test_device_names_are_matched_loosely():
    outputs = PulseSound(FakePactl()).outputs()
    assert pick(outputs, "bluetooth")["name"].startswith("OnePlus")
    assert pick(outputs, "the buds")["name"].startswith("OnePlus")
    assert pick(outputs, "my speakers")["name"] == "Built-in Speakers"
    assert pick(outputs, "toaster") is None


def test_switch_output_moves_streams_and_is_verified():
    pactl = FakePactl()
    result = Sound(PulseSound(pactl)).switch("output", "headphones buds")
    assert result == {"now": "OnePlus Nord Buds 3 Pro", "verified": True}
    assert ["pactl", "move-sink-input", "30", "bluez_output.AA_BB.1"] in pactl.calls

    with pytest.raises(SoundError, match="No speaker matches 'toaster'. I can see: Built-in Speakers"):
        Sound(PulseSound(pactl)).switch("output", "toaster")

    assert Sound(PulseSound(pactl)).switch("input", "buds microphone")["now"] == "Buds Microphone"


def test_per_app_volume_and_mic_mute_are_checked():
    pactl = FakePactl()
    sound = Sound(PulseSound(pactl))
    assert sound.app_volume("chrome", 30) == {"apps": ["Google Chrome"], "volume": 30, "verified": True}

    with pytest.raises(SoundError, match="Nothing called 'spotify' is playing sound. Playing now: Google Chrome"):
        sound.app_volume("spotify", 50)

    assert sound.mic(True) == {"muted": True, "verified": True}
    assert sound.mic(False) == {"muted": False, "verified": True}


def test_record_play_and_speak(tmp_path, monkeypatch):
    class Backend:
        def record(self, seconds, path):
            with wave.open(path, "wb") as f:
                f.setnchannels(1), f.setsampwidth(2), f.setframerate(16000)
                f.writeframes(b"\0\0" * int(16000 * seconds))

    played = []

    class Speaker:
        def synthesize_to_file(self, text, path, language=None):
            Backend().record(1, path)

            return True

    sound = Sound(Backend(), speaker=Speaker(), player=lambda p: played.append(p) or True)
    out = sound.record(2, str(tmp_path / "a.wav"))
    assert out["seconds"] == 2.0 and os.path.getsize(out["path"]) > 60000
    assert sound.play(out["path"])["played"] == out["path"] and played == [out["path"]]
    assert wav_seconds(sound.speak_to_file("hello", str(tmp_path / "s.wav"))["path"]) == 1.0

    with pytest.raises(SoundError, match="No such file"):
        sound.play(str(tmp_path / "missing.wav"))

    class Silent:
        def record(self, seconds, path):
            open(path, "wb").write(b"")

    with pytest.raises(SoundError, match="Nothing was recorded"):
        Sound(Silent()).record(1, str(tmp_path / "x.wav"))


def test_windows_backend_uses_powershell():
    seen = []

    def runner(cmd, timeout=20):
        seen.append(cmd[-1])

        if "Get-AudioDevice -List" in cmd[-1]:
            return json.dumps([{"ID": "{1}", "Name": "Speakers", "Default": True}, {"ID": "{2}", "Name": "Headphones", "Default": False}])

        return "True"

    sound = Sound(WindowsSound(runner))
    assert [d["name"] for d in sound.backend.outputs()] == ["Speakers", "Headphones"]
    sound.backend.set_output(sound.backend.outputs()[1])
    assert "Set-AudioDevice -ID '{2}'" in seen[-1]
    assert sound.mic(True)["muted"] is True
    assert "-RecordingMute $true" in "".join(seen)


def test_mac_backend_uses_switchaudiosource_and_osascript():
    seen = []

    def runner(cmd, timeout=20):
        seen.append(cmd)

        if cmd[:2] == ["SwitchAudioSource", "-a"]:
            return "MacBook Pro Speakers\nAirPods\n"

        if cmd[:2] == ["SwitchAudioSource", "-c"]:
            return "MacBook Pro Speakers\n"

        return "0"

    sound = Sound(MacSound(runner))
    assert [d["default"] for d in sound.backend.outputs()] == [True, False]
    sound.backend.set_output(sound.backend.outputs()[1])
    assert ["SwitchAudioSource", "-s", "AirPods", "-t", "output"] in seen
    assert sound.backend.mic_muted() is True

    with pytest.raises(SoundError):
        MacSound(runner).apps()


def test_backend_choice_by_system():
    assert isinstance(make_backend("Windows", runner=lambda *a, **k: ""), WindowsSound)
    assert isinstance(make_backend("Darwin", runner=lambda *a, **k: ""), MacSound)
    assert isinstance(make_backend("Linux", runner=lambda *a, **k: ""), PulseSound)


def test_sound_tools():
    tools = {t.name: t for t in create_sound_tools(Sound(PulseSound(FakePactl())))}
    assert set(tools) == {"sound.list", "sound.output", "sound.input", "sound.app_volume", "sound.mic_mute", "sound.record", "sound.play", "sound.speak_to_file"}
    assert tools["sound.output"].handler(name="buds")["verified"] is True
    assert tools["sound.list"].metadata["risk"] == "safe"

"""Sound: choose the speakers and microphone, set volume per app, mute the microphone, record, play, speak to a file.

Linux uses pactl (PulseAudio or PipeWire's compatible server). Windows and macOS have thin backends that
shell out to the usual tools; they are exercised by tests with a fake runner."""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import signal
import subprocess
import tempfile
import time
import wave


class SoundError(RuntimeError):
    pass


def run(cmd: list[str], timeout: float = 20) -> str:
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")

    except FileNotFoundError as error:
        raise SoundError(f"{cmd[0]} is not installed") from error

    except subprocess.TimeoutExpired as error:
        raise SoundError(f"{cmd[0]} timed out") from error

    if done.returncode != 0:
        raise SoundError((done.stderr or done.stdout).strip()[:200] or f"{cmd[0]} failed")

    return done.stdout


def percent(volume: dict) -> int:
    values = [int(re.sub(r"\D", "", str(v.get("value_percent", "0")))) for v in (volume or {}).values()]

    return max(values) if values else 0


def pick(items: list[dict], wanted: str, keys=("description", "name", "id")) -> dict | None:
    """The device whose name best matches what was said ('headphones', 'bluetooth', 'the buds')."""

    wanted = wanted.lower().strip()

    if not wanted:
        return None

    from difflib import SequenceMatcher

    best, best_score = None, 0.0

    for item in items:
        text = " ".join(str(item.get(k, "")) for k in keys).lower()
        score = 1.0 if wanted == str(item.get("description", "")).lower() else 0.0

        if not score:
            tokens = [t for t in re.findall(r"\w+", wanted) if t not in ("the", "my", "to", "speakers", "speaker", "output", "input", "device")] or re.findall(r"\w+", wanted)
            hit = sum(1 for t in tokens if t in text)
            score = hit / len(tokens) if tokens else 0.0

            if wanted in ("bluetooth", "headphones", "buds", "earbuds", "headset") and "bluez" in text:
                score = max(score, 0.9)

            if not score:
                score = SequenceMatcher(None, wanted, str(item.get("description", "")).lower()).ratio() * 0.6

        if score > best_score:
            best, best_score = item, score

    return best if best_score >= 0.5 else None


class PulseSound:
    """pactl: works on PulseAudio and on PipeWire's pulse server."""

    def __init__(self, runner=run):
        self.run = runner

    def _json(self, *args) -> list:
        return json.loads(self.run(["pactl", "-f", "json", *args]) or "[]")

    def _default(self, key: str) -> str:
        for line in self.run(["pactl", "info"]).splitlines():
            if line.startswith(key):
                return line.split(":", 1)[1].strip()

        return ""

    def outputs(self) -> list[dict]:
        default = self._default("Default Sink")

        return [{"id": s["name"], "name": s["description"], "default": s["name"] == default, "volume": percent(s.get("volume")), "muted": bool(s.get("mute")),
                 "bluetooth": "bluez" in s["name"], "description": s["description"]} for s in self._json("list", "sinks")]

    def inputs(self) -> list[dict]:
        default = self._default("Default Source")

        return [{"id": s["name"], "name": s["description"], "default": s["name"] == default, "volume": percent(s.get("volume")), "muted": bool(s.get("mute")),
                 "bluetooth": "bluez" in s["name"], "description": s["description"]}
                for s in self._json("list", "sources") if not s["name"].endswith(".monitor")]

    def set_output(self, device: dict) -> str:
        self.run(["pactl", "set-default-sink", device["id"]])

        for stream in self._json("list", "sink-inputs"):
            try:
                self.run(["pactl", "move-sink-input", str(stream["index"]), device["id"]])

            except SoundError:
                pass

        return device["name"]

    def set_input(self, device: dict) -> str:
        self.run(["pactl", "set-default-source", device["id"]])

        return device["name"]

    def apps(self) -> list[dict]:
        found = []

        for stream in self._json("list", "sink-inputs"):
            props = stream.get("properties", {})
            name = props.get("application.name") or props.get("media.name") or f"stream {stream['index']}"
            found.append({"index": stream["index"], "app": name, "volume": percent(stream.get("volume")), "muted": bool(stream.get("mute"))})

        return found

    def set_app_volume(self, index: int, level: int) -> None:
        self.run(["pactl", "set-sink-input-volume", str(index), f"{level}%"])

    def set_volume(self, level: int) -> None:
        self.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{level}%"])

    def set_mic_mute(self, muted: bool) -> None:
        self.run(["pactl", "set-source-mute", "@DEFAULT_SOURCE@", "1" if muted else "0"])

    def mic_muted(self) -> bool:
        return next((d["muted"] for d in self.inputs() if d["default"]), False)

    def record(self, seconds: float, path: str) -> None:
        # pw-record first: parecord writes an empty file when interrupted on some PipeWire builds
        if shutil.which("pw-record"):
            cmd = ["pw-record", "--rate", "16000", "--channels", "1", path]

        elif shutil.which("parecord"):
            cmd = ["parecord", "--file-format=wav", "--channels=1", "--rate=16000", path]

        elif shutil.which("arecord"):
            cmd = ["arecord", "-q", "-f", "S16_LE", "-r", "16000", "-c", "1", "-d", str(int(seconds) + 1), path]

        else:
            raise SoundError("No recorder found (pw-record, parecord or arecord).")

        process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

        try:
            time.sleep(seconds)

        finally:
            process.send_signal(signal.SIGINT)

            try:
                process.wait(timeout=5)

            except subprocess.TimeoutExpired:
                process.kill()


class WindowsSound:
    """PowerShell with the AudioDeviceCmdlets module when present; volume through the Windows media keys otherwise."""

    def __init__(self, runner=run):
        self.run = runner

    def _ps(self, script: str) -> str:
        return self.run(["powershell", "-NoProfile", "-Command", script])

    def _devices(self, kind: str) -> list[dict]:
        out = self._ps("Get-AudioDevice -List | Where-Object Type -eq '%s' | ConvertTo-Json -Compress" % kind)
        data = json.loads(out or "[]")
        data = data if isinstance(data, list) else [data]

        return [{"id": d["ID"], "name": d["Name"], "description": d["Name"], "default": bool(d.get("Default")), "volume": 0, "muted": False, "bluetooth": False} for d in data]

    def outputs(self) -> list[dict]:
        return self._devices("Playback")

    def inputs(self) -> list[dict]:
        return self._devices("Recording")

    def set_output(self, device: dict) -> str:
        self._ps(f"Set-AudioDevice -ID '{device['id']}'")

        return device["name"]

    set_input = set_output

    def apps(self) -> list[dict]:
        raise SoundError("Per-app volume on Windows needs the Volume Mixer (not available from here).")

    def set_app_volume(self, index: int, level: int) -> None:
        raise SoundError("Per-app volume on Windows needs the Volume Mixer (not available from here).")

    def set_volume(self, level: int) -> None:
        self._ps(f"Set-AudioDevice -PlaybackVolume {int(level)}")

    def set_mic_mute(self, muted: bool) -> None:
        self._ps(f"Set-AudioDevice -RecordingMute {'$true' if muted else '$false'}")

    def mic_muted(self) -> bool:
        return self._ps("(Get-AudioDevice -RecordingMute)").strip().lower() == "true"

    def record(self, seconds: float, path: str) -> None:
        if not shutil.which("ffmpeg"):
            raise SoundError("Recording on Windows needs ffmpeg.")

        run(["ffmpeg", "-y", "-loglevel", "error", "-f", "dshow", "-i", "audio=default", "-t", str(seconds), "-ac", "1", "-ar", "16000", path], timeout=seconds + 15)


class MacSound:
    """osascript for volume and the microphone level, SwitchAudioSource (brew) to change devices."""

    def __init__(self, runner=run):
        self.run = runner

    def _devices(self, kind: str) -> list[dict]:
        names = self.run(["SwitchAudioSource", "-a", "-t", kind]).splitlines()
        current = self.run(["SwitchAudioSource", "-c", "-t", kind]).strip()

        return [{"id": n, "name": n, "description": n, "default": n == current, "volume": 0, "muted": False, "bluetooth": False} for n in names if n.strip()]

    def outputs(self) -> list[dict]:
        return self._devices("output")

    def inputs(self) -> list[dict]:
        return self._devices("input")

    def set_output(self, device: dict) -> str:
        self.run(["SwitchAudioSource", "-s", device["id"], "-t", "output"])

        return device["name"]

    def set_input(self, device: dict) -> str:
        self.run(["SwitchAudioSource", "-s", device["id"], "-t", "input"])

        return device["name"]

    def apps(self) -> list[dict]:
        raise SoundError("macOS has no per-app volume.")

    def set_app_volume(self, index: int, level: int) -> None:
        raise SoundError("macOS has no per-app volume.")

    def set_volume(self, level: int) -> None:
        self.run(["osascript", "-e", f"set volume output volume {int(level)}"])

    def set_mic_mute(self, muted: bool) -> None:
        self.run(["osascript", "-e", f"set volume input volume {0 if muted else 75}"])

    def mic_muted(self) -> bool:
        return self.run(["osascript", "-e", "input volume of (get volume settings)"]).strip() == "0"

    def record(self, seconds: float, path: str) -> None:
        if not shutil.which("ffmpeg"):
            raise SoundError("Recording on macOS needs ffmpeg.")

        run(["ffmpeg", "-y", "-loglevel", "error", "-f", "avfoundation", "-i", ":default", "-t", str(seconds), "-ac", "1", "-ar", "16000", path], timeout=seconds + 15)


def make_backend(system: str | None = None, runner=None):
    system = system or platform.system()
    cls = {"Windows": WindowsSound, "Darwin": MacSound}.get(system, PulseSound)

    return cls(runner) if runner else cls()


class Sound:
    def __init__(self, backend=None, speaker=None, player=None):
        self.backend = backend or make_backend()
        self._speaker = speaker
        self._player = player

    def devices(self) -> dict:
        outputs, inputs = self.backend.outputs(), self.backend.inputs()

        return {"outputs": outputs, "inputs": inputs, "apps": self._apps(),
                "summary": "Speakers: " + (", ".join(f"{d['name']}{' (current)' if d['default'] else ''}" for d in outputs) or "none")
                           + ". Microphones: " + (", ".join(f"{d['name']}{' (current)' if d['default'] else ''}" for d in inputs) or "none") + "."}

    def _apps(self) -> list:
        try:
            return self.backend.apps()

        except SoundError:
            return []

    def switch(self, kind: str, name: str) -> dict:
        devices = self.backend.outputs() if kind == "output" else self.backend.inputs()
        found = pick(devices, name)

        if found is None:
            raise SoundError(f"No {'speaker' if kind == 'output' else 'microphone'} matches '{name}'. "
                             f"I can see: {', '.join(d['name'] for d in devices) or 'nothing'}.")

        (self.backend.set_output if kind == "output" else self.backend.set_input)(found)
        now = next((d["name"] for d in (self.backend.outputs() if kind == "output" else self.backend.inputs()) if d["default"]), "")

        return {"now": now, "verified": now == found["name"]}

    def app_volume(self, app: str, level: int) -> dict:
        level = max(0, min(150, int(level)))
        apps = self.backend.apps()
        wanted = app.lower().strip()
        matches = [a for a in apps if wanted in a["app"].lower() or a["app"].lower() in wanted]

        if not matches:
            raise SoundError(f"Nothing called '{app}' is playing sound. Playing now: {', '.join(a['app'] for a in apps) or 'nothing'}.")

        for a in matches:
            self.backend.set_app_volume(a["index"], level)

        after = {a["index"]: a["volume"] for a in self.backend.apps()}

        return {"apps": [a["app"] for a in matches], "volume": level, "verified": all(abs(after.get(a["index"], level) - level) <= 2 for a in matches)}

    def mic(self, muted: bool) -> dict:
        self.backend.set_mic_mute(muted)

        return {"muted": self.backend.mic_muted(), "verified": self.backend.mic_muted() == muted}

    def record(self, seconds: float, path: str | None = None) -> dict:
        seconds = max(0.5, min(float(seconds), 600))
        path = os.path.expanduser(path or os.path.join(tempfile.gettempdir(), time.strftime("riya-recording-%H%M%S.wav")))
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.backend.record(seconds, path)

        if not os.path.exists(path) or os.path.getsize(path) < 100:
            raise SoundError("Nothing was recorded (is the microphone muted or unplugged?).")

        return {"path": path, "seconds": wav_seconds(path) or seconds, "bytes": os.path.getsize(path)}

    def play(self, path: str) -> dict:
        path = os.path.expanduser(path)

        if not os.path.exists(path):
            raise SoundError(f"No such file: {path}")

        from riya.voice.tts import play_audio

        started = time.monotonic()
        ok = (self._player or play_audio)(path)

        if not ok:
            raise SoundError("No audio player worked for that file.")

        return {"played": path, "took_seconds": round(time.monotonic() - started, 1)}

    def speak_to_file(self, text: str, path: str | None = None, language: str | None = None) -> dict:
        path = os.path.expanduser(path or os.path.join(tempfile.gettempdir(), time.strftime("riya-speech-%H%M%S.wav")))

        if self._speaker is None:
            from riya.voice.tts import TextToSpeech

            self._speaker = TextToSpeech()

        if not self._speaker.synthesize_to_file(text, path, language):
            raise SoundError("No voice could write that to a file.")

        return {"path": path, "seconds": wav_seconds(path), "bytes": os.path.getsize(path)}


def wav_seconds(path: str) -> float | None:
    try:
        with wave.open(path) as file:
            return round(file.getnframes() / float(file.getframerate()), 2)

    except Exception:
        return None

"""Sound and local-device tools: speakers and microphones, recording, what is plugged in, drives."""

from __future__ import annotations

from riya.devices.plugged import Devices
from riya.sound import Sound
from riya.tools.definition import Tool


def _str(description: str) -> dict:
    return {"type": "string", "description": description}


def _tool(name, description, handler, props=None, required=(), risk="safe", caps=("read",), category="sound"):
    return Tool(
        name=name,
        description=description,
        handler=handler,
        input_schema={"type": "object", "properties": props or {}, "required": list(required)},
        metadata={"version": "1.0.0", "author": "RIYA", "category": category, "tags": ["builtin", category], "capabilities": list(caps),
                  "input_description": ", ".join(props or {}) or "No arguments.", "output_description": "Result of the action.", "risk": risk},
    )


def create_sound_tools(sound: Sound | None = None) -> list[Tool]:
    s = sound or Sound()

    return [
        _tool("sound.list", "List the speakers, headphones and microphones (which is in use) and the apps playing sound with their volume.", s.devices),
        _tool("sound.output", "Switch where sound comes out: speakers, headphones, Bluetooth buds, an HDMI screen (name or part of it).",
              lambda name: s.switch("output", name), {"name": _str("Device name, e.g. 'headphones' or 'bluetooth'")}, ["name"], "moderate", ["write"]),
        _tool("sound.input", "Switch which microphone is used (name or part of it).",
              lambda name: s.switch("input", name), {"name": _str("Microphone name")}, ["name"], "moderate", ["write"]),
        _tool("sound.app_volume", "Set the volume of one app that is playing sound (for example Chrome or Spotify), 0 to 100.",
              lambda app, level: s.app_volume(app, int(level)), {"app": _str("App name"), "level": {"type": "integer", "description": "0-100"}}, ["app", "level"], "moderate", ["write"]),
        _tool("sound.mic_mute", "Mute or unmute the microphone.",
              lambda muted: s.mic(bool(muted)), {"muted": {"type": "boolean", "description": "true to mute"}}, ["muted"], "moderate", ["write"]),
        _tool("sound.record", "Record from the microphone for N seconds into a WAV file.",
              lambda seconds=5, path=None: s.record(float(seconds), path), {"seconds": {"type": "number", "description": "How long"}, "path": _str("Output .wav path (optional)")},
              [], "moderate", ["read"]),
        _tool("sound.play", "Play an audio file through the speakers.",
              lambda path: s.play(path), {"path": _str("Audio file")}, ["path"], "low", ["read"]),
        _tool("sound.speak_to_file", "Turn text into speech and save it as a WAV file.",
              lambda text, path=None, language=None: s.speak_to_file(text, path, language), {"text": _str("What to say"), "path": _str("Output .wav path (optional)"), "language": _str("Language code (optional)")},
              ["text"], "low", ["write"]),
    ]


def create_device_tools(devices: Devices | None = None) -> list[Tool]:
    d = devices or Devices()
    drive = {"device": _str("Drive name, label or /dev path, e.g. 'sdb1' or 'BACKUP'")}

    return [
        _tool("devices.plugged", "What is plugged in right now: USB devices, drives, cameras, phones (adb) and connected Bluetooth devices with batteries.",
              d.plugged, category="devices"),
        _tool("devices.usb", "List USB devices.", lambda: {"usb": d.usb()}, category="devices"),
        _tool("devices.drives", "List drives and partitions, which are removable and where they are mounted.", lambda: {"drives": d.drives()}, category="devices"),
        _tool("devices.cameras", "List cameras.", lambda: {"cameras": d.cameras()}, category="devices"),
        _tool("devices.phones", "List Android phones connected by cable or Wi-Fi debugging (adb devices).", lambda: {"phones": d.phones()}, category="devices"),
        _tool("devices.bluetooth", "List Bluetooth devices, whether they are connected, and their battery level.", lambda: {"bluetooth": d.bluetooth()}, category="devices"),
        _tool("devices.mount", "Mount a drive so its files can be used.", d.mount, drive, ["device"], "dangerous", ["write"], "devices"),
        _tool("devices.unmount", "Unmount a drive (never the system drive).", d.unmount, drive, ["device"], "dangerous", ["write"], "devices"),
        _tool("devices.eject", "Safely eject a removable drive: unmounts it and powers it off (never the system drive).", d.eject, drive, ["device"], "dangerous", ["write"], "devices"),
    ]

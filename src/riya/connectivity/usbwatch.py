"""Watch for things being plugged in or unplugged (USB devices, drives) and announce them in plain words.

It polls `lsusb` (Linux), PowerShell (Windows) or system_profiler (macOS) every few seconds and compares with the last look.
`simulate` is the test hook: it pushes a fake change through the same announce path without any hardware."""

from __future__ import annotations

import re
import threading

from riya.connectivity.base import ConnError, run, system_name

PHONE_WORDS = ("android", "pixel", "galaxy", "samsung", "oneplus", "xiaomi", "redmi", "iphone", "apple mobile", "huawei", "motorola", "mtp", "nexus", "realme", "oppo", "vivo", "nothing phone")
PHONE_VENDORS = {"18d1", "04e8", "2717", "22b8", "12d1", "2a70", "05ac", "0bb4", "2d95", "1782"}
DRIVE_WORDS = ("mass storage", "flash", "sandisk", "kingston", "ultra", "disk", "drive", "storage", "card reader", "ssd", "hdd", "cruzer", "datatraveler", "usb stick", "pendrive", "transcend")
INPUT_WORDS = ("keyboard", "mouse", "trackpad", "touchpad", "gamepad", "controller", "joystick")
CAMERA_WORDS = ("camera", "webcam", "gopro")
AUDIO_WORDS = ("headset", "headphone", "microphone", "speaker", "audio", "dac")
BOARD_WORDS = ("arduino", "esp32", "esp8266", "ch340", "cp210", "ftdi", "serial", "stm32", "raspberry pi pico", "uart")


def classify(name: str, usb_id: str = "") -> str:
    n = name.lower()

    if usb_id.split(":")[0].lower() in PHONE_VENDORS and not any(w in n for w in INPUT_WORDS):
        return "phone"

    for kind, words in (("phone", PHONE_WORDS), ("camera", CAMERA_WORDS), ("input", INPUT_WORDS), ("audio", AUDIO_WORDS), ("board", BOARD_WORDS), ("drive", DRIVE_WORDS)):
        if any(w in n for w in words):
            return kind

    return "other"


def describe(kind: str, name: str, added: bool) -> str:
    if added:
        text = {"phone": "A phone was plugged in", "drive": "A drive was plugged in", "camera": "A camera was plugged in", "input": "A keyboard or mouse was plugged in",
                "audio": "An audio device was plugged in", "board": "A development board was plugged in"}.get(kind, "A USB device was plugged in")
    else:
        text = {"phone": "The phone was unplugged", "drive": "A drive was unplugged"}.get(kind, "A USB device was unplugged")

    return f"{text}: {name}." if name else text + "."


def snapshot(system: str | None = None, runner=run) -> dict[str, dict]:
    """{key: {name, id}} of everything attached right now (root hubs left out)."""

    system = system or system_name()
    found = {}

    if system == "linux":
        for line in runner(["lsusb"]).splitlines():
            m = re.match(r"Bus (\d+) Device (\d+): ID ([0-9a-f]{4}:[0-9a-f]{4})\s*(.*)", line)

            if m and "root hub" not in m.group(4):
                found[f"{m.group(1)}-{m.group(2)}-{m.group(3)}"] = {"name": m.group(4).strip() or "unknown device", "id": m.group(3)}
    elif system == "windows":
        for line in runner(["powershell", "-NoProfile", "-Command", "Get-PnpDevice -PresentOnly -Class USB,DiskDrive,WPD,Camera,Image | ForEach-Object { $_.InstanceId + '|' + $_.FriendlyName }"]).splitlines():
            key, _, name = line.partition("|")

            if name.strip():
                found[key.strip()] = {"name": name.strip(), "id": ""}
    else:
        for i, name in enumerate(re.findall(r"^\s{8}(\S.*):\s*$", runner(["system_profiler", "SPUSBDataType"]), re.M)):
            found[f"{i}-{name}"] = {"name": name, "id": ""}

    return found


class UsbWatcher:
    def __init__(self, announce, interval: float = 3.0, take=snapshot):
        self.announce = announce  # announce(title, text, speak)
        self.interval = interval
        self.take = take
        self.last: dict | None = None
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.history: list[str] = []

    def changes(self, now: dict) -> list[str]:
        before = self.last

        if before is None:
            return []

        said = []

        for key, d in now.items():
            if key not in before:
                said.append(describe(classify(d["name"], d["id"]), d["name"], True))

        for key, d in before.items():
            if key not in now:
                said.append(describe(classify(d["name"], d["id"]), d["name"], False))

        return said

    def poll_once(self) -> list[str]:
        try:
            now = self.take()
        except ConnError:
            return []

        said = self.changes(now)
        self.last = now

        for text in said:
            self.say(text)

        return said

    def say(self, text: str) -> None:
        self.history = (self.history + [text])[-20:]

        try:
            self.announce("Plugged in" if "plugged in" in text else "Unplugged", text, True)
        except Exception:
            pass

    def simulate(self, kind: str = "phone", name: str = "", added: bool = True) -> str:
        """The test hook: say what would be said if this kind of device had just been plugged in, with no hardware."""

        name = name or {"phone": "Pixel 8", "drive": "SanDisk Ultra", "camera": "USB camera", "input": "USB keyboard"}.get(kind, "USB device")
        text = describe(classify(name) if kind == "other" else kind, name, added)
        self.say(text)

        return text

    def start(self) -> None:
        if self.thread is not None:
            return

        try:
            self.last = self.take()
        except ConnError:
            self.last = None

        def loop():
            while not self.stop_event.wait(self.interval):
                self.poll_once()

        self.thread = threading.Thread(target=loop, daemon=True, name="riya-usb-watch")
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()


_watcher: UsbWatcher | None = None


def get_watcher() -> UsbWatcher | None:
    return _watcher


def start_watcher(announce, interval: float = 3.0) -> UsbWatcher:
    global _watcher

    if _watcher is None:
        _watcher = UsbWatcher(announce, interval)
        _watcher.start()

    return _watcher


def stop_watcher() -> None:
    global _watcher

    if _watcher is not None:
        _watcher.stop()
        _watcher = None

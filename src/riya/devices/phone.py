"""A phone bridge through KDE Connect (kdeconnect-cli) or ADB, when installed."""

from __future__ import annotations

import os
import shutil
import tempfile

from riya.osctl.base import OSControlError, Unsupported, run
from riya.tools.definition import Tool


class PhoneBridge:
    def __init__(self, runner=run, which=shutil.which):
        self.runner = runner
        self.which = which

    def _exec(self, cmd, timeout=30, input=None) -> str:
        result = self.runner(cmd, timeout=timeout, input=input)

        if not result.ok:
            raise OSControlError(f"{cmd[0]} failed: {(result.stderr or result.stdout).strip()[:200]}")

        return result.stdout

    def _need(self, tool: str, hint: str) -> None:
        if not self.which(tool):
            raise Unsupported(f"'{tool}' is not installed. {hint}")

    # KDE Connect -------------------------------------------------------------

    def devices(self) -> list[dict]:
        out = []

        if self.which("kdeconnect-cli"):
            for line in self._exec(["kdeconnect-cli", "-l"]).splitlines():
                if line.startswith("- "):
                    name, _, rest = line[2:].partition(": ")
                    out.append({"via": "kdeconnect", "name": name.strip(), "id": rest.split()[0] if rest else "",
                                "reachable": "reachable" in rest and "paired" in rest})

        if self.which("adb"):
            for line in self._exec(["adb", "devices"]).splitlines()[1:]:
                parts = line.split()

                if len(parts) >= 2 and parts[1] == "device":
                    out.append({"via": "adb", "name": parts[0], "id": parts[0], "reachable": True})

        if not out and not (self.which("kdeconnect-cli") or self.which("adb")):
            raise Unsupported("Install KDE Connect (kdeconnect-cli) or Android platform-tools (adb) to reach a phone.")

        return out

    def ping(self, device: str) -> str:
        self._need("kdeconnect-cli", "Install KDE Connect and pair the phone.")
        self._exec(["kdeconnect-cli", "-d", device, "--ping"])

        return "pinged"

    def share_file(self, device: str, path: str) -> str:
        self._need("kdeconnect-cli", "Install KDE Connect and pair the phone.")
        self._exec(["kdeconnect-cli", "-d", device, "--share", path])

        return f"sent {path}"

    def share_text(self, device: str, text: str) -> str:
        self._need("kdeconnect-cli", "Install KDE Connect and pair the phone.")
        self._exec(["kdeconnect-cli", "-d", device, "--share-text", text])

        return "sent"

    def notify(self, device: str, text: str) -> str:
        self._need("kdeconnect-cli", "Install KDE Connect and pair the phone.")
        self._exec(["kdeconnect-cli", "-d", device, "--ping-msg", text])

        return "sent"

    def send_sms(self, device: str, number: str, message: str) -> str:
        self._need("kdeconnect-cli", "Install KDE Connect and pair the phone.")
        self._exec(["kdeconnect-cli", "-d", device, "--send-sms", message, "--destination", number])

        return f"SMS sent to {number}"

    # ADB ---------------------------------------------------------------------------

    def _adb(self, serial: str | None, *args) -> list[str]:
        self._need("adb", "Install Android platform-tools and enable USB debugging.")

        return ["adb", *(["-s", serial] if serial else []), *args]

    def battery(self, serial: str | None = None) -> dict:
        out = self._exec(self._adb(serial, "shell", "dumpsys", "battery"))
        values = {k.strip(): v.strip() for k, _, v in (line.partition(":") for line in out.splitlines()) if v}

        return {"level": int(values.get("level", -1)), "charging": values.get("AC powered") == "true" or values.get("USB powered") == "true"}

    def screenshot(self, serial: str | None = None, path: str | None = None) -> str:
        path = path or os.path.join(tempfile.gettempdir(), "riya-phone.png")
        self._exec(self._adb(serial, "shell", "screencap", "-p", "/sdcard/riya.png"))
        self._exec(self._adb(serial, "pull", "/sdcard/riya.png", path))

        return path

    def tap(self, x: int, y: int, serial: str | None = None) -> str:
        self._exec(self._adb(serial, "shell", "input", "tap", str(int(x)), str(int(y))))

        return f"tapped {int(x)},{int(y)}"

    def type_text(self, text: str, serial: str | None = None) -> str:
        self._exec(self._adb(serial, "shell", "input", "text", text.replace(" ", "%s")))

        return "typed"

    def open_app(self, package: str, serial: str | None = None) -> str:
        self._exec(self._adb(serial, "shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1"))

        return f"opened {package}"


def create_phone_tools(bridge: PhoneBridge | None = None) -> list[Tool]:
    b = bridge or PhoneBridge()

    def tool(name, description, handler, props, required, risk, caps):
        return Tool(name=name, description=description, handler=handler,
                    input_schema={"type": "object", "properties": {k: {"type": v} for k, v in props.items()}, "required": required},
                    metadata={"version": "1.0.0", "author": "RIYA", "category": "phone", "tags": ["phone"], "capabilities": caps,
                              "input_description": ", ".join(props) or "No arguments.", "output_description": "Phone action result.", "risk": risk})

    return [
        tool("phone.devices", "List phones reachable by KDE Connect or ADB.", b.devices, {}, [], "safe", ["read"]),
        tool("phone.ping", "Ping a paired phone (makes it buzz).", b.ping, {"device": "string"}, ["device"], "low", ["write"]),
        tool("phone.share_text", "Send text to a paired phone.", b.share_text, {"device": "string", "text": "string"}, ["device", "text"], "moderate", ["write"]),
        tool("phone.share_file", "Send a file to a paired phone.", b.share_file, {"device": "string", "path": "string"}, ["device", "path"], "moderate", ["write"]),
        tool("phone.send_sms", "Send an SMS through a paired phone.", b.send_sms, {"device": "string", "number": "string", "message": "string"}, ["device", "number", "message"], "dangerous", ["write", "sms"]),
        tool("phone.battery", "Phone battery level (ADB).", b.battery, {"serial": "string"}, [], "safe", ["read"]),
        tool("phone.screenshot", "Screenshot of the phone screen (ADB).", b.screenshot, {"serial": "string", "path": "string"}, [], "low", ["read"]),
        tool("phone.tap", "Tap the phone screen (ADB).", b.tap, {"x": "integer", "y": "integer", "serial": "string"}, ["x", "y"], "dangerous", ["input:control"]),
        tool("phone.type_text", "Type text on the phone (ADB).", b.type_text, {"text": "string", "serial": "string"}, ["text"], "dangerous", ["input:control"]),
        tool("phone.open_app", "Open an app on the phone by package name (ADB).", b.open_app, {"package": "string", "serial": "string"}, ["package"], "moderate", ["write"]),
    ]

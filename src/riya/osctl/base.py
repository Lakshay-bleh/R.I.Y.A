"""Shared pieces for the per-OS control backends."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


class OSControlError(RuntimeError):
    """An OS command failed. The message says what and why."""


class Unsupported(OSControlError):
    """This OS (or this machine's setup) cannot do that."""


@dataclass
class CmdResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def run(cmd: list[str], timeout: float = 30, input: str | None = None) -> CmdResult:
    """Run a command without a shell. Never raises for ordinary failures."""

    try:
        done = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            input=input,
            encoding="utf-8",
            errors="replace",
        )

    except FileNotFoundError:
        return CmdResult(127, "", f"{cmd[0]}: command not found")

    except subprocess.TimeoutExpired:
        return CmdResult(124, "", f"{cmd[0]}: timed out after {timeout}s")

    except OSError as error:
        return CmdResult(126, "", f"{cmd[0]}: {error}")

    return CmdResult(done.returncode, done.stdout or "", done.stderr or "")


POWER_ACTIONS = ("lock", "sleep", "hibernate", "restart", "shutdown")
MEDIA_ACTIONS = ("play", "pause", "play_pause", "next", "previous", "stop")


def parse_schedule(text: str) -> dict:
    """Understand a few human schedule phrases (or a raw 5-field cron line).

    "every 15 minutes", "hourly", "daily at 09:30", "at logon",
    "*/5 * * * *"
    """

    value = text.strip().lower()

    match = re.fullmatch(r"every\s+(\d+)\s*(?:m|min|mins|minute|minutes)", value)

    if match:
        return {"kind": "minutes", "minutes": int(match.group(1))}

    if value == "hourly":
        return {"kind": "minutes", "minutes": 60}

    match = re.fullmatch(r"(?:daily|every day)(?:\s+at)?\s+(\d{1,2}):(\d{2})", value)

    if match:
        hour, minute = int(match.group(1)), int(match.group(2))

        if hour > 23 or minute > 59:
            raise OSControlError(f"Bad time in schedule: {text}")

        return {"kind": "daily", "hour": hour, "minute": minute}

    if value in ("at logon", "on login", "at login", "logon"):
        return {"kind": "logon"}

    if len(value.split()) == 5:
        return {"kind": "cron", "cron": text.strip()}

    raise OSControlError(
        f"Could not understand schedule '{text}'. Try 'every 15 minutes', "
        "'daily at 09:30', 'at logon', or a 5-field cron line."
    )


def cron_line(schedule: dict) -> str:
    kind = schedule["kind"]

    if kind == "cron":
        return schedule["cron"]

    if kind == "minutes":
        minutes = schedule["minutes"]

        if minutes >= 60 and minutes % 60 == 0:
            return f"0 */{minutes // 60} * * *"

        return f"*/{minutes} * * * *"

    if kind == "daily":
        return f"{schedule['minute']} {schedule['hour']} * * *"

    if kind == "logon":
        return "@reboot"

    raise OSControlError(f"Unsupported schedule {schedule}")


class OSBackend:
    """One operating system's way of doing each thing.

    Methods raise Unsupported by default. Subclasses override what they can.
    `runner` and `which` are injectable so tests never touch the real OS.
    """

    name = "base"

    def __init__(self, runner=run, which=shutil.which, home: Path | None = None):
        self.runner = runner
        self.which = which
        self.home = Path(home) if home else Path.home()

    # -- helpers ---------------------------------------------------------

    def exec(self, cmd: list[str], timeout: float = 30, input: str | None = None) -> str:
        """Run and return stdout; raise OSControlError with stderr on failure."""

        result = self.runner(cmd, timeout=timeout, input=input)

        if not result.ok:
            detail = (result.stderr or result.stdout).strip()[:300]

            raise OSControlError(f"{cmd[0]} failed ({result.returncode}): {detail}")

        return result.stdout

    def need(self, tool: str, hint: str = "") -> str:
        path = self.which(tool)

        if not path:
            raise Unsupported(f"'{tool}' is not installed. {hint}".strip())

        return path

    def unsupported(self, what: str):
        raise Unsupported(f"{what} is not supported on {self.name}.")

    @staticmethod
    def json_out(text: str):
        text = text.strip()

        if not text:
            return []

        value = json.loads(text)

        return value if isinstance(value, list) else [value]

    @staticmethod
    def clamp(level: int) -> int:
        return max(0, min(100, int(level)))

    # -- cross-platform through psutil ----------------------------------

    def battery(self) -> dict:
        import psutil

        sensor = getattr(psutil, "sensors_battery", lambda: None)()

        if sensor is None:
            return {"present": False}

        return {
            "present": True,
            "percent": round(sensor.percent, 1),
            "plugged_in": bool(sensor.power_plugged),
            "minutes_left": (
                None
                if sensor.secsleft in (None, -1, -2)
                else round(sensor.secsleft / 60)
            ),
        }

    def network_info(self) -> dict:
        import psutil

        interfaces = {}
        stats = psutil.net_if_stats()

        for name, addresses in psutil.net_if_addrs().items():
            entries = [
                address.address
                for address in addresses
                if getattr(address.family, "name", "") in ("AF_INET", "AF_INET6")
            ]
            interfaces[name] = {
                "addresses": entries,
                "up": bool(stats[name].isup) if name in stats else None,
            }

        return {"interfaces": interfaces}

    def screenshot(self, path: str) -> str:
        try:
            import pyautogui

            pyautogui.screenshot(path)

            return path

        except Exception as error:
            raise Unsupported(f"Could not take a screenshot: {error}") from error

    # -- everything else: override per OS -------------------------------

    def volume_get(self) -> dict: self.unsupported("Volume")
    def volume_set(self, level: int) -> dict: self.unsupported("Volume")
    def mute_set(self, muted: bool) -> dict: self.unsupported("Mute")
    def brightness_get(self) -> dict: self.unsupported("Brightness")
    def brightness_set(self, level: int) -> dict: self.unsupported("Brightness")
    def wifi_status(self) -> dict: self.unsupported("Wi-Fi")
    def wifi_set(self, enabled: bool) -> dict: self.unsupported("Wi-Fi")
    def wifi_list(self) -> list: self.unsupported("Wi-Fi")
    def wifi_connect(self, ssid: str, password: str | None = None) -> str: self.unsupported("Wi-Fi")
    def bluetooth_status(self) -> dict: self.unsupported("Bluetooth")
    def bluetooth_set(self, enabled: bool) -> dict: self.unsupported("Bluetooth")
    def bluetooth_list(self) -> list: self.unsupported("Bluetooth")
    def bluetooth_connect(self, device: str) -> str: self.unsupported("Bluetooth")
    def power(self, action: str) -> str: self.unsupported("Power")
    def theme_get(self) -> dict: self.unsupported("Theme")
    def theme_set(self, mode: str) -> dict: self.unsupported("Theme")
    def wallpaper_set(self, path: str) -> str: self.unsupported("Wallpaper")
    def display_info(self) -> list: self.unsupported("Display info")
    def window_list(self) -> list: self.unsupported("Window list")
    def window_focus(self, title: str) -> str: self.unsupported("Window focus")
    def window_move(self, title: str, x: int, y: int, width: int | None = None, height: int | None = None) -> str: self.unsupported("Window move")
    def window_minimize(self, title: str) -> str: self.unsupported("Window minimize")
    def window_close(self, title: str) -> str: self.unsupported("Window close")
    def startup_list(self) -> list: self.unsupported("Startup apps")
    def startup_add(self, name: str, command: str) -> str: self.unsupported("Startup apps")
    def startup_remove(self, name: str) -> str: self.unsupported("Startup apps")
    def service_list(self, scope: str = "system") -> list: self.unsupported("Services")
    def service_control(self, name: str, action: str, scope: str = "system") -> str: self.unsupported("Services")
    def env_get(self, name: str) -> dict: self.unsupported("Environment variables")
    def env_set(self, name: str, value: str) -> str: self.unsupported("Environment variables")
    def env_unset(self, name: str) -> str: self.unsupported("Environment variables")
    def registry_read(self, path: str, name: str | None = None): self.unsupported("The registry")
    def registry_write(self, path: str, name: str, value, kind: str = "REG_SZ") -> str: self.unsupported("The registry")
    def gsettings_get(self, schema: str, key: str) -> str: self.unsupported("gsettings")
    def gsettings_set(self, schema: str, key: str, value: str) -> str: self.unsupported("gsettings")
    def package_manager(self) -> str: self.unsupported("Package management")
    def package_list(self, query: str | None = None) -> list: self.unsupported("Package management")
    def package_install(self, name: str) -> str: self.unsupported("Package management")
    def package_uninstall(self, name: str) -> str: self.unsupported("Package management")
    def clipboard_get(self) -> str: self.unsupported("Clipboard")
    def clipboard_set(self, text: str) -> str: self.unsupported("Clipboard")
    def notify(self, title: str, message: str) -> str: self.unsupported("Notifications")
    def media(self, action: str) -> str: self.unsupported("Media keys")
    def task_list(self) -> list: self.unsupported("Scheduled tasks")
    def task_create(self, name: str, command: str, schedule: str) -> str: self.unsupported("Scheduled tasks")
    def task_delete(self, name: str) -> str: self.unsupported("Scheduled tasks")


def safe_name(name: str) -> str:
    """A file/task-safe name: letters, digits, dash, underscore, dot."""

    cleaned = re.sub(r"[^A-Za-z0-9._-]", "-", name.strip())

    if not cleaned or cleaned.startswith("."):
        raise OSControlError(f"Bad name '{name}'")

    return cleaned

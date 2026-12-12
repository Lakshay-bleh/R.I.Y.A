"""macOS: osascript, networksetup, pmset, launchctl, brew, pbcopy."""

from __future__ import annotations

import os
import re
import shlex

from riya.osctl.base import (
    POWER_ACTIONS,
    OSBackend,
    OSControlError,
    Unsupported,
    cron_line,
    parse_schedule,
    safe_name,
)

PROFILE_MARK = "# riya-env"
CRON_MARK = "# riya:"


def asq(text: str) -> str:
    """Quote for an AppleScript string literal."""

    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


class MacBackend(OSBackend):
    name = "macos"

    def osa(self, script: str, timeout: float = 30) -> str:
        return self.exec(["osascript", "-e", script], timeout=timeout).strip()

    # -- audio / display -------------------------------------------------

    def volume_get(self) -> dict:
        out = self.osa("get volume settings")
        volume = re.search(r"output volume:(\d+)", out)
        muted = re.search(r"output muted:(true|false)", out)

        if not volume:
            raise OSControlError(f"Could not read volume from: {out[:100]}")

        return {"volume": int(volume.group(1)), "muted": bool(muted and muted.group(1) == "true")}

    def volume_set(self, level: int) -> dict:
        level = self.clamp(level)
        self.osa(f"set volume output volume {level}")

        return {"volume": level}

    def mute_set(self, muted: bool) -> dict:
        self.osa(f"set volume output muted {'true' if muted else 'false'}")

        return {"muted": bool(muted)}

    def brightness_get(self) -> dict:
        self.need("brightness", "Install it with: brew install brightness")
        out = self.exec(["brightness", "-l"])
        match = re.search(r"brightness\s+([0-9.]+)", out)

        if not match:
            raise OSControlError("Could not read brightness")

        return {"brightness": round(float(match.group(1)) * 100)}

    def brightness_set(self, level: int) -> dict:
        self.need("brightness", "Install it with: brew install brightness")
        level = max(1, self.clamp(level))
        self.exec(["brightness", f"{level / 100:.2f}"])

        return {"brightness": level}

    def display_info(self) -> list:
        out = self.exec(["system_profiler", "SPDisplaysDataType"], timeout=60)
        displays = []

        for match in re.finditer(r"^\s{8}(.+):\n(?:.*\n)*?\s+Resolution:\s*(.+)$", out, re.M):
            displays.append({"name": match.group(1).strip(), "resolution": match.group(2).strip()})

        return displays

    # -- wifi / bluetooth ------------------------------------------------

    def _wifi_device(self) -> str:
        out = self.exec(["networksetup", "-listallhardwareports"])
        match = re.search(r"Hardware Port: (?:Wi-Fi|AirPort)\s*\nDevice: (\w+)", out)

        if not match:
            raise Unsupported("No Wi-Fi hardware found.")

        return match.group(1)

    def wifi_status(self) -> dict:
        out = self.exec(["networksetup", "-getairportpower", self._wifi_device()])

        return {"enabled": out.strip().endswith("On")}

    def wifi_set(self, enabled: bool) -> dict:
        self.exec(["networksetup", "-setairportpower", self._wifi_device(), "on" if enabled else "off"])

        return {"enabled": bool(enabled)}

    def wifi_list(self) -> list:
        airport = (
            "/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport"
        )

        if os.path.exists(airport):
            out = self.exec([airport, "-s"], timeout=45)
            networks = []

            for line in out.splitlines()[1:]:
                match = re.match(r"\s*(.+?)\s+([0-9a-f:]{17})\s+(-\d+)\s+\S+\s+\S+\s+\S+\s+(.*)$", line)

                if match:
                    networks.append(
                        {"ssid": match.group(1), "signal": int(match.group(3)), "security": match.group(4)}
                    )

            return networks

        # Recent macOS removed `airport`; fall back to remembered networks.
        out = self.exec(["networksetup", "-listpreferredwirelessnetworks", self._wifi_device()])

        return [
            {"ssid": line.strip(), "signal": None, "security": None}
            for line in out.splitlines()[1:]
            if line.strip()
        ]

    def wifi_connect(self, ssid: str, password: str | None = None) -> str:
        cmd = ["networksetup", "-setairportnetwork", self._wifi_device(), ssid]

        if password:
            cmd.append(password)

        out = self.exec(cmd, timeout=60)

        if "Failed" in out or "Error" in out:
            raise OSControlError(out.strip()[:200])

        return f"Connected to {ssid}"

    def bluetooth_status(self) -> dict:
        self.need("blueutil", "Install it with: brew install blueutil")

        return {"enabled": self.exec(["blueutil", "--power"]).strip() == "1"}

    def bluetooth_set(self, enabled: bool) -> dict:
        self.need("blueutil", "Install it with: brew install blueutil")
        self.exec(["blueutil", "--power", "1" if enabled else "0"])

        return {"enabled": bool(enabled)}

    def bluetooth_list(self) -> list:
        self.need("blueutil", "Install it with: brew install blueutil")
        out = self.exec(["blueutil", "--paired"])
        devices = []

        for line in out.splitlines():
            match = re.match(r"address: ([0-9a-f-]{17}), (connected|not connected).*?name: \"(.*?)\"", line)

            if match:
                devices.append(
                    {"address": match.group(1), "name": match.group(3), "connected": match.group(2) == "connected"}
                )

        return devices

    def bluetooth_connect(self, device: str) -> str:
        self.need("blueutil", "Install it with: brew install blueutil")
        address = device

        if not re.fullmatch(r"[0-9a-f-]{17}", device, re.I):
            matches = [d for d in self.bluetooth_list() if device.lower() in d["name"].lower()]

            if not matches:
                raise OSControlError(f"No paired Bluetooth device matches '{device}'.")

            address = matches[0]["address"]

        self.exec(["blueutil", "--connect", address], timeout=30)

        return f"Connected to {address}"

    # -- power / theme ---------------------------------------------------

    def power(self, action: str) -> str:
        events = 'tell application "System Events" to '
        commands = {
            "lock": ["pmset", "displaysleepnow"],
            "sleep": ["pmset", "sleepnow"],
            "hibernate": ["pmset", "sleepnow"],
            "restart": ["osascript", "-e", events + "restart"],
            "shutdown": ["osascript", "-e", events + "shut down"],
        }

        if action not in POWER_ACTIONS:
            raise OSControlError(f"Unknown power action '{action}'")

        self.exec(commands[action])

        return f"{action} requested"

    def theme_get(self) -> dict:
        out = self.osa(
            'tell application "System Events" to tell appearance preferences to get dark mode'
        )

        return {"mode": "dark" if out == "true" else "light"}

    def theme_set(self, mode: str) -> dict:
        if mode not in ("dark", "light"):
            raise OSControlError("mode must be 'dark' or 'light'")

        self.osa(
            'tell application "System Events" to tell appearance preferences to set dark mode to '
            + ("true" if mode == "dark" else "false")
        )

        return {"mode": mode}

    def wallpaper_set(self, path: str) -> str:
        self.osa(
            'tell application "System Events" to tell every desktop to set picture to '
            + asq(os.path.abspath(path))
        )

        return f"Wallpaper set to {path}"

    # -- windows ---------------------------------------------------------

    def window_list(self) -> list:
        out = self.osa(
            'tell application "System Events" to get name of every process whose background only is false'
        )

        return [{"app": name.strip(), "title": name.strip()} for name in out.split(", ") if name.strip()]

    def _app_tell(self, title: str, body: str) -> None:
        self.osa(f'tell application "System Events" to tell process {asq(title)} to {body}')

    def window_focus(self, title: str) -> str:
        self.osa(f"tell application {asq(title)} to activate")

        return f"Focused '{title}'"

    def window_move(self, title, x, y, width=None, height=None) -> str:
        self._app_tell(title, f"set position of window 1 to {{{int(x)}, {int(y)}}}")

        if width and height:
            self._app_tell(title, f"set size of window 1 to {{{int(width)}, {int(height)}}}")

        return f"Moved '{title}'"

    def window_minimize(self, title: str) -> str:
        self._app_tell(title, "set value of attribute \"AXMinimized\" of window 1 to true")

        return f"Minimized '{title}'"

    def window_close(self, title: str) -> str:
        self.osa(f"tell application {asq(title)} to close window 1")

        return f"Asked '{title}' to close"

    # -- startup / services / env ---------------------------------------

    def startup_list(self) -> list:
        out = self.osa('tell application "System Events" to get the name of every login item')

        return [{"name": name.strip()} for name in out.split(", ") if name.strip()]

    def startup_add(self, name: str, command: str) -> str:
        self.osa(
            'tell application "System Events" to make login item at end with properties '
            f"{{path:{asq(command)}, hidden:false, name:{asq(name)}}}"
        )

        return f"'{name}' will start at login (command must be an app path)"

    def startup_remove(self, name: str) -> str:
        self.osa(f'tell application "System Events" to delete login item {asq(name)}')

        return f"Removed '{name}' from startup"

    def service_list(self, scope: str = "system") -> list:
        out = self.exec(["launchctl", "list"])
        services = []

        for line in out.splitlines()[1:]:
            parts = line.split(None, 2)

            if len(parts) == 3:
                services.append(
                    {"name": parts[2], "pid": None if parts[0] == "-" else int(parts[0]), "status": parts[1]}
                )

        return services

    def service_control(self, name: str, action: str, scope: str = "system") -> str:
        if action not in ("start", "stop", "restart"):
            raise OSControlError("action must be start, stop or restart")

        if action == "restart":
            self.exec(["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{name}"])

        else:
            self.exec(["launchctl", action, name])

        return f"{action} {name}: done"

    def _profile(self):
        return self.home / ".zprofile"

    def _profile_lines(self) -> list[str]:
        path = self._profile()

        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def env_get(self, name: str) -> dict:
        return {"name": name, "value": os.environ.get(name)}

    def env_set(self, name: str, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise OSControlError(f"Bad variable name '{name}'")

        lines = [l for l in self._profile_lines() if not l.startswith(f"export {name}=")]
        lines.append(f"export {name}={shlex.quote(value)} {PROFILE_MARK}")
        self._profile().write_text("\n".join(lines) + "\n", encoding="utf-8")

        return f"{name} saved to ~/.zprofile (new sessions will see it)"

    def env_unset(self, name: str) -> str:
        lines = [l for l in self._profile_lines() if not l.startswith(f"export {name}=")]
        self._profile().write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

        return f"{name} removed from ~/.zprofile"

    # -- packages --------------------------------------------------------

    def package_manager(self) -> str:
        self.need("brew", "Install Homebrew from https://brew.sh")

        return "brew"

    def package_list(self, query: str | None = None) -> list:
        self.package_manager()
        rows = []

        for line in self.exec(["brew", "list", "--versions"], timeout=120).splitlines():
            parts = line.split()

            if len(parts) >= 2 and (not query or query.lower() in parts[0].lower()):
                rows.append({"name": parts[0], "version": parts[1]})

        return rows[:200]

    def package_install(self, name: str) -> str:
        self.package_manager()
        self.exec(["brew", "install", name], timeout=1200)

        return f"Installed {name}"

    def package_uninstall(self, name: str) -> str:
        self.package_manager()
        self.exec(["brew", "uninstall", name], timeout=600)

        return f"Uninstalled {name}"

    # -- clipboard / notify / screenshot -----------------------------------

    def clipboard_get(self) -> str:
        return self.exec(["pbpaste"])

    def clipboard_set(self, text: str) -> str:
        self.exec(["pbcopy"], input=text)

        return f"Copied {len(text)} characters"

    def notify(self, title: str, message: str) -> str:
        self.osa(f"display notification {asq(message)} with title {asq(title)}")

        return "Notification sent"

    def screenshot(self, path: str) -> str:
        self.exec(["screencapture", "-x", path])

        return path

    def media(self, action: str) -> str:
        from riya.osctl.base import MEDIA_ACTIONS

        if action not in MEDIA_ACTIONS:
            raise OSControlError(f"action must be one of {', '.join(MEDIA_ACTIONS)}")

        verb = {"play": "play", "pause": "pause", "play_pause": "playpause", "stop": "pause", "next": "next track", "previous": "previous track"}[action]
        self.osa(f'tell application "Music" to {verb}')

        return action

    # -- scheduled tasks (cron) -----------------------------------------

    def _crontab(self) -> list[str]:
        result = self.runner(["crontab", "-l"], timeout=15, input=None)

        return result.stdout.splitlines() if result.ok else []

    def task_list(self) -> list:
        tasks = []

        for line in self._crontab():
            if CRON_MARK in line:
                body, name = line.rsplit(CRON_MARK, 1)
                tasks.append({"name": name.strip(), "entry": body.strip()})

        return tasks

    def task_create(self, name: str, command: str, schedule: str) -> str:
        name = safe_name(name)
        spec = cron_line(parse_schedule(schedule))
        lines = [l for l in self._crontab() if not l.endswith(f"{CRON_MARK}{name}")]
        lines.append(f"{spec} {command} {CRON_MARK}{name}")
        self.exec(["crontab", "-"], input="\n".join(lines) + "\n")

        return f"Task '{name}' scheduled ({schedule})"

    def task_delete(self, name: str) -> str:
        name = safe_name(name)
        lines = self._crontab()
        kept = [l for l in lines if not l.endswith(f"{CRON_MARK}{name}")]

        if len(kept) == len(lines):
            raise OSControlError(f"No task named '{name}'")

        self.exec(["crontab", "-"], input="\n".join(kept) + ("\n" if kept else ""))

        return f"Task '{name}' deleted"

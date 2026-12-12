"""Linux: gsettings, nmcli, bluetoothctl, pactl, brightnessctl, wmctrl,
xdotool, systemctl, cron."""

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

DESKTOP = "org.gnome.desktop.interface"
BACKGROUND = "org.gnome.desktop.background"
PROFILE_MARK = "# riya-env"
CRON_MARK = "# riya:"


def split_terse(line: str) -> list[str]:
    """nmcli -t escapes ':' inside values as '\\:'."""

    parts = re.split(r"(?<!\\):", line)

    return [part.replace("\\:", ":") for part in parts]


def ensure_session_env(environ=None, exists=os.path.exists, uid=None) -> None:
    """Background jobs (cron, daemons, SSH) often lack the desktop session's
    variables, so pactl/gsettings cannot find the audio and settings buses."""

    environ = os.environ if environ is None else environ
    uid = os.getuid() if uid is None and hasattr(os, "getuid") else uid

    if uid is None:
        return

    runtime = f"/run/user/{uid}"

    if "XDG_RUNTIME_DIR" not in environ and exists(runtime):
        environ["XDG_RUNTIME_DIR"] = runtime

    bus = f"{runtime}/bus"

    if "DBUS_SESSION_BUS_ADDRESS" not in environ and exists(bus):
        environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"


class LinuxBackend(OSBackend):
    name = "linux"

    def _priv(self, cmd: list[str]) -> list[str]:
        geteuid = getattr(os, "geteuid", None)

        if (geteuid and geteuid() == 0) or not self.which("sudo"):
            return cmd

        return ["sudo", "-n", *cmd]

    # -- audio / display -------------------------------------------------

    def volume_get(self) -> dict:
        self.need("pactl", "Install pulseaudio-utils (works with PipeWire too).")
        out = self.exec(["pactl", "get-sink-volume", "@DEFAULT_SINK@"])
        match = re.search(r"(\d+)%", out)

        if not match:
            raise OSControlError(f"Could not read volume from: {out.strip()[:100]}")

        muted = "yes" in self.exec(["pactl", "get-sink-mute", "@DEFAULT_SINK@"]).lower()

        return {"volume": int(match.group(1)), "muted": muted}

    def volume_set(self, level: int) -> dict:
        self.need("pactl", "Install pulseaudio-utils.")
        level = self.clamp(level)
        self.exec(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{level}%"])

        return {"volume": level}

    def mute_set(self, muted: bool) -> dict:
        self.need("pactl", "Install pulseaudio-utils.")
        self.exec(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1" if muted else "0"])

        return {"muted": bool(muted)}

    def brightness_get(self) -> dict:
        self.need("brightnessctl", "Install brightnessctl.")
        fields = self.exec(["brightnessctl", "-m"]).strip().split(",")

        if len(fields) < 4:
            raise OSControlError("brightnessctl gave no brightness (no backlight?)")

        return {"brightness": int(fields[3].rstrip("%"))}

    def brightness_set(self, level: int) -> dict:
        self.need("brightnessctl", "Install brightnessctl.")
        level = max(1, self.clamp(level))
        self.exec(["brightnessctl", "set", f"{level}%"])

        return {"brightness": level}

    def display_info(self) -> list:
        self.need("xrandr", "Install x11-xserver-utils.")
        out = self.exec(["xrandr", "--query"])
        displays = []

        for line in out.splitlines():
            match = re.match(r"(\S+) connected( primary)? ?(\d+x\d+\+\d+\+\d+)?", line)

            if match:
                displays.append(
                    {
                        "name": match.group(1),
                        "primary": bool(match.group(2)),
                        "geometry": match.group(3),
                    }
                )

        return displays

    # -- wifi / bluetooth ------------------------------------------------

    def wifi_status(self) -> dict:
        self.need("nmcli", "Install NetworkManager.")

        return {"enabled": self.exec(["nmcli", "radio", "wifi"]).strip() == "enabled"}

    def wifi_set(self, enabled: bool) -> dict:
        self.need("nmcli", "Install NetworkManager.")
        self.exec(["nmcli", "radio", "wifi", "on" if enabled else "off"])

        return {"enabled": bool(enabled)}

    def wifi_list(self) -> list:
        self.need("nmcli", "Install NetworkManager.")
        out = self.exec(
            ["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "dev", "wifi", "list"],
            timeout=45,
        )
        networks = []

        for line in out.splitlines():
            parts = split_terse(line)

            if len(parts) < 4 or not parts[1]:
                continue

            networks.append(
                {
                    "ssid": parts[1],
                    "signal": int(parts[2]) if parts[2].isdigit() else None,
                    "security": parts[3] or "open",
                    "connected": parts[0] == "*",
                }
            )

        return networks

    def wifi_connect(self, ssid: str, password: str | None = None) -> str:
        self.need("nmcli", "Install NetworkManager.")
        cmd = ["nmcli", "dev", "wifi", "connect", ssid]

        if password:
            cmd += ["password", password]

        self.exec(cmd, timeout=60)

        return f"Connected to {ssid}"

    def bluetooth_status(self) -> dict:
        self.need("bluetoothctl", "Install bluez.")
        out = self.exec(["bluetoothctl", "show"])

        return {"enabled": bool(re.search(r"Powered:\s*yes", out))}

    def bluetooth_set(self, enabled: bool) -> dict:
        self.need("bluetoothctl", "Install bluez.")
        self.exec(["bluetoothctl", "power", "on" if enabled else "off"])

        return {"enabled": bool(enabled)}

    def bluetooth_list(self) -> list:
        self.need("bluetoothctl", "Install bluez.")
        out = self.exec(["bluetoothctl", "devices"])
        devices = []

        for line in out.splitlines():
            match = re.match(r"Device\s+([0-9A-Fa-f:]{17})\s+(.*)", line.strip())

            if match:
                devices.append({"address": match.group(1), "name": match.group(2)})

        return devices

    def bluetooth_connect(self, device: str) -> str:
        address = device

        if not re.fullmatch(r"[0-9A-Fa-f:]{17}", device):
            matches = [
                item
                for item in self.bluetooth_list()
                if device.lower() in item["name"].lower()
            ]

            if not matches:
                raise OSControlError(f"No paired Bluetooth device matches '{device}'.")

            address = matches[0]["address"]

        self.exec(["bluetoothctl", "connect", address], timeout=30)

        return f"Connected to {address}"

    # -- power / theme ---------------------------------------------------

    def power(self, action: str) -> str:
        commands = {
            "lock": ["loginctl", "lock-session"],
            "sleep": ["systemctl", "suspend"],
            "hibernate": ["systemctl", "hibernate"],
            "restart": ["systemctl", "reboot"],
            "shutdown": ["systemctl", "poweroff"],
        }

        if action not in POWER_ACTIONS:
            raise OSControlError(f"Unknown power action '{action}'")

        self.exec(commands[action])

        return f"{action} requested"

    def theme_get(self) -> dict:
        self.need("gsettings", "Needs a GNOME-based desktop.")
        out = self.exec(["gsettings", "get", DESKTOP, "color-scheme"]).strip().strip("'")

        return {"mode": "dark" if "dark" in out else "light"}

    def theme_set(self, mode: str) -> dict:
        self.need("gsettings", "Needs a GNOME-based desktop.")

        if mode not in ("dark", "light"):
            raise OSControlError("mode must be 'dark' or 'light'")

        self.exec(
            ["gsettings", "set", DESKTOP, "color-scheme",
             "prefer-dark" if mode == "dark" else "default"]
        )
        self.exec(
            ["gsettings", "set", DESKTOP, "gtk-theme",
             "Adwaita-dark" if mode == "dark" else "Adwaita"]
        )

        return {"mode": mode}

    def wallpaper_set(self, path: str) -> str:
        self.need("gsettings", "Needs a GNOME-based desktop.")
        uri = "file://" + os.path.abspath(path)

        for key in ("picture-uri", "picture-uri-dark"):
            self.exec(["gsettings", "set", BACKGROUND, key, uri])

        return f"Wallpaper set to {path}"

    def gsettings_get(self, schema: str, key: str) -> str:
        self.need("gsettings", "Needs a GNOME-based desktop.")

        return self.exec(["gsettings", "get", schema, key]).strip()

    def gsettings_set(self, schema: str, key: str, value: str) -> str:
        self.need("gsettings", "Needs a GNOME-based desktop.")
        self.exec(["gsettings", "set", schema, key, value])

        return f"{schema} {key} = {value}"

    # -- windows ---------------------------------------------------------

    def window_list(self) -> list:
        self.need("wmctrl", "Install wmctrl (X11 only).")
        out = self.exec(["wmctrl", "-lG"])
        windows = []

        for line in out.splitlines():
            parts = line.split(None, 7)

            if len(parts) >= 7:
                windows.append(
                    {
                        "id": parts[0],
                        "x": int(parts[2]),
                        "y": int(parts[3]),
                        "width": int(parts[4]),
                        "height": int(parts[5]),
                        "title": parts[7] if len(parts) > 7 else "",
                    }
                )

        return windows

    def window_focus(self, title: str) -> str:
        self.need("wmctrl", "Install wmctrl (X11 only).")
        self.exec(["wmctrl", "-a", title])

        return f"Focused '{title}'"

    def window_move(self, title, x, y, width=None, height=None) -> str:
        self.need("wmctrl", "Install wmctrl (X11 only).")
        geometry = f"0,{int(x)},{int(y)},{int(width) if width else -1},{int(height) if height else -1}"
        self.exec(["wmctrl", "-r", title, "-e", geometry])

        return f"Moved '{title}'"

    def window_minimize(self, title: str) -> str:
        if self.which("xdotool"):
            ids = self.exec(["xdotool", "search", "--name", title]).split()

            if not ids:
                raise OSControlError(f"No window matches '{title}'")

            self.exec(["xdotool", "windowminimize", ids[0]])

        else:
            self.need("wmctrl", "Install xdotool or wmctrl.")
            self.exec(["wmctrl", "-r", title, "-b", "add,hidden"])

        return f"Minimized '{title}'"

    def window_close(self, title: str) -> str:
        self.need("wmctrl", "Install wmctrl (X11 only).")
        self.exec(["wmctrl", "-c", title])

        return f"Asked '{title}' to close"

    # -- startup / services / env ---------------------------------------

    @property
    def _autostart(self):
        return self.home / ".config" / "autostart"

    def startup_list(self) -> list:
        entries = []

        if not self._autostart.is_dir():
            return entries

        for path in sorted(self._autostart.glob("*.desktop")):
            text = path.read_text(encoding="utf-8", errors="replace")
            name = re.search(r"^Name=(.*)$", text, re.M)
            exec_ = re.search(r"^Exec=(.*)$", text, re.M)
            entries.append(
                {
                    "name": path.stem,
                    "title": name.group(1) if name else path.stem,
                    "command": exec_.group(1) if exec_ else "",
                }
            )

        return entries

    def startup_add(self, name: str, command: str) -> str:
        name = safe_name(name)
        self._autostart.mkdir(parents=True, exist_ok=True)
        (self._autostart / f"{name}.desktop").write_text(
            "[Desktop Entry]\nType=Application\n"
            f"Name={name}\nExec={command}\nX-GNOME-Autostart-enabled=true\n",
            encoding="utf-8",
        )

        return f"'{name}' will start at login"

    def startup_remove(self, name: str) -> str:
        path = self._autostart / f"{safe_name(name)}.desktop"

        if not path.exists():
            raise OSControlError(f"No startup entry named '{name}'")

        path.unlink()

        return f"Removed '{name}' from startup"

    def service_list(self, scope: str = "system") -> list:
        self.need("systemctl")
        cmd = ["systemctl"] + (["--user"] if scope == "user" else [])
        out = self.exec(
            cmd + ["list-units", "--type=service", "--all", "--no-pager", "--plain", "--no-legend"]
        )
        services = []

        for line in out.splitlines():
            parts = line.split(None, 4)

            if len(parts) >= 4:
                services.append(
                    {
                        "name": parts[0],
                        "load": parts[1],
                        "active": parts[2],
                        "sub": parts[3],
                        "description": parts[4] if len(parts) > 4 else "",
                    }
                )

        return services

    def service_control(self, name: str, action: str, scope: str = "system") -> str:
        if action not in ("start", "stop", "restart"):
            raise OSControlError("action must be start, stop or restart")

        self.need("systemctl")

        if scope == "user":
            cmd = ["systemctl", "--user", action, name]

        else:
            cmd = self._priv(["systemctl", action, name])

        self.exec(cmd, timeout=60)

        return f"{action} {name}: done"

    def _profile(self):
        return self.home / ".profile"

    def _profile_lines(self) -> list[str]:
        path = self._profile()

        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def env_get(self, name: str) -> dict:
        value = os.environ.get(name)

        if value is None:
            for line in self._profile_lines():
                if line.startswith(f"export {name}=") and PROFILE_MARK in line:
                    value = shlex.split(line.split("=", 1)[1].split(PROFILE_MARK)[0])[0]

        return {"name": name, "value": value}

    def env_set(self, name: str, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise OSControlError(f"Bad variable name '{name}'")

        lines = [l for l in self._profile_lines() if not l.startswith(f"export {name}=")]
        lines.append(f"export {name}={shlex.quote(value)} {PROFILE_MARK}")
        self._profile().write_text("\n".join(lines) + "\n", encoding="utf-8")

        return f"{name} saved to ~/.profile (new sessions will see it)"

    def env_unset(self, name: str) -> str:
        lines = [l for l in self._profile_lines() if not l.startswith(f"export {name}=")]
        self._profile().write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

        return f"{name} removed from ~/.profile"

    # -- packages --------------------------------------------------------

    def package_manager(self) -> str:
        for candidate in ("apt-get", "dnf", "brew"):
            if self.which(candidate):
                return candidate

        raise Unsupported("No supported package manager (apt, dnf, brew) found.")

    def package_list(self, query: str | None = None) -> list:
        manager = self.package_manager()

        if manager == "apt-get":
            out = self.exec(["dpkg-query", "-W", "-f=${Package} ${Version}\n"])

        elif manager == "dnf":
            out = self.exec(["dnf", "list", "installed", "--quiet"], timeout=120)

        else:
            out = self.exec(["brew", "list", "--versions"], timeout=120)

        rows = []

        for line in out.splitlines():
            parts = line.split()

            if len(parts) >= 2 and (not query or query.lower() in parts[0].lower()):
                rows.append({"name": parts[0], "version": parts[1]})

        return rows[:200]

    def package_install(self, name: str) -> str:
        manager = self.package_manager()
        cmd = {
            "apt-get": self._priv(["apt-get", "install", "-y", name]),
            "dnf": self._priv(["dnf", "install", "-y", name]),
            "brew": ["brew", "install", name],
        }[manager]
        self.exec(cmd, timeout=900)

        return f"Installed {name}"

    def package_uninstall(self, name: str) -> str:
        manager = self.package_manager()
        cmd = {
            "apt-get": self._priv(["apt-get", "remove", "-y", name]),
            "dnf": self._priv(["dnf", "remove", "-y", name]),
            "brew": ["brew", "uninstall", name],
        }[manager]
        self.exec(cmd, timeout=900)

        return f"Uninstalled {name}"

    # -- clipboard / notify / screenshot -----------------------------------

    def _clipboard_cmds(self):
        if os.environ.get("WAYLAND_DISPLAY") and self.which("wl-paste"):
            return ["wl-paste", "--no-newline"], ["wl-copy"]

        if self.which("xclip"):
            return ["xclip", "-selection", "clipboard", "-o"], ["xclip", "-selection", "clipboard", "-i"]

        if self.which("xsel"):
            return ["xsel", "--clipboard", "--output"], ["xsel", "--clipboard", "--input"]

        raise Unsupported("Install xclip, xsel or wl-clipboard for clipboard access.")

    def clipboard_get(self) -> str:
        return self.exec(self._clipboard_cmds()[0])

    def clipboard_set(self, text: str) -> str:
        self.exec(self._clipboard_cmds()[1], input=text)

        return f"Copied {len(text)} characters"

    def notify(self, title: str, message: str) -> str:
        self.need("notify-send", "Install libnotify-bin.")
        self.exec(["notify-send", title, message])

        return "Notification sent"

    def screenshot(self, path: str) -> str:
        for tool, cmd in (
            ("gnome-screenshot", ["gnome-screenshot", "-f", path]),
            ("grim", ["grim", path]),
            ("scrot", ["scrot", "-o", path]),
            ("import", ["import", "-window", "root", path]),
        ):
            if self.which(tool):
                self.exec(cmd, timeout=30)

                return path

        return super().screenshot(path)

    def media(self, action: str) -> str:
        from riya.osctl.base import MEDIA_ACTIONS

        if action not in MEDIA_ACTIONS:
            raise OSControlError(f"action must be one of {', '.join(MEDIA_ACTIONS)}")

        verbs = {"play": "play", "pause": "pause", "play_pause": "play-pause", "next": "next", "previous": "previous", "stop": "stop"}

        if self.which("playerctl"):
            self.exec(["playerctl", verbs[action]])

            return action

        # No playerctl: talk MPRIS (what media players and browsers speak on the session bus) directly.
        self.need("gdbus", "Install playerctl for media keys.")
        names = re.findall(r"org\.mpris\.MediaPlayer2\.[\w.-]+", self.exec(
            ["gdbus", "call", "--session", "--dest", "org.freedesktop.DBus", "--object-path", "/org/freedesktop/DBus",
             "--method", "org.freedesktop.DBus.ListNames"]))

        if not names:
            raise OSControlError("No media player is running.")

        method = {"play": "Play", "pause": "Pause", "play_pause": "PlayPause", "next": "Next", "previous": "Previous", "stop": "Stop"}[action]
        self.exec(["gdbus", "call", "--session", "--dest", names[0], "--object-path", "/org/mpris/MediaPlayer2",
                   "--method", f"org.mpris.MediaPlayer2.Player.{method}"])

        return action

    # -- scheduled tasks (cron) -----------------------------------------

    def _crontab(self) -> list[str]:
        self.need("crontab", "Install cron.")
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

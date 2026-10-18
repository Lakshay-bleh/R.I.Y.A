"""Laptop control: screen, input, clipboard, audio, display, windows, power, shell.

Every OS call goes through run(), have() and current_os() so the platform
logic can be tested without a desktop. Backends are the native tool for each
OS (pactl, osascript, PowerShell, ...); pyautogui is used for input and as a
screenshot fallback.
"""

from __future__ import annotations

import base64
import datetime
import json
import os
import platform
import re
import shutil
import socket
import struct
import subprocess
import time
from pathlib import Path

from riya.tools.builtin.helpers import enum, i, make_tool, n, props, s

# ----------------------------------------------------------------------
# platform seam
# ----------------------------------------------------------------------


def current_os() -> str:
    return {"Linux": "linux", "Darwin": "mac", "Windows": "windows"}.get(
        platform.system(), platform.system().lower()
    )


def have(command: str) -> bool:
    return shutil.which(command) is not None


def run(args, timeout: float = 15, stdin: str | None = None, env: dict | None = None,
        quiet: bool = False):
    """Run a program. `quiet` discards its output instead of capturing it.

    Clipboard writers (xclip, wl-copy) fork into the background to keep owning
    the selection; they inherit captured pipes and would make us wait on them
    until the timeout.
    """

    merged = {**os.environ, **env} if env else None
    sink = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL} if quiet else {
        "capture_output": True
    }

    return subprocess.run(
        args,
        text=True,
        timeout=timeout,
        input=stdin,
        env=merged,
        **sink,
    )


def run_ok(args, **kwargs) -> str:
    try:
        done = run(args, **kwargs)
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"{args[0]} did not respond within {kwargs.get('timeout', 15)}s "
            "(its service may not be running, or there is no matching hardware)."
        )
    except FileNotFoundError:
        raise RuntimeError(f"{args[0]} is not installed.")

    if done.returncode != 0:
        raise RuntimeError(
            (done.stderr or done.stdout or f"{args[0]} failed").strip()
        )

    return done.stdout


def powershell(script: str, **kwargs) -> str:
    shell = "pwsh" if have("pwsh") else "powershell"

    return run_ok([shell, "-NoProfile", "-NonInteractive", "-Command", script], **kwargs)


def _unsupported(what: str):
    raise RuntimeError(
        f"{what} is not supported on {current_os()} "
        "(or the needed system tool is not installed)."
    )


# ----------------------------------------------------------------------
# pyautogui (lazy: importing it fails on a machine with no display)
# ----------------------------------------------------------------------

_state = {"scale": 1.0}


def _gui():
    try:
        import pyautogui
    except (Exception, SystemExit) as error:
        # pyautogui's MouseInfo helper calls sys.exit() when tkinter is
        # missing; that must not take the whole assistant down with it.
        raise RuntimeError(
            "Screen and input control need pyautogui and a graphical session "
            f"({error})."
        )

    pyautogui.FAILSAFE = True  # slam the mouse into a corner to abort
    pyautogui.PAUSE = 0.05

    return pyautogui


def _to_screen(x: float, y: float) -> tuple[int, int]:
    """Screenshots may be downscaled; clicks are given in screenshot space."""

    scale = _state["scale"]

    return int(round(x * scale)), int(round(y * scale))


# ----------------------------------------------------------------------
# screen
# ----------------------------------------------------------------------


def _png_size(data: bytes) -> tuple[int, int]:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return 0, 0

    return struct.unpack(">II", data[16:24])


def _screens_dir() -> Path:
    from riya.jarvis.settings import jarvis_dir

    path = jarvis_dir() / "screens"
    path.mkdir(parents=True, exist_ok=True)

    return path


def _grab(path: Path) -> None:
    try:
        _gui().screenshot(str(path))
        return
    except Exception as gui_error:
        error = gui_error

    system = current_os()
    commands = []

    if system == "linux":
        commands = [
            ["grim", str(path)],
            ["gnome-screenshot", "-f", str(path)],
            ["scrot", "-o", str(path)],
            ["import", "-window", "root", str(path)],
        ]
    elif system == "mac":
        commands = [["screencapture", "-x", str(path)]]

    for command in commands:
        if have(command[0]):
            run_ok(command, timeout=20)
            return

    raise RuntimeError(f"Could not capture the screen: {error}")


def screen_capture(max_side: int = 1568, question: str = "") -> dict:
    # `question` is read by the agent: a text-only brain's vision model uses it
    # to focus its description.
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = _screens_dir() / f"screen-{stamp}.png"

    _grab(path)

    # Keep only the latest few; screenshots pile up fast.
    for old in sorted(path.parent.glob("screen-*.png"))[:-20]:
        old.unlink(missing_ok=True)

    width, height = _png_size(path.read_bytes())
    shot_width, shot_height = width, height

    try:
        from PIL import Image

        with Image.open(path) as image:
            width, height = image.size
            longest = max(width, height)

            if longest > max_side:
                ratio = max_side / longest
                shot_width, shot_height = int(width * ratio), int(height * ratio)
                image.resize((shot_width, shot_height)).save(path)
    except ImportError:
        pass

    try:
        screen_width = _gui().size()[0]
    except Exception:
        screen_width = width

    _state["scale"] = screen_width / shot_width if shot_width else 1.0

    return {
        "path": str(path),
        "width": shot_width,
        "height": shot_height,
        "note": "Coordinates for input.click refer to this image.",
        "_image": base64.standard_b64encode(path.read_bytes()).decode("ascii"),
    }


# ----------------------------------------------------------------------
# input
# ----------------------------------------------------------------------


def input_click(x: float, y: float, button: str = "left", clicks: int = 1) -> dict:
    sx, sy = _to_screen(x, y)
    _gui().click(sx, sy, button=button, clicks=int(clicks))

    return {"clicked": [sx, sy], "button": button, "clicks": clicks}


def input_move(x: float, y: float) -> dict:
    sx, sy = _to_screen(x, y)
    _gui().moveTo(sx, sy, duration=0.2)

    return {"moved_to": [sx, sy]}


def input_scroll(amount: int) -> dict:
    _gui().scroll(int(amount))

    return {"scrolled": amount}


def input_key(keys: str) -> dict:
    parts = [p.strip().lower() for p in keys.split("+") if p.strip()]

    if not parts:
        raise ValueError("keys cannot be empty")

    gui = _gui()

    if len(parts) == 1:
        gui.press(parts[0])
    else:
        gui.hotkey(*parts)

    return {"pressed": "+".join(parts)}


def input_type(text: str) -> dict:
    if text.isascii():
        _gui().write(text, interval=0.01)
    else:
        # pyautogui cannot type non-ASCII; paste it instead.
        clipboard_set(text)
        input_key("command+v" if current_os() == "mac" else "ctrl+v")

    return {"typed_chars": len(text)}


# ----------------------------------------------------------------------
# clipboard
# ----------------------------------------------------------------------


def clipboard_get() -> str:
    system = current_os()

    if system == "mac":
        return run_ok(["pbpaste"])

    if system == "windows":
        return powershell("Get-Clipboard -Raw")

    if os.environ.get("WAYLAND_DISPLAY") and have("wl-paste"):
        return run_ok(["wl-paste", "--no-newline"])

    if have("xclip"):
        return run_ok(["xclip", "-selection", "clipboard", "-o"])

    if have("xsel"):
        return run_ok(["xsel", "--clipboard", "--output"])

    _unsupported("Reading the clipboard")


def clipboard_set(text: str) -> dict:
    system = current_os()

    if system == "mac":
        run_ok(["pbcopy"], stdin=text, quiet=True)
    elif system == "windows":
        powershell("$input | Set-Clipboard", stdin=text)
    elif os.environ.get("WAYLAND_DISPLAY") and have("wl-copy"):
        run_ok(["wl-copy"], stdin=text, quiet=True)
    elif have("xclip"):
        run_ok(["xclip", "-selection", "clipboard"], stdin=text, quiet=True)
    elif have("xsel"):
        run_ok(["xsel", "--clipboard", "--input"], stdin=text, quiet=True)
    else:
        _unsupported("Writing the clipboard")

    return {"copied_chars": len(text)}


# ----------------------------------------------------------------------
# audio
# ----------------------------------------------------------------------


def _volume_read() -> int:
    system = current_os()

    if system == "linux":
        if have("pactl"):
            out = run_ok(["pactl", "get-sink-volume", "@DEFAULT_SINK@"])
        elif have("amixer"):
            out = run_ok(["amixer", "sget", "Master"])
        else:
            _unsupported("Reading the volume")

        match = re.search(r"(\d+)%", out)

        if match:
            return int(match.group(1))

        raise RuntimeError(f"Could not read the volume from: {out.strip()}")

    if system == "mac":
        return int(run_ok(["osascript", "-e", "output volume of (get volume settings)"]).strip())

    _unsupported("Reading the volume")


def _volume_write(level: int) -> None:
    level = max(0, min(100, int(level)))
    system = current_os()

    if system == "linux":
        if have("pactl"):
            run_ok(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{level}%"])
        elif have("amixer"):
            run_ok(["amixer", "sset", "Master", f"{level}%"])
        else:
            _unsupported("Setting the volume")
    elif system == "mac":
        run_ok(["osascript", "-e", f"set volume output volume {level}"])
    elif system == "windows":
        # No scriptable volume API without extra packages. Each media key
        # press moves the volume by 2%.
        gui = _gui()
        gui.press("volumedown", presses=50)
        gui.press("volumeup", presses=level // 2)
    else:
        _unsupported("Setting the volume")


def _mute(state: str) -> None:
    system = current_os()

    if system == "linux" and have("pactl"):
        flag = {"mute": "1", "unmute": "0"}[state]
        run_ok(["pactl", "set-sink-mute", "@DEFAULT_SINK@", flag])
    elif system == "linux" and have("amixer"):
        run_ok(["amixer", "sset", "Master", state])
    elif system == "mac":
        run_ok(["osascript", "-e", f"set volume output muted {str(state == 'mute').lower()}"])
    elif system == "windows":
        _gui().press("volumemute")
    else:
        _unsupported("Muting")


def audio_volume(action: str, level: int | None = None) -> dict:
    if action == "get":
        return {"volume": _volume_read()}

    if action == "set":
        if level is None:
            raise ValueError("level is required for 'set'")

        _volume_write(level)

        return {"volume": max(0, min(100, int(level)))}

    if action in ("up", "down"):
        step = int(level) if level is not None else 10

        if current_os() == "windows":
            _gui().press("volumeup" if action == "up" else "volumedown", presses=max(1, step // 2))

            return {"adjusted": action}

        target = _volume_read() + (step if action == "up" else -step)
        _volume_write(target)

        return {"volume": max(0, min(100, target))}

    if action in ("mute", "unmute"):
        _mute(action)

        return {"muted": action == "mute"}

    raise ValueError("action must be get, set, up, down, mute or unmute")


# ----------------------------------------------------------------------
# display
# ----------------------------------------------------------------------


def display_brightness(action: str, level: int | None = None) -> dict:
    system = current_os()

    def read() -> int:
        if system == "linux" and have("brightnessctl"):
            parts = run_ok(["brightnessctl", "-m"]).strip().split(",")

            return int(parts[3].rstrip("%"))

        if system == "windows":
            return int(powershell(
                "(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness).CurrentBrightness"
            ).strip())

        _unsupported("Reading the brightness")

    def write(value: int) -> None:
        value = max(1, min(100, int(value)))

        if system == "linux" and have("brightnessctl"):
            run_ok(["brightnessctl", "set", f"{value}%"])
        elif system == "linux" and have("xbacklight"):
            run_ok(["xbacklight", "-set", str(value)])
        elif system == "mac" and have("brightness"):
            run_ok(["brightness", str(value / 100)])
        elif system == "windows":
            powershell(
                "(Get-WmiObject -Namespace root/WMI -Class "
                f"WmiMonitorBrightnessMethods).WmiSetBrightness(1,{value})"
            )
        else:
            _unsupported("Setting the brightness")

    if action == "get":
        return {"brightness": read()}

    if action == "set":
        if level is None:
            raise ValueError("level is required for 'set'")

        write(level)

        return {"brightness": int(level)}

    if action in ("up", "down"):
        step = int(level) if level is not None else 10
        target = read() + (step if action == "up" else -step)
        write(target)

        return {"brightness": max(1, min(100, target))}

    raise ValueError("action must be get, set, up or down")


# ----------------------------------------------------------------------
# notifications
# ----------------------------------------------------------------------


def notify_send(title: str, message: str = "") -> dict:
    system = current_os()

    if system == "linux" and have("notify-send"):
        run_ok(["notify-send", title, message])
    elif system == "mac":
        # Arguments, not string interpolation: no quoting to get wrong.
        run_ok([
            "osascript",
            "-e", "on run argv",
            "-e", "display notification (item 2 of argv) with title (item 1 of argv)",
            "-e", "end run",
            title, message,
        ])
    elif system == "windows":
        powershell(
            "Add-Type -AssemblyName System.Windows.Forms;"
            "$n=New-Object System.Windows.Forms.NotifyIcon;"
            "$n.Icon=[System.Drawing.SystemIcons]::Information;$n.Visible=$true;"
            "$n.ShowBalloonTip(5000,$env:RIYA_TITLE,$env:RIYA_BODY,'Info');"
            "Start-Sleep 6;$n.Dispose()",
            timeout=30,
            env={"RIYA_TITLE": title, "RIYA_BODY": message},
        )
    else:
        _unsupported("Desktop notifications")

    return {"notified": title}


# ----------------------------------------------------------------------
# windows
# ----------------------------------------------------------------------


def window_list() -> list:
    system = current_os()

    if system == "linux" and have("wmctrl"):
        windows = []

        for line in run_ok(["wmctrl", "-l"]).splitlines():
            parts = line.split(None, 3)

            if len(parts) == 4:
                windows.append({"id": parts[0], "title": parts[3]})

        return windows

    if system == "mac":
        script = (
            'tell application "System Events" to get name of every process '
            "whose background only is false"
        )

        return [{"title": app.strip()} for app in run_ok(["osascript", "-e", script]).split(",")]

    if system == "windows":
        out = powershell(
            "Get-Process | Where-Object {$_.MainWindowTitle} | "
            "Select-Object Id,ProcessName,MainWindowTitle | ConvertTo-Json"
        ).strip()

        if not out:
            return []

        data = json.loads(out)

        return data if isinstance(data, list) else [data]

    _unsupported("Listing windows")


def window_focus(title: str) -> dict:
    system = current_os()

    if system == "linux" and have("wmctrl"):
        # wmctrl exits 1 with no message when nothing matches.
        if run(["wmctrl", "-a", title]).returncode != 0:
            titles = ", ".join(w["title"] for w in window_list()) or "none"
            raise RuntimeError(f"No window matches '{title}'. Open windows: {titles}")
    elif system == "linux" and have("xdotool"):
        run_ok(["xdotool", "search", "--name", title, "windowactivate"])
    elif system == "mac":
        run_ok([
            "osascript",
            "-e", "on run argv",
            "-e", "tell application (item 1 of argv) to activate",
            "-e", "end run",
            title,
        ])
    elif system == "windows":
        powershell(
            "(New-Object -ComObject WScript.Shell).AppActivate($env:RIYA_TITLE)",
            env={"RIYA_TITLE": title},
        )
    else:
        _unsupported("Focusing windows")

    return {"focused": title}


def window_manage(title: str, action: str, x: int = 0, y: int = 0, width: int = 800, height: int = 600) -> dict:
    """maximize | minimize | restore | fullscreen | move_resize"""

    system = current_os()

    if action not in ("maximize", "minimize", "restore", "fullscreen", "move_resize"):
        raise ValueError("action must be maximize, minimize, restore, fullscreen or move_resize")

    if system == "linux" and have("wmctrl"):
        flags = {"maximize": "add,maximized_vert,maximized_horz", "restore": "remove,maximized_vert,maximized_horz",
                 "fullscreen": "toggle,fullscreen"}

        if action in flags:
            command = ["wmctrl", "-r", title, "-b", flags[action]]
        elif action == "move_resize":
            command = ["wmctrl", "-r", title, "-e", f"0,{int(x)},{int(y)},{int(width)},{int(height)}"]
        elif have("xdotool"):
            command = ["xdotool", "search", "--name", title, "windowminimize"]
        else:
            _unsupported("Minimising")

        if run(command).returncode != 0:
            raise RuntimeError(f"No window matches '{title}'. Use window.list.")
    elif system == "mac":
        script = {
            "minimize": 'tell application "System Events" to set value of attribute "AXMinimized" of window 1 of process (item 1 of argv) to true',
            "restore": 'tell application "System Events" to set value of attribute "AXMinimized" of window 1 of process (item 1 of argv) to false',
            "fullscreen": 'tell application "System Events" to tell process (item 1 of argv) to keystroke "f" using {control down, command down}',
            "maximize": 'tell application "System Events" to tell process (item 1 of argv) to set position of window 1 to {0, 25}',
            "move_resize": f'tell application "System Events" to tell process (item 1 of argv) to set {{position, size}} of window 1 to {{{{{int(x)}, {int(y)}}}, {{{int(width)}, {int(height)}}}}}',
        }[action]
        run_ok(["osascript", "-e", "on run argv", "-e", script, "-e", "end run", title])
    elif system == "windows":
        code = {"maximize": 3, "minimize": 6, "restore": 9, "fullscreen": 3}.get(action)
        move = f"[W]::MoveWindow($h,{int(x)},{int(y)},{int(width)},{int(height)},$true)" if action == "move_resize" \
            else f"[W]::ShowWindow($h,{code})"
        powershell(
            "Add-Type 'using System;using System.Runtime.InteropServices;public class W{"
            "[DllImport(\"user32.dll\")]public static extern bool ShowWindow(IntPtr h,int c);"
            "[DllImport(\"user32.dll\")]public static extern bool MoveWindow(IntPtr h,int x,int y,int w,int ht,bool r);}';"
            "$p=Get-Process|Where-Object{$_.MainWindowTitle -like \"*$($env:RIYA_TITLE)*\"}|Select-Object -First 1;"
            "if(-not $p){throw 'No window matches'};$h=$p.MainWindowHandle;" + move,
            env={"RIYA_TITLE": title},
        )
    else:
        _unsupported("Managing windows")

    return {"window": title, "did": action}


def window_close(title: str) -> dict:
    system = current_os()

    if system == "linux" and have("wmctrl"):
        if run(["wmctrl", "-c", title]).returncode != 0:
            raise RuntimeError(f"No window matches '{title}'. Use window.list.")
    elif system == "mac":
        run_ok(["osascript", "-e", "on run argv", "-e",
                'tell application "System Events" to click (button 1 of window 1 of process (item 1 of argv))',
                "-e", "end run", title])
    elif system == "windows":
        powershell("Get-Process|Where-Object{$_.MainWindowTitle -like \"*$($env:RIYA_TITLE)*\"}|ForEach-Object{$_.CloseMainWindow()|Out-Null}",
                   env={"RIYA_TITLE": title})
    else:
        _unsupported("Closing windows")

    return {"closed": title}


# ----------------------------------------------------------------------
# media keys
# ----------------------------------------------------------------------

_PLAYERCTL = {
    "play_pause": "play-pause",
    "next": "next",
    "previous": "previous",
    "stop": "stop",
}
_MEDIA_KEYS = {
    "play_pause": "playpause",
    "next": "nexttrack",
    "previous": "prevtrack",
    "stop": "stop",
}


def media_control(action: str) -> dict:
    if action not in _PLAYERCTL:
        raise ValueError("action must be play_pause, next, previous or stop")

    if current_os() == "linux" and have("playerctl"):
        run_ok(["playerctl", _PLAYERCTL[action]])
    else:
        _gui().press(_MEDIA_KEYS[action])

    return {"media": action}


# ----------------------------------------------------------------------
# power
# ----------------------------------------------------------------------


def power_lock() -> dict:
    system = current_os()

    if system == "linux":
        for command in (
            ["loginctl", "lock-session"],
            ["xdg-screensaver", "lock"],
            ["gnome-screensaver-command", "-l"],
        ):
            if have(command[0]):
                run_ok(command)
                return {"locked": True}

        _unsupported("Locking the screen")
    elif system == "mac":
        run_ok(["pmset", "displaysleepnow"])
    elif system == "windows":
        run_ok(["rundll32.exe", "user32.dll,LockWorkStation"])
    else:
        _unsupported("Locking the screen")

    return {"locked": True}


_POWER = {
    "sleep": {
        "linux": ["systemctl", "suspend"],
        "mac": ["pmset", "sleepnow"],
        "windows": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
    },
    "shutdown": {
        "linux": ["systemctl", "poweroff"],
        "mac": ["osascript", "-e", 'tell app "System Events" to shut down'],
        "windows": ["shutdown", "/s", "/t", "5"],
    },
    "restart": {
        "linux": ["systemctl", "reboot"],
        "mac": ["osascript", "-e", 'tell app "System Events" to restart'],
        "windows": ["shutdown", "/r", "/t", "5"],
    },
}


def _power(action: str) -> dict:
    command = _POWER[action].get(current_os())

    if command is None:
        _unsupported(f"Power action '{action}'")

    run_ok(command)

    return {action: True}


# ----------------------------------------------------------------------
# shell
# ----------------------------------------------------------------------

# Defense in depth: refused even when the user has approved shell.run or
# runs in autonomous mode.
CATASTROPHIC = [
    r"\brm\s+(-[a-z]*\s+)*-[a-z]*[rf][a-z]*\s+(--no-preserve-root\s+)?(/|~|\$HOME|/\*)(\s|$)",
    r"\bmkfs(\.\w+)?\b",
    r"\bdd\b[^|;]*\bof=/dev/(sd|nvme|hd|disk|mmcblk)",
    r">\s*/dev/(sd|nvme|hd|disk|mmcblk)",
    r":\(\)\s*\{\s*:\|:&\s*\};:",
    r"\bformat\s+[a-z]:",
    r"\bdel\s+/[sfq]\b.*\b[a-z]:\\",
    r"\bchmod\s+(-R\s+)?[0-7]*777\s+/(\s|$)",
]


def is_catastrophic(command: str) -> bool:
    return any(re.search(pattern, command, re.I) for pattern in CATASTROPHIC)


def _clip(text: str, limit: int = 8000) -> str:
    if len(text) <= limit:
        return text

    return text[: limit // 2] + f"\n... [{len(text) - limit} chars cut] ...\n" + text[-limit // 2:]


def shell_run(command: str, timeout: int = 60, cwd: str | None = None) -> dict:
    if not command.strip():
        raise ValueError("command cannot be empty")

    if is_catastrophic(command):
        raise PermissionError(
            "Refused: this command looks destructive to the whole system."
        )

    try:
        done = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=cwd or None,
        )
    except subprocess.TimeoutExpired:
        raise TimeoutError(f"Command timed out after {timeout}s")

    return {
        "returncode": done.returncode,
        "stdout": _clip(done.stdout),
        "stderr": _clip(done.stderr),
    }


# ----------------------------------------------------------------------
# status and time
# ----------------------------------------------------------------------


def system_status() -> dict:
    import psutil

    status = {
        "cpu_percent": psutil.cpu_percent(interval=0.3),
        "memory_percent": psutil.virtual_memory().percent,
        "disk_percent": psutil.disk_usage(os.path.abspath(os.sep)).percent,
        "uptime_hours": round((time.time() - psutil.boot_time()) / 3600, 1),
        "host": socket.gethostname(),
        "os": f"{platform.system()} {platform.release()}",
    }

    battery = getattr(psutil, "sensors_battery", lambda: None)()

    if battery is not None:
        status["battery_percent"] = round(battery.percent)
        status["plugged_in"] = battery.power_plugged

    temperatures = getattr(psutil, "sensors_temperatures", lambda: {})()
    readings = [r.current for group in temperatures.values() for r in group]

    if readings:
        status["hottest_temp_c"] = max(readings)

    top = []

    for process in psutil.process_iter(["name", "memory_percent"]):
        top.append((process.info.get("memory_percent") or 0, process.info.get("name")))

    status["top_memory"] = [name for _, name in sorted(top, reverse=True)[:5]]

    return status


def time_now() -> dict:
    now = datetime.datetime.now().astimezone()

    return {
        "iso": now.isoformat(timespec="seconds"),
        "weekday": now.strftime("%A"),
        "timezone": now.tzname(),
    }


# ----------------------------------------------------------------------
# registration
# ----------------------------------------------------------------------

def create_desktop_tools() -> list:
    T = make_tool
    consent = ("needs-consent",)

    return [
        T("time.now", "Get the current date, time and weekday.", time_now,
          risk="safe", category="system"),
        T("system.status",
          "Live machine health: CPU, memory, disk, battery, temperature, uptime, top processes.",
          system_status, risk="safe", category="system"),

        T("screen.capture",
          "Take a screenshot and look at it. Use this to see what is on the screen "
          "before clicking. It is analysed by a local vision model.",
          screen_capture,
          props(max_side=i("Longest side in pixels (default 1568)."),
                question=s("What you want to know about the screen, e.g. 'where is the Save button?'")),
          risk="low", category="screen", tags=consent, capabilities=("screen",)),

        T("input.click", "Click at a position in the latest screenshot's coordinates.",
          input_click,
          props(["x", "y"], x=n("X pixel in the screenshot."), y=n("Y pixel in the screenshot."),
                button=enum("Mouse button.", "left", "right", "middle"),
                clicks=i("1 for click, 2 for double-click.")),
          category="input", tags=consent, capabilities=("input",)),
        T("input.move", "Move the mouse pointer to a position in screenshot coordinates.",
          input_move, props(["x", "y"], x=n("X pixel."), y=n("Y pixel.")),
          category="input", tags=consent, capabilities=("input",)),
        T("input.scroll", "Scroll the active window. Positive is up, negative is down.",
          input_scroll, props(["amount"], amount=i("Scroll clicks.")),
          category="input", tags=consent, capabilities=("input",)),
        T("input.key", "Press a key or combination, e.g. 'enter', 'ctrl+c', 'alt+tab'.",
          input_key, props(["keys"], keys=s("Keys joined by +.")),
          category="input", tags=consent, capabilities=("input",)),
        T("input.type", "Type text into the focused window.",
          input_type, props(["text"], text=s("Text to type.")),
          category="input", tags=consent, capabilities=("input",)),

        T("clipboard.get", "Read the clipboard text.", clipboard_get,
          risk="low", category="clipboard", tags=consent, capabilities=("read",)),
        T("clipboard.set", "Put text on the clipboard.", clipboard_set,
          props(["text"], text=s("Text to copy.")), category="clipboard"),

        T("audio.volume", "Get, set, raise, lower, mute or unmute the system volume.",
          audio_volume,
          props(["action"], action=enum("What to do.", "get", "set", "up", "down", "mute", "unmute"),
                level=i("0-100 for set; the step size for up/down.")),
          category="audio"),
        T("display.brightness", "Get, set, raise or lower screen brightness.",
          display_brightness,
          props(["action"], action=enum("What to do.", "get", "set", "up", "down"),
                level=i("1-100 for set; the step size for up/down.")),
          category="display"),
        T("notify.send", "Show a desktop notification.", notify_send,
          props(["title"], title=s("Title."), message=s("Body text.")),
          category="notify"),

        T("window.list", "List open windows.", window_list, risk="safe", category="window"),
        T("window.focus", "Bring a window or application to the front by (part of) its title.",
          window_focus, props(["title"], title=s("Window title or application name.")),
          category="window"),
        T("window.manage", "Maximize, minimize, restore, fullscreen, or move/resize a window by (part of) its title.",
          window_manage,
          props(["title", "action"], title=s("Window title or application name."),
                action=enum("What to do.", "maximize", "minimize", "restore", "fullscreen", "move_resize"),
                x=i("Left, for move_resize."), y=i("Top."), width=i("Width."), height=i("Height.")),
          category="window"),
        T("window.close", "Close a window politely (the application may ask to save).", window_close,
          props(["title"], title=s("Window title or application name.")),
          risk="dangerous", category="window", capabilities=("kill",)),
        T("media.control", "Play/pause, skip or stop whatever media is playing.",
          media_control,
          props(["action"], action=enum("Action.", "play_pause", "next", "previous", "stop")),
          category="media"),

        T("power.lock", "Lock the screen.", power_lock, category="power"),
        T("power.sleep", "Put the computer to sleep.", lambda: _power("sleep"),
          risk="dangerous", category="power", tags=("always-confirm",), capabilities=("power",)),
        T("power.shutdown", "Shut the computer down.", lambda: _power("shutdown"),
          risk="dangerous", category="power", tags=("always-confirm",), capabilities=("power",)),
        T("power.restart", "Restart the computer.", lambda: _power("restart"),
          risk="dangerous", category="power", tags=("always-confirm",), capabilities=("power",)),

        T("shell.run",
          "Run a command line in the system shell and return its output. "
          "Use for anything the other tools do not cover.",
          shell_run,
          props(["command"], command=s("The command line."),
                timeout=i("Seconds before giving up (default 60)."),
                cwd=s("Working directory.")),
          risk="dangerous", category="shell", capabilities=("execute", "shell")),
    ]

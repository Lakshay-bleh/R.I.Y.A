"""Start the daemon at login.

Windows: a hidden launcher in the Startup folder (no admin rights needed)
Linux:   a systemd --user unit
macOS:   a LaunchAgent
"""

from __future__ import annotations

import os
import platform
import shlex
import sys
from pathlib import Path

from riya.osctl.base import OSControlError, run

TASK = "RIYA"
SERVICE = "riya.service"
LABEL = "com.riya.daemon"


def daemon_command() -> list[str]:
    """How to launch `riya daemon` from this install (source or binary)."""

    if getattr(sys, "frozen", False):
        return [sys.executable, "daemon"]

    return [sys.executable, "-m", "riya", "daemon"]


def _startup_dir(home: Path) -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else home / "AppData" / "Roaming"

    return base / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def paths(system: str, home: Path) -> Path:
    if system == "Windows":
        return _startup_dir(home) / "riya-daemon.vbs"

    if system == "Darwin":
        return home / "Library" / "LaunchAgents" / f"{LABEL}.plist"

    return home / ".config" / "systemd" / "user" / SERVICE


def render(system: str, command: list[str]) -> str:
    if system == "Windows":
        quoted = " ".join('""' + part + '""' for part in command)

        return (
            'Set shell = CreateObject("WScript.Shell")\n'
            f'shell.Run "{quoted}", 0, False\n'
        )

    if system == "Darwin":
        args = "".join(f"    <string>{part}</string>\n" for part in command)

        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0"><dict>\n'
            f"  <key>Label</key><string>{LABEL}</string>\n"
            f"  <key>ProgramArguments</key><array>\n{args}  </array>\n"
            "  <key>RunAtLoad</key><true/>\n  <key>KeepAlive</key><true/>\n"
            "</dict></plist>\n"
        )

    return (
        "[Unit]\nDescription=RIYA assistant daemon\n\n"
        f"[Service]\nExecStart={' '.join(shlex.quote(p) for p in command)}\nRestart=on-failure\n\n"
        "[Install]\nWantedBy=default.target\n"
    )


def enable(system: str | None = None, home: Path | None = None, runner=run, command=None) -> str:
    system = system or platform.system()
    home = Path(home) if home else Path.home()
    target = paths(system, home)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render(system, command or daemon_command()), encoding="utf-8")

    if system == "Linux":
        for step in (["systemctl", "--user", "daemon-reload"], ["systemctl", "--user", "enable", "--now", SERVICE]):
            result = runner(step)

            if not result.ok:
                raise OSControlError(f"{' '.join(step)} failed: {result.stderr.strip()[:200]}")

    elif system == "Darwin":
        runner(["launchctl", "unload", str(target)])
        result = runner(["launchctl", "load", "-w", str(target)])

        if not result.ok:
            raise OSControlError(f"launchctl load failed: {result.stderr.strip()[:200]}")

    return f"RIYA will start at login ({target})"


def disable(system: str | None = None, home: Path | None = None, runner=run) -> str:
    system = system or platform.system()
    home = Path(home) if home else Path.home()
    target = paths(system, home)

    if system == "Linux":
        runner(["systemctl", "--user", "disable", "--now", SERVICE])

    elif system == "Darwin":
        runner(["launchctl", "unload", str(target)])

    if target.exists():
        target.unlink()

        if system == "Linux":
            runner(["systemctl", "--user", "daemon-reload"])

        return "RIYA will no longer start at login"

    return "Autostart was not enabled"


def status(system: str | None = None, home: Path | None = None) -> bool:
    system = system or platform.system()

    return paths(system, Path(home) if home else Path.home()).exists()

"""Starts the popup window in whichever Python has a GUI toolkit."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from riya.paths import riya_home

VIEWS = Path(__file__).resolve().parent / "views"
SYSTEM_PYTHON = "/usr/bin/python3"
_GTK_PROBE = "import gi; gi.require_version('Gtk','3.0'); gi.require_version('Gdk','3.0'); from gi.repository import Gtk, Gdk"


def _works(python: str, code: str, run=subprocess.run) -> bool:
    try:
        return run([python, "-c", code], capture_output=True, timeout=15).returncode == 0

    except (OSError, subprocess.SubprocessError):
        return False


def view_command(system: str | None = None, run=subprocess.run, exists=os.path.exists) -> list[str] | None:
    """The command that opens the popup here, or None if no toolkit is available."""

    system = system or sys.platform

    if system.startswith("linux"):
        # GTK lives in the distribution's Python, not in a virtualenv.
        for python in (SYSTEM_PYTHON, "/usr/bin/python3.12", sys.executable):
            if exists(python) and _works(python, _GTK_PROBE, run):
                return [python, str(VIEWS / "gtk_view.py")]

    if _works(sys.executable, "import tkinter", run):
        return [sys.executable, str(VIEWS / "tk_view.py")]

    return None


def view_env(base: dict | None = None, system: str | None = None) -> dict:
    env = dict(os.environ if base is None else base)
    env["RIYA_HOME"] = str(riya_home())

    # On Wayland, ask GTK for X11 (XWayland) so the window can place itself and stay on top.
    if (system or sys.platform).startswith("linux") and env.get("DISPLAY"):
        env["GDK_BACKEND"] = "x11"

    return env


class ViewHost:
    """Keeps at most one popup window open."""

    def __init__(self, command=None, popen=subprocess.Popen, env=None, probe=view_command):
        self._command, self._popen, self._env, self._probe = command, popen, env, probe
        self.process = None
        self.error = ""

    def open(self, mode: str = "voice") -> bool:
        if self.process is not None and self.process.poll() is None:
            return True

        command = self._command or self._probe()

        if command is None:
            self.error = "No window toolkit found (GTK or Tk), so the popup cannot open."

            return False

        info = str(riya_home() / "daemon.json")

        try:
            self.process = self._popen([*command, "--info", info], env=view_env(self._env), stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)

            return True

        except OSError as error:
            self.error = str(error)

            return False

    def close(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()

        self.process = None

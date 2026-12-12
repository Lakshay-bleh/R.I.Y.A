"""Pieces shared by the popup windows. Standard library only: the windows run in
whichever Python has a GUI toolkit (the system Python on Linux), not in RIYA's."""

from __future__ import annotations

import json
import subprocess
import sys
import urllib.request

PALETTES = {
    "dark": {"bg": "#1f1f1f", "fg": "#f2efe9", "muted": "#a39e94", "accent": "#e9e4d8", "button": "#3a3a3a", "button_fg": "#f2efe9", "entry": "#2b2b2b"},
    "light": {"bg": "#fbfaf8", "fg": "#1c1c1c", "muted": "#777269", "accent": "#1c1c1c", "button": "#e9e5dc", "button_fg": "#1c1c1c", "entry": "#ffffff"},
}
WIDTH = 560
BOTTOM_MARGIN = 72


def system_is_dark(platform: str | None = None, run=subprocess.run) -> bool:
    """Follow the system theme (GNOME color-scheme, Windows apps theme, macOS appearance)."""

    platform = platform or sys.platform

    try:
        if platform.startswith("linux"):
            out = run(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"], capture_output=True, text=True, timeout=3).stdout

            return "dark" in out

        if platform == "darwin":
            out = run(["defaults", "read", "-g", "AppleInterfaceStyle"], capture_output=True, text=True, timeout=3).stdout

            return "dark" in out.lower()

        if platform == "win32":
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0

    except Exception:
        pass

    return False


def bottom_centre(screen_x: int, screen_y: int, screen_w: int, screen_h: int, width: int, height: int, margin: int = BOTTOM_MARGIN):
    """Where the window's top-left goes so it sits at the bottom centre of the work area."""

    return screen_x + (screen_w - width) // 2, screen_y + screen_h - height - margin


class Api:
    """The popup's only link to RIYA: the daemon's local API."""

    def __init__(self, info_path: str, opener=urllib.request.urlopen):
        with open(info_path, encoding="utf-8") as handle:
            info = json.load(handle)

        self.base = f"http://127.0.0.1:{info['port']}"
        self.token = info["token"]
        self._open = opener

    def _call(self, method: str, path: str, body: dict | None = None, timeout: float = 2.0):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, method=method,
                                         headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})

        with self._open(request, timeout=timeout) as reply:
            return json.loads(reply.read().decode())

    def state(self) -> dict:
        return self._call("GET", "/api/popup/state")

    def act(self, action: str, text: str = "") -> None:
        try:
            self._call("POST", "/api/popup/action", {"action": action, "text": text})

        except Exception:
            pass


def describe(snapshot: dict) -> dict:
    """What each part of the window should say for a snapshot (used by every toolkit)."""

    state = snapshot.get("state", "")
    steps = snapshot.get("steps") or []
    status = snapshot.get("hint") or {"listening": "Listening...", "thinking": "Understanding...", "working": "Working on it...",
                                      "answer": "", "closed": ""}.get(state, "")

    sources = snapshot.get("sources") or []
    lines = [f"- {s}" for s in steps[-4:]] + (["From: " + ", ".join(sources[:3])] if sources else [])
    partial = snapshot.get("partial") or ""

    return {
        "status": status,
        "transcript": snapshot.get("transcript", ""),
        "steps": "\n".join(lines),
        # the answer appears word by word while it is being written
        "answer": snapshot.get("answer", "") or (partial + " ..." if partial else ""),
        "pending": snapshot.get("pending"),
        # you can always type: to ask, or to correct what RIYA heard
        "entry": state != "closed",
        "closed": bool(snapshot.get("closed")),
    }

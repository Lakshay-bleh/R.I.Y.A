"""Installed applications, found by the name people say ("open Chrome", "open Spotify").

Linux reads the desktop entries the app menu uses; Windows reads the Start menu
shortcuts; macOS reads the .app bundles. Matching is forgiving: case, "the", and
small mishearings ("crome") still find the app.
"""

from __future__ import annotations

import difflib
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class App:
    name: str
    path: str      # .desktop file, .lnk shortcut or .app bundle
    app_id: str    # desktop id on Linux ("google-chrome"), else the path


def _clean(text: str) -> str:
    text = re.sub(r"[^a-z0-9 ]+", " ", text.lower())

    return re.sub(r"\s+", " ", re.sub(r"\b(the|app|application)\b", " ", text)).strip()


def linux_dirs(env=None) -> list[Path]:
    env = os.environ if env is None else env
    home = Path(env.get("HOME", str(Path.home())))
    data_home = Path(env.get("XDG_DATA_HOME", str(home / ".local/share")))
    data_dirs = [Path(p) for p in env.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":") if p]
    default_extra = f"/var/lib/snapd/desktop:/var/lib/flatpak/exports/share:{home}/.local/share/flatpak/exports/share"
    extra = [Path(p) for p in env.get("RIYA_EXTRA_APP_DIRS", default_extra).split(":") if p]  # snaps and flatpaks

    return [d / "applications" for d in [data_home, *data_dirs, *extra]]


def _desktop_entry(path: Path) -> App | None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")

    except OSError:
        return None

    section = text.split("[Desktop Entry]", 1)[-1].split("\n[", 1)[0]
    fields = dict(line.split("=", 1) for line in section.splitlines() if "=" in line and not line.startswith("#"))

    if fields.get("Type", "Application") != "Application" or fields.get("NoDisplay", "").lower() == "true" or fields.get("Hidden", "").lower() == "true":
        return None

    name = fields.get("Name", "").strip()

    return App(name, str(path), path.stem) if name else None


def installed_apps(system: str | None = None, env=None) -> list[App]:
    system = system or sys.platform
    env = os.environ if env is None else env
    found: dict[str, App] = {}

    if system.startswith("linux"):
        for folder in linux_dirs(env):
            if folder.is_dir():
                for path in sorted(folder.rglob("*.desktop")):
                    app = _desktop_entry(path)

                    if app is not None:
                        found.setdefault(app.app_id, app)  # the user's own entries win (scanned first)

    elif system == "win32":
        roots = [Path(env.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
                 Path(env.get("PROGRAMDATA", "C:/ProgramData")) / "Microsoft/Windows/Start Menu/Programs"]

        for root in roots:
            if root.is_dir():
                for path in root.rglob("*.lnk"):
                    if "uninstall" not in path.stem.lower():
                        found.setdefault(path.stem.lower(), App(path.stem, str(path), str(path)))

    elif system == "darwin":
        for root in (Path("/Applications"), Path("/System/Applications"), Path.home() / "Applications"):
            if root.is_dir():
                for path in root.glob("*.app"):
                    found.setdefault(path.stem.lower(), App(path.stem, str(path), str(path)))

    return list(found.values())


ALIASES = {"vs code": "visual studio code", "vscode": "visual studio code", "file manager": "files", "explorer": "files",
           "control panel": "settings", "system settings": "settings", "calc": "calculator", "browser": "google chrome"}


def find_app(said: str, apps: list[App]) -> App | None:
    """The installed app the user meant, or None."""

    want = _clean(said)
    want = ALIASES.get(want, want)

    if not want:
        return None

    by_name = {}

    for app in apps:
        by_name.setdefault(_clean(app.name), app)

    if want in by_name:
        return by_name[want]

    # "chrome" -> "Google Chrome", "code" -> "Visual Studio Code"
    words = [(name, app) for name, app in by_name.items() if want in name.split() or name.startswith(want + " ")]

    if words:
        return min(words, key=lambda pair: len(pair[0]))[1]

    close = difflib.get_close_matches(want, list(by_name), n=1, cutoff=0.75)

    if close:
        return by_name[close[0]]

    for name, app in by_name.items():  # a misheard single word inside a longer name ("crome" -> "Google Chrome")
        if any(difflib.SequenceMatcher(None, want, part).ratio() >= 0.8 for part in name.split() if len(part) > 3):
            return app

    return None


def spawn_detached(argv, system=None, popen=subprocess.Popen, which=None):
    """Start a program so it keeps running after the RIYA daemon restarts.
    On Linux a transient `systemd-run --user` unit puts it in its own cgroup, outside riya.service's
    control group (whose restart would otherwise kill it). Falls back to a detached session elsewhere."""

    import shutil

    system = system or sys.platform
    which = which or shutil.which
    quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}

    if system.startswith("linux"):
        runner = which("systemd-run")

        if runner:
            env = []

            for key in ("DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS", "XDG_DATA_DIRS"):
                value = os.environ.get(key)

                if value:
                    env += ["--setenv", f"{key}={value}"]

            popen([runner, "--user", "--quiet", "--collect", *env, "--", *argv], start_new_session=True, **quiet)

            return

    popen(argv, start_new_session=True, **quiet)


A11Y_FLAG = "--force-renderer-accessibility"
CHROMIUM_BINARIES = {"google-chrome": "google-chrome", "google-chrome-stable": "google-chrome", "chromium": "chromium", "chromium-browser": "chromium-browser",
                     "brave-browser": "brave-browser", "microsoft-edge": "microsoft-edge", "vivaldi-stable": "vivaldi", "opera": "opera"}


def chromium_command(app_id: str, urls=(), which=None):
    """The command for a Chromium-family browser with page accessibility switched on (so RIYA can read its pages from
    the accessibility tree, with exact positions, instead of a picture). None for any other app."""

    import shutil

    which = which or shutil.which
    name = CHROMIUM_BINARIES.get(str(app_id).removesuffix(".desktop"))
    binary = name and which(name)

    return [binary, A11Y_FLAG, *urls] if binary else None


def launch(app: App, system: str | None = None, popen=subprocess.Popen, which=None) -> None:
    system = system or sys.platform
    quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}

    if system.startswith("linux"):
        import shutil

        which = which or shutil.which
        browser = chromium_command(app.app_id, which=which)

        if browser:
            spawn_detached(browser, system, popen, which)
        elif which("gtk-launch"):
            spawn_detached(["gtk-launch", app.app_id], system, popen, which)
        else:
            spawn_detached(["gio", "launch", app.path], system, popen, which)

    elif system == "win32":
        os.startfile(app.path)  # type: ignore[attr-defined]

    else:
        popen(["open", app.path], **quiet)

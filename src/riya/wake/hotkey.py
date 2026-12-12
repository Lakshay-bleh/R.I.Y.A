"""The global hotkey that opens the popup.

GNOME (Wayland or X11): a custom keybinding registered through gsettings that
runs `riya popup`. Windows and macOS: a pynput global hotkey inside the daemon.
Nothing here needs elevated rights.
"""

from __future__ import annotations

import re
import subprocess

SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
KEY = "custom-keybindings"
BINDING_SCHEMA = f"{SCHEMA}.custom-keybinding"
PATH = f"/{SCHEMA.replace('.', '/')}/custom-keybindings/riya-popup/"


class HotkeyError(RuntimeError):
    pass


def _gsettings(runner, *args) -> str:
    result = runner(["gsettings", *args], capture_output=True, text=True, timeout=10)

    if result.returncode != 0:
        raise HotkeyError((result.stderr or "gsettings failed").strip())

    return result.stdout.strip()


def _paths(text: str) -> list[str]:
    return re.findall(r"'([^']+)'", text)


def install_gnome(binding: str, command: str, runner=subprocess.run) -> str:
    """Register `binding` (GNOME syntax, e.g. <Super>r) to run `command`."""

    if not re.fullmatch(r"(<\w+>)*\w+", binding):
        raise HotkeyError("a hotkey looks like <Super>r or <Control><Alt>space")

    current = _paths(_gsettings(runner, "get", SCHEMA, KEY))

    if PATH not in current:
        current.append(PATH)
        _gsettings(runner, "set", SCHEMA, KEY, "[" + ", ".join(f"'{p}'" for p in current) + "]")

    target = f"{BINDING_SCHEMA}:{PATH}"
    _gsettings(runner, "set", target, "name", "RIYA")
    _gsettings(runner, "set", target, "command", command)
    _gsettings(runner, "set", target, "binding", binding)

    return f"Press {binding} to open RIYA."


def remove_gnome(runner=subprocess.run) -> bool:
    current = _paths(_gsettings(runner, "get", SCHEMA, KEY))

    if PATH not in current:
        return False

    current.remove(PATH)
    _gsettings(runner, "set", SCHEMA, KEY, "[" + ", ".join(f"'{p}'" for p in current) + "]")

    return True


def gnome_status(runner=subprocess.run) -> dict:
    try:
        current = _paths(_gsettings(runner, "get", SCHEMA, KEY))

        if PATH not in current:
            return {"installed": False}

        target = f"{BINDING_SCHEMA}:{PATH}"

        return {"installed": True, "binding": _gsettings(runner, "get", target, "binding").strip("'"),
                "command": _gsettings(runner, "get", target, "command").strip("'")}

    except HotkeyError as error:
        return {"installed": False, "error": str(error)}


def to_pynput(binding: str) -> str:
    """<Super>r -> <cmd>+r ; <Control><Alt>space -> <ctrl>+<alt>+<space>"""

    names = {"super": "cmd", "control": "ctrl", "primary": "ctrl", "shift": "shift", "alt": "alt", "meta": "alt"}
    mods = [f"<{names.get(m.lower(), m.lower())}>" for m in re.findall(r"<(\w+)>", binding)]
    key = re.sub(r"<\w+>", "", binding)
    key = key if len(key) == 1 else f"<{key.lower()}>"

    return "+".join(mods + [key])


def register_global(binding: str, callback, listener_factory=None):
    """Windows/macOS: a global hotkey for the lifetime of the daemon."""

    if listener_factory is None:
        from pynput import keyboard

        listener_factory = keyboard.GlobalHotKeys

    listener = listener_factory({to_pynput(binding): callback})
    listener.start()

    return listener

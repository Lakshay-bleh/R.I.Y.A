"""
RIYA OS-level control tools.

Volume, brightness, Wi-Fi, Bluetooth, power, theme, windows, services,
packages, clipboard, keyboard and mouse, scheduled tasks and more, through
the per-OS backends in riya.osctl.

Every tool declares an explicit risk. Anything that can lose data, change
the system or take over input is DANGEROUS, so the SafetyPolicy asks first.
os.run is the escape hatch for anything not covered and is always dangerous.
"""

from __future__ import annotations

import os
import platform
import subprocess

from riya.osctl import get_backend
from riya.osctl.base import OSControlError, Unsupported
from riya.tools.definition import Tool
from riya.tools.never_allowed import blocked_reason

MAX_OUTPUT = 20000


def _str(description: str) -> dict:
    return {"type": "string", "description": description}


def _int(description: str) -> dict:
    return {"type": "integer", "description": description}


def _bool(description: str) -> dict:
    return {"type": "boolean", "description": description}


class OSControlTool:
    """Thin, validated layer between tool calls and the OS backend."""

    def __init__(self, backend=None, input_driver=None, vision=None):
        self._backend = backend
        self._input_driver = input_driver
        self._vision = vision

    @property
    def backend(self):
        if self._backend is None:
            self._backend = get_backend()

        return self._backend

    @property
    def input(self):
        if self._input_driver is None:
            try:
                import pyautogui

            except ImportError as error:
                raise Unsupported("Keyboard and mouse control needs pyautogui (pip install pyautogui).") from error

            pyautogui.FAILSAFE = True
            self._input_driver = pyautogui

        return self._input_driver

    # -- run --------------------------------------------------------------

    def run(self, command: str, shell: str | None = None, timeout: int = 60) -> dict:
        reason = blocked_reason(command)

        if reason:
            raise OSControlError(f"Refused: {reason} is never allowed.")

        shell = (shell or ("powershell" if platform.system() == "Windows" else "bash")).lower()

        if shell == "powershell":
            exe = "powershell" if platform.system() == "Windows" else "pwsh"
            argv = [exe, "-NoProfile", "-NonInteractive", "-Command", command]

        elif shell == "cmd":
            argv = ["cmd", "/c", command]

        elif shell in ("bash", "sh"):
            argv = [shell, "-c", command]

        else:
            raise OSControlError("shell must be powershell, cmd, bash or sh")

        timeout = max(1, min(int(timeout), 600))

        try:
            done = subprocess.run(
                argv, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace"
            )

        except FileNotFoundError as error:
            raise OSControlError(f"{argv[0]} is not available on this machine") from error

        except subprocess.TimeoutExpired as error:
            raise OSControlError(f"Command timed out after {timeout}s") from error

        return {
            "exit_code": done.returncode,
            "stdout": done.stdout[-MAX_OUTPUT:],
            "stderr": done.stderr[-MAX_OUTPUT:],
        }

    # -- power --------------------------------------------------------------

    def lock(self) -> str:
        return self.backend.power("lock")

    def power(self, action: str) -> str:
        if action not in ("sleep", "hibernate", "restart", "shutdown"):
            raise OSControlError("action must be sleep, hibernate, restart or shutdown (use os.lock to lock)")

        return self.backend.power(action)

    # -- input ----------------------------------------------------------------

    def type_text(self, text: str, interval: float = 0.02) -> str:
        self.input.write(text, interval=interval)

        return f"Typed {len(text)} characters"

    def press_key(self, keys: str) -> str:
        parts = [part.strip() for part in keys.split("+") if part.strip()]

        if not parts:
            raise OSControlError("keys is empty (example: 'ctrl+l')")

        self.input.hotkey(*parts)

        return f"Pressed {'+'.join(parts)}"

    def mouse_move(self, x: int, y: int) -> str:
        self.input.moveTo(int(x), int(y))

        return f"Mouse at {int(x)},{int(y)}"

    def mouse_click(self, x: int | None = None, y: int | None = None, button: str = "left", clicks: int = 1) -> str:
        if button not in ("left", "right", "middle"):
            raise OSControlError("button must be left, right or middle")

        kwargs = {"button": button, "clicks": max(1, min(int(clicks), 3))}

        if x is not None and y is not None:
            kwargs.update(x=int(x), y=int(y))

        self.input.click(**kwargs)

        return "Clicked"

    # -- screen understanding (local vision model) ---------------------------

    @property
    def vision(self):
        if self._vision is None:
            from riya.local.vision import VisionModel

            self._vision = VisionModel()

        return self._vision

    def _snap(self) -> bytes:
        import tempfile

        handle, path = tempfile.mkstemp(suffix=".png")
        os.close(handle)

        try:
            self.backend.screenshot(path)

            with open(path, "rb") as file:
                return file.read()

        finally:
            try:
                os.remove(path)
            except OSError:
                pass

    def screen_describe(self, question: str | None = None) -> str:
        return self.vision.describe(self._snap(), question)

    def find_on_screen(self, description: str) -> dict:
        from riya.local.vision import png_size

        png = self._snap()
        point = self.vision.locate(png, description)

        if point is None:
            return {"found": False}

        width, height = png_size(png)

        return {"found": True, "x": round(point[0] * width), "y": round(point[1] * height),
                "screen": [width, height]}

    def click_on_screen(self, description: str, button: str = "left") -> str:
        spot = self.find_on_screen(description)

        if not spot["found"]:
            raise OSControlError(f"Could not find '{description}' on the screen.")

        # Screenshots can be larger than the pointer space (HiDPI): scale.
        size = getattr(self.input, "size", lambda: tuple(spot["screen"]))()
        x = round(spot["x"] * size[0] / spot["screen"][0])
        y = round(spot["y"] * size[1] / spot["screen"][1])
        self.mouse_click(x, y, button)

        return f"Clicked '{description}' at {x},{y}"

    def screenshot(self, path: str | None = None) -> str:
        if not path:
            import tempfile

            path = os.path.join(tempfile.gettempdir(), "riya-screenshot.png")

        return self.backend.screenshot(path)


def _tool(name, description, handler, props=None, required=(), risk="safe", caps=("read",), category="os"):
    return Tool(
        name=name,
        description=description,
        handler=handler,
        input_schema={
            "type": "object",
            "properties": props or {},
            "required": list(required),
        },
        metadata={
            "version": "1.0.0",
            "author": "RIYA",
            "category": category,
            "tags": ["builtin", "os"],
            "capabilities": list(caps),
            "input_description": ", ".join(props or {}) or "No arguments.",
            "output_description": "Result of the operating-system action.",
            "risk": risk,
        },
    )


def create_oscontrol_tools(os_tool: OSControlTool | None = None) -> list[Tool]:
    t = os_tool or OSControlTool()
    b = lambda: t.backend  # resolved lazily so import never needs the OS tools

    return [
        # audio / display
        _tool("os.volume_get", "Get the speaker volume (0-100) and mute state.", lambda: b().volume_get()),
        _tool("os.volume_set", "Set the speaker volume to a level from 0 to 100.",
              lambda level: b().volume_set(level), {"level": _int("0-100")}, ["level"], "moderate", ["write"]),
        _tool("os.mute", "Mute or unmute the speakers.",
              lambda muted: b().mute_set(bool(muted)), {"muted": _bool("true to mute")}, ["muted"], "moderate", ["write"]),
        _tool("os.brightness_get", "Get the screen brightness (0-100).", lambda: b().brightness_get()),
        _tool("os.brightness_set", "Set the screen brightness to a level from 1 to 100.",
              lambda level: b().brightness_set(level), {"level": _int("1-100")}, ["level"], "moderate", ["write"]),
        _tool("os.display_info", "List connected displays and their resolution.", lambda: b().display_info()),
        # wifi / bluetooth
        _tool("os.wifi_status", "Is Wi-Fi switched on?", lambda: b().wifi_status()),
        _tool("os.wifi_set", "Switch Wi-Fi on or off.",
              lambda enabled: b().wifi_set(bool(enabled)), {"enabled": _bool("true for on")}, ["enabled"], "moderate", ["write"]),
        _tool("os.wifi_list", "List nearby Wi-Fi networks with signal strength.", lambda: b().wifi_list()),
        _tool("os.wifi_connect", "Connect to a Wi-Fi network (password optional for known networks).",
              lambda ssid, password=None: b().wifi_connect(ssid, password),
              {"ssid": _str("Network name"), "password": _str("Network password")}, ["ssid"], "moderate", ["write", "network"]),
        _tool("os.bluetooth_status", "Is Bluetooth switched on?", lambda: b().bluetooth_status()),
        _tool("os.bluetooth_set", "Switch Bluetooth on or off.",
              lambda enabled: b().bluetooth_set(bool(enabled)), {"enabled": _bool("true for on")}, ["enabled"], "moderate", ["write"]),
        _tool("os.bluetooth_list", "List paired Bluetooth devices.", lambda: b().bluetooth_list()),
        _tool("os.bluetooth_connect", "Connect a paired Bluetooth device by name or address.",
              lambda device: b().bluetooth_connect(device), {"device": _str("Name or address")}, ["device"], "moderate", ["write"]),
        # power / look
        _tool("os.lock", "Lock the screen.", t.lock, risk="moderate", caps=["write"]),
        _tool("os.power", "Sleep, hibernate, restart or shut down this computer. Needs confirmation.",
              t.power, {"action": {"type": "string", "enum": ["sleep", "hibernate", "restart", "shutdown"]}},
              ["action"], "dangerous", ["write", "power"]),
        _tool("os.theme_get", "Is the desktop in dark or light mode?", lambda: b().theme_get()),
        _tool("os.theme_set", "Switch the desktop theme to dark or light.",
              lambda mode: b().theme_set(mode), {"mode": {"type": "string", "enum": ["dark", "light"]}}, ["mode"], "moderate", ["write"]),
        _tool("os.wallpaper_set", "Set the desktop wallpaper to an image file.",
              lambda path: b().wallpaper_set(path), {"path": _str("Image file path")}, ["path"], "moderate", ["write"]),
        # windows
        _tool("os.windows_list", "List open windows.", lambda: b().window_list()),
        _tool("os.window_focus", "Bring a window (matched by title) to the front.",
              lambda title: b().window_focus(title), {"title": _str("Part of the window title")}, ["title"], "moderate", ["write"]),
        _tool("os.window_move", "Move and optionally resize a window.",
              lambda title, x, y, width=None, height=None: b().window_move(title, x, y, width, height),
              {"title": _str("Part of the window title"), "x": _int("Left"), "y": _int("Top"),
               "width": _int("Width"), "height": _int("Height")}, ["title", "x", "y"], "moderate", ["write"]),
        _tool("os.window_minimize", "Minimize a window.",
              lambda title: b().window_minimize(title), {"title": _str("Part of the window title")}, ["title"], "moderate", ["write"]),
        _tool("os.window_close", "Close a window (unsaved work may be lost). Needs confirmation.",
              lambda title: b().window_close(title), {"title": _str("Part of the window title")}, ["title"], "dangerous", ["write", "close"]),
        # startup / services / env / registry
        _tool("os.startup_list", "List apps that start at login.", lambda: b().startup_list()),
        _tool("os.startup_add", "Make a program start at login.",
              lambda name, command: b().startup_add(name, command),
              {"name": _str("Entry name"), "command": _str("Command or app path")}, ["name", "command"], "dangerous", ["write"]),
        _tool("os.startup_remove", "Stop a program from starting at login.",
              lambda name: b().startup_remove(name), {"name": _str("Entry name")}, ["name"], "dangerous", ["write"]),
        _tool("os.services_list", "List system services and whether they are running.",
              lambda scope="system": b().service_list(scope), {"scope": {"type": "string", "enum": ["system", "user"]}}),
        _tool("os.service_control", "Start, stop or restart a service. Needs confirmation.",
              lambda name, action, scope="system": b().service_control(name, action, scope),
              {"name": _str("Service name"), "action": {"type": "string", "enum": ["start", "stop", "restart"]},
               "scope": {"type": "string", "enum": ["system", "user"]}}, ["name", "action"], "dangerous", ["write", "execute"]),
        _tool("os.env_get", "Read an environment variable.",
              lambda name: b().env_get(name), {"name": _str("Variable name")}, ["name"]),
        _tool("os.env_set", "Set an environment variable permanently for this user.",
              lambda name, value: b().env_set(name, value),
              {"name": _str("Variable name"), "value": _str("Value")}, ["name", "value"], "dangerous", ["write"]),
        _tool("os.env_unset", "Remove a permanent environment variable.",
              lambda name: b().env_unset(name), {"name": _str("Variable name")}, ["name"], "dangerous", ["write"]),
        _tool("os.registry_read", "Read a Windows registry key or value (HKCU\\...).",
              lambda path, name=None: b().registry_read(path, name),
              {"path": _str("Key path such as HKCU\\Software\\Foo"), "name": _str("Value name (omit to list all)")}, ["path"]),
        _tool("os.registry_write", "Write a Windows registry value. Needs confirmation.",
              lambda path, name, value, kind="REG_SZ": b().registry_write(path, name, value, kind),
              {"path": _str("Key path"), "name": _str("Value name"), "value": _str("Value"),
               "kind": {"type": "string", "enum": ["REG_SZ", "REG_EXPAND_SZ", "REG_DWORD", "REG_QWORD", "REG_MULTI_SZ"]}},
              ["path", "name", "value"], "dangerous", ["write"]),
        _tool("os.gsettings_get", "Read a GNOME setting (Linux).",
              lambda schema, key: b().gsettings_get(schema, key), {"schema": _str("Schema"), "key": _str("Key")}, ["schema", "key"]),
        _tool("os.gsettings_set", "Change a GNOME setting (Linux).",
              lambda schema, key, value: b().gsettings_set(schema, key, value),
              {"schema": _str("Schema"), "key": _str("Key"), "value": _str("Value in gsettings syntax")},
              ["schema", "key", "value"], "moderate", ["write"]),
        # packages
        _tool("os.packages_list", "List installed packages (winget, apt, dnf or brew).",
              lambda query=None: b().package_list(query), {"query": _str("Filter text")}),
        _tool("os.package_install", "Install a package with the system package manager. Needs confirmation.",
              lambda name: b().package_install(name), {"name": _str("Package name or winget id")}, ["name"], "dangerous", ["install"]),
        _tool("os.package_uninstall", "Uninstall a package. Needs confirmation.",
              lambda name: b().package_uninstall(name), {"name": _str("Package name or winget id")}, ["name"], "dangerous", ["delete"]),
        # clipboard / notify / screen
        _tool("os.clipboard_get", "Read the clipboard text.", lambda: b().clipboard_get(), risk="low"),
        _tool("os.clipboard_set", "Put text on the clipboard.",
              lambda text: b().clipboard_set(text), {"text": _str("Text to copy")}, ["text"], "moderate", ["write"]),
        _tool("os.notify", "Show a desktop notification.",
              lambda title, message: b().notify(title, message),
              {"title": _str("Title"), "message": _str("Message")}, ["title", "message"], "low", ["write"]),
        _tool("os.screenshot", "Take a screenshot and save it to a file.",
              t.screenshot, {"path": _str("Output PNG path (default: temp folder)")}, risk="low", caps=["read"]),
        # keyboard / mouse (gated)
        _tool("os.type_text", "Type text with the keyboard into the focused window.",
              t.type_text, {"text": _str("Text to type")}, ["text"], "dangerous", ["input:control"]),
        _tool("os.press_key", "Press a key or shortcut such as 'enter' or 'ctrl+l'.",
              t.press_key, {"keys": _str("Keys joined by +")}, ["keys"], "dangerous", ["input:control"]),
        _tool("os.mouse_move", "Move the mouse pointer to screen coordinates.",
              t.mouse_move, {"x": _int("x"), "y": _int("y")}, ["x", "y"], "dangerous", ["input:control"]),
        _tool("os.mouse_click", "Click the mouse (at x,y if given).",
              t.mouse_click, {"x": _int("x"), "y": _int("y"),
                              "button": {"type": "string", "enum": ["left", "right", "middle"]}, "clicks": _int("1-3")},
              [], "dangerous", ["input:control"]),
        # local vision
        _tool("os.screen_describe", "Look at the screen with the local vision model and describe it, or answer a question about it.",
              t.screen_describe, {"question": _str("What to look for (optional)")}, [], "low", ["read"]),
        _tool("os.find_on_screen", "Find a button, icon or text on the screen by description; returns pixel coordinates.",
              t.find_on_screen, {"description": _str("What to find, e.g. 'the Save button'")}, ["description"], "low", ["read"]),
        _tool("os.click_on_screen", "Find something on the screen by description and click it.",
              t.click_on_screen, {"description": _str("What to click"),
                                  "button": {"type": "string", "enum": ["left", "right", "middle"]}},
              ["description"], "dangerous", ["input:control"]),
        _tool("os.media_control", "Play, pause, skip or go back in whatever media player is running.",
              lambda action: b().media(action),
              {"action": {"type": "string", "enum": ["play", "pause", "play_pause", "next", "previous", "stop"]}}, ["action"], "moderate", ["write"]),
        # tasks / info
        _tool("os.tasks_list", "List scheduled tasks.", lambda: b().task_list()),
        _tool("os.task_create", "Create a scheduled task. Schedule: 'every 15 minutes', 'daily at 09:30', 'at logon'.",
              lambda name, command, schedule: b().task_create(name, command, schedule),
              {"name": _str("Task name"), "command": _str("Command to run"), "schedule": _str("When to run")},
              ["name", "command", "schedule"], "dangerous", ["write", "execute"]),
        _tool("os.task_delete", "Delete a scheduled task created by RIYA.",
              lambda name: b().task_delete(name), {"name": _str("Task name")}, ["name"], "dangerous", ["delete"]),
        _tool("os.network_info", "Network interfaces and addresses.", lambda: b().network_info()),
        _tool("os.battery", "Battery level and whether it is charging.", lambda: b().battery()),
        # escape hatch
        _tool("os.run", "Run any PowerShell/cmd/bash command not covered by other tools. "
              "Always shown and confirmed first.",
              t.run, {"command": _str("The command text"),
                      "shell": {"type": "string", "enum": ["powershell", "cmd", "bash", "sh"]},
                      "timeout": _int("Seconds, max 600")}, ["command"], "dangerous", ["execute", "shell"]),
    ]

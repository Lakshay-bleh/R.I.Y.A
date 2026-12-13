"""The screen and window tools: read what is on the screen, click, type, scroll, press keys, manage windows.

screen.read is the main one (accessibility tree first, OCR when a page exposes nothing); every
action re-reads the screen and reports what changed, so the agent can tell whether it worked."""

from __future__ import annotations

from riya.eyes import Eyes
from riya.tools.definition import Tool


def _str(description: str) -> dict:
    return {"type": "string", "description": description}


def _int(description: str) -> dict:
    return {"type": "integer", "description": description}


def _tool(name, description, handler, props=None, required=(), risk="safe", caps=("read",)):
    return Tool(
        name=name,
        description=description,
        handler=handler,
        input_schema={"type": "object", "properties": props or {}, "required": list(required)},
        metadata={"version": "1.0.0", "author": "RIYA", "category": "screen", "tags": ["builtin", "screen"],
                  "capabilities": list(caps), "input_description": ", ".join(props or {}) or "No arguments.",
                  "output_description": "What the screen shows, or what changed after the action.", "risk": risk},
    )


def create_screen_tools(eyes: Eyes | None = None) -> list[Tool]:
    e = eyes or Eyes()
    expect = _str("Text that should be on screen afterwards (optional); the result says whether it appeared")

    return [
        _tool("screen.read", "Read the screen: the active window's title, its visible text, text fields and clickable buttons "
              "(from the accessibility tree; OCR is added when a page exposes nothing). Use this first for any screen question or UI task.",
              lambda ocr="auto", window="": e.read(ocr, window),
              {"ocr": {"type": "string", "enum": ["auto", "always", "never"], "description": "Also read the picture with OCR (default auto)"},
               "window": _str("Read this window instead of the active one (title or app name)")}),
        _tool("screen.watch", "Follow the screen for a few seconds like a video, a few frames a second, without any picture or sound: returns "
              "each moment where something changed, what appeared and what went, with the pixel box of each. Use it to watch a page load, "
              "a download, a chat or a build.",
              lambda seconds=10, fps=4, window="": e.watch(seconds, fps, window),
              {"seconds": _int("How long to watch (1 to 60, default 10)"), "fps": _int("Looks per second (default 4)"),
               "window": _str("Watch this window instead of the active one (optional)")}),
        _tool("screen.describe", "Describe the screen as a picture with the local vision model. Only for photos, images, charts and layouts; "
              "use screen.read for text and buttons.",
              lambda question=None: e.describe(question), {"question": _str("What to look for (optional)")}, risk="low"),
        _tool("screen.click", "Click a button, link, tab, menu item or checkbox by its name as shown on screen (for example 'Log in', '7', 'Settings'). "
              "Finds it by accessible name or by reading the picture. Returns whether the screen changed.",
              lambda name, window="", expect="", button="left", double=False: e.click(name, window, expect, button, bool(double)),
              {"name": _str("Name of the thing to click"), "window": _str("Only look in this window (optional)"), "expect": expect,
               "button": {"type": "string", "enum": ["left", "right", "middle"]}, "double": {"type": "boolean"}},
              ["name"], "moderate", ["write"]),
        _tool("screen.type", "Type text into a named field ('search box', 'Username') or into the field that has the keyboard. "
              "Returns whether the text appeared.",
              lambda text, into="", window="", expect="", append=False: e.type(text, into, window, expect, bool(append)),
              {"text": _str("The text to type"), "into": _str("Name of the field (optional)"), "window": _str("Only look in this window (optional)"),
               "expect": expect, "append": {"type": "boolean", "description": "Add to the field instead of replacing it"}},
              ["text"], "moderate", ["write"]),
        _tool("screen.scroll", "Scroll the active window up, down, to the top or to the bottom. Returns what new text appeared.",
              lambda direction="down", amount=3, expect="", window="": e.scroll(direction, int(amount), expect, window),
              {"direction": {"type": "string", "enum": ["up", "down", "left", "right", "top", "bottom"]},
               "amount": _int("Pages (default 3)"), "expect": expect, "window": _str("Bring this window forward first (optional)")}, [], "low", ["write"]),
        _tool("screen.key", "Press a key or shortcut in the active window, such as 'enter', 'ctrl+l', 'alt+Left' or 'ctrl+shift+t'.",
              lambda combo, expect="", window="": e.key(combo, expect, window),
              {"combo": _str("Keys joined by +"), "expect": expect, "window": _str("Bring this window forward first (title or app); keys go to whatever has the focus")}, ["combo"], "dangerous",
              ["input:control"]),
        _tool("window.list", "List the open windows (app, title, which is in front, which are minimised).",
              lambda: {"windows": e.windows()}),
        _tool("window.focus", "Bring a window to the front by (part of) its title or app name, e.g. 'Chrome'.",
              lambda title: e.window("focus", title), {"title": _str("Window title or app name")}, ["title"], "low", ["write"]),
        _tool("window.close", "Close a window by title (or the active window when no title is given). Unsaved work may be lost.",
              lambda title="": e.window("close", title), {"title": _str("Window title or app name (optional)")}, [], "dangerous", ["delete"]),
        _tool("window.minimise", "Minimise a window by title (or the active window).",
              lambda title="": e.window("minimise", title), {"title": _str("Window title or app name (optional)")}, [], "low", ["write"]),
        _tool("window.maximise", "Maximise a window by title (or the active window).",
              lambda title="": e.window("maximise", title), {"title": _str("Window title or app name (optional)")}, [], "low", ["write"]),
    ]

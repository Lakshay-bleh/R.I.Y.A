"""Reading the screen and acting on it, with a check after every action.

All desktop access goes through one helper process (riya.eyes.helper) so tests can swap it for a
fake. What is tried, in order, for a click: the accessibility tree (exact, no pointer needed), then
OCR of a screenshot plus a pointer click. Every action reads the screen again and says whether
something changed (or whether the text that was expected appeared)."""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HELPER = Path(__file__).with_name("helper.py")
SETTLE = 0.35
READ_TEXT_LINES = 60
READ_ELEMENTS = 60
SPOKEN = {"plus": "+", "minus": "−", "times": "×", "multiply": "×", "multiplied by": "×", "divide": "÷", "divided by": "÷", "equals": "=",
          "equal": "=", "point": ".", "dot": ".", "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
          "seven": "7", "eight": "8", "nine": "9", "clear": "C", "percent": "%"}


OWN_APPS = {"gtk_view.py"}  # RIYA's own popup window: never what "the screen" means


class EyesError(RuntimeError):
    pass


def eyes_python() -> str:
    """The Python that runs the helper: it needs `gi` (and easyocr for OCR)."""

    override = os.environ.get("RIYA_EYES_PYTHON")

    if override:
        return override

    mine = Path.home() / ".riya" / "eyes-venv" / "bin" / "python"

    if mine.exists():
        return str(mine)

    return "/usr/bin/python3" if Path("/usr/bin/python3").exists() else sys.executable


def desktop_env() -> dict:
    """The environment of a desktop session, for when the daemon was started without one."""

    env = dict(os.environ)
    uid = os.getuid() if hasattr(os, "getuid") else 1000
    runtime = env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={runtime}/bus")
    env.setdefault("WAYLAND_DISPLAY", "wayland-0")
    env.setdefault("DISPLAY", ":0")
    env["PYTHONWARNINGS"] = "ignore"

    return env


def run_helper(command: str, args: dict | None = None, timeout: float = 30) -> dict:
    if platform.system() != "Linux":
        raise EyesError("Reading and driving the screen is built for the Linux desktop so far. "
                        "On this system I can take screenshots and describe them.")

    try:
        done = subprocess.run([eyes_python(), str(HELPER), command, json.dumps(args or {})], capture_output=True, text=True,
                              timeout=timeout, env=desktop_env(), encoding="utf-8", errors="replace")

    except subprocess.TimeoutExpired as error:
        raise EyesError(f"The screen helper timed out on '{command}'.") from error

    except FileNotFoundError as error:
        raise EyesError("No Python to run the screen helper with.") from error

    try:
        data = json.loads(done.stdout.strip().splitlines()[-1])

    except (ValueError, IndexError) as error:
        raise EyesError(f"The screen helper gave no answer ({(done.stderr or '').strip()[-200:]}).") from error

    if data.get("error"):
        raise EyesError(data["error"])

    return data


def canonical(name: str) -> str:
    """'plus' -> '+', 'seven' -> '7': spoken names of buttons that are written as symbols."""

    return SPOKEN.get(name.strip().lower(), name.strip())


# ---------------------------------------------------------------------------------------- views


def signature(view: dict) -> dict:
    """What a screen looked like, reduced to what can change: window, texts, field values, toggles."""

    return {
        "window": view.get("window", ""),
        "windows": sorted(w["title"] for w in view.get("all_windows", [])),
        "text": set(view.get("text", [])),
        "fields": {(f["name"], f.get("value", "")) for f in view.get("fields", [])},
        "buttons": {(b["name"], b.get("checked")) for b in view.get("clickable", [])},
    }


def difference(before: dict, after: dict) -> dict:
    """The visible change between two signatures."""

    a, b = signature(before), signature(after)
    new_text = [t for t in after.get("text", []) if t not in a["text"]]
    changes = []

    if a["window"] != b["window"]:
        changes.append(f"the active window is now '{b['window']}'")

    gone = [t for t in a["windows"] if t not in b["windows"]]
    came = [t for t in b["windows"] if t not in a["windows"]]

    if gone:
        changes.append("closed: " + ", ".join(f"'{t}'" for t in gone[:3]))

    if came:
        changes.append("opened: " + ", ".join(f"'{t}'" for t in came[:3]))

    for name, value in sorted(b["fields"] - a["fields"]):
        changes.append(f"field '{name or 'text'}' now says '{value[:60]}'")

    if new_text:
        changes.append("new on screen: " + "; ".join(t[:50] for t in new_text[:4]))

    toggled = sorted((n for n, c in b["buttons"] - a["buttons"] if any(n == m and c != d for m, d in a["buttons"])), key=str)

    if toggled:
        changes.append("switched: " + ", ".join(toggled[:3]))

    return {"changed": bool(changes) or a != b, "what": changes, "new_text": new_text[:12]}


def text_at(items: list) -> list:
    """Each distinct text line with its box [x, y, w, h] in screen pixels (what the accessibility tree knows exactly)."""

    out, seen = [], set()

    for item in items:
        key = (item["text"], tuple(item["box"]) if item.get("box") else None)

        if key in seen or not item.get("box"):
            continue

        seen.add(key)
        out.append({"text": item["text"], "box": item["box"]})

    return out[:READ_ELEMENTS * 2]


def shape(raw: dict, ocr: list | None = None) -> dict:
    """The compact view the model reads, from the helper's raw tree."""

    wins = raw.get("windows", [])
    active = next((w for w in wins if w.get("active")), None)
    elements = raw.get("elements", [])
    fields = [{"name": e["name"], "value": e.get("value", ""), "focused": bool(e.get("focused")), "box": e.get("box")} for e in elements if e.get("field")]
    clickable = []

    for e in elements:
        if e.get("field"):
            continue

        item = {"name": e["name"], "role": e["role"]}

        if e.get("box"):
            item["box"] = e["box"]

        if e.get("checked") is not None:
            item["checked"] = e["checked"]

        if e.get("enabled") is False:
            item["disabled"] = True

        clickable.append(item)

    text, seen = [], set()

    for line in raw.get("text", []):
        if line not in seen:
            seen.add(line)
            text.append(line)

    view = {
        "window": active["title"] if active else (elements[0].get("window", "") if elements else ""),
        "app": active["app"] if active else "",
        "open_windows": [f"{w['app']}: {w['title']}" + (" (minimised)" if w.get("minimized") else "") for w in wins
                         if (w["title"] or w["app"]) and w["app"] not in OWN_APPS][:12],
        "all_windows": [{"title": w["title"]} for w in wins if w["app"] not in OWN_APPS],
        "text": text[:READ_TEXT_LINES],
        "text_at": text_at(raw.get("text_items", [])),
        "fields": fields[:20],
        "clickable": clickable[:READ_ELEMENTS],
        "browser": bool(raw.get("browser")),
        "page": any(e.get("role") == "document web" for e in elements),
        "screen": raw.get("screen"),
    }

    if ocr:
        view["ocr_text"] = [line["text"] for line in ocr][:80]

    return view


def render(view: dict) -> str:
    """The same view as short plain text (what is read aloud or put into a small model's prompt)."""

    lines = []

    if view.get("window"):
        lines.append(f"Window: {view['window']}" + (f" ({view['app']})" if view.get("app") else ""))

    if view.get("text"):
        lines.append("Text: " + " | ".join(view["text"][:25]))

    if view.get("fields"):
        lines.append("Fields: " + "; ".join(f"{f['name'] or 'text'} = '{f['value'][:40]}'" for f in view["fields"][:8]))

    if view.get("clickable"):
        lines.append("Clickable: " + ", ".join(c["name"] for c in view["clickable"][:30]))

    if view.get("ocr_text"):
        lines.append("Seen on the picture: " + " | ".join(view["ocr_text"][:30]))

    if view.get("open_windows"):
        lines.append("Open windows: " + "; ".join(view["open_windows"][:8]))

    return "\n".join(lines) or "The screen shows nothing I can read."


def watch_summary(result: dict) -> str:
    """What happened on the screen while it was watched, in a few plain sentences."""

    frames = result.get("frames", [])

    if not frames:
        return "I could not read the screen."

    first, rest = frames[0], frames[1:]
    lines = [f"Watched {result.get('seconds', 0)} seconds in '{first.get('window', '')}' ({result.get('looked', 0)} looks, about {result.get('fps', 0)} a second)."]

    if not rest:
        return lines[0] + " Nothing changed."

    new = []

    for frame in rest:
        for item in frame.get("added", []):
            if item.get("name") and item["name"] not in new:
                new.append(item["name"])

    lines.append(f"{len(rest)} changes.")

    if rest[-1].get("window") != first.get("window"):
        lines.append(f"You moved to '{rest[-1].get('window', '')}'.")

    if new:
        lines.append("New on screen: " + "; ".join(n[:50] for n in new[:6]) + ".")

    return " ".join(lines)


# ---------------------------------------------------------------------------------------- eyes


class OcrServer:
    """One long-lived OCR worker (the model takes 10+ seconds to load, a picture about one), restarted when it dies or has gone idle."""

    def __init__(self, spawn=None):
        import threading

        self.process = None
        self.lines = None
        self.lock = threading.Lock()
        self._spawn = spawn or self._start

    @staticmethod
    def _start():
        return subprocess.Popen([eyes_python(), str(HELPER), "ocr-serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, encoding="utf-8", errors="replace", env=desktop_env())

    def _launch(self) -> None:
        """Start the worker and a thread that hands its output over line by line (select() only works on sockets on Windows)."""
        import queue
        import threading

        self.process = self._spawn()
        self.lines = queue.Queue()

        def pump(stdout, lines):
            for raw in stdout:
                lines.put(raw)

            lines.put("")

        threading.Thread(target=pump, args=(self.process.stdout, self.lines), daemon=True).start()

    def _line(self, timeout: float) -> dict:
        import queue

        end = time.monotonic() + timeout

        while True:
            left = end - time.monotonic()

            try:
                if left <= 0:
                    raise queue.Empty

                raw = self.lines.get(timeout=left)

            except queue.Empty:
                raise EyesError("The OCR worker did not answer in time.") from None

            if not raw:
                raise EyesError("The OCR worker stopped.")

            if raw.startswith("{"):
                return json.loads(raw)

    def read(self, path: str, timeout: float = 120) -> list:
        with self.lock:
            for attempt in (1, 2):
                try:
                    if self.process is None or self.process.poll() is not None:
                        self._launch()
                        self._line(timeout)  # {"ready": true}

                    self.process.stdin.write(json.dumps({"path": path}) + "\n")
                    self.process.stdin.flush()
                    answer = self._line(timeout)

                    if answer.get("error"):
                        raise EyesError(answer["error"])

                    return answer.get("lines", [])

                except (OSError, ValueError, EyesError):
                    self.stop()

                    if attempt == 2:
                        raise

            return []

    def stop(self) -> None:
        process, self.process = self.process, None

        if process is not None:
            try:
                process.kill()
                process.wait(timeout=2)

            except Exception:
                pass


OCR_SERVER = OcrServer()


class Eyes:
    def __init__(self, helper=None, vision=None, sleep=time.sleep):
        self._helper = helper or run_helper
        self._vision = vision
        self._sleep = sleep
        self.capture: dict = {}  # how the last picture was taken: {"method", "silent"}

    def helper(self, command: str, args: dict | None = None, timeout: float = 30) -> dict:
        return self._helper(command, args or {}, timeout)

    # -- seeing -------------------------------------------------------------------------

    def yield_focus(self) -> bool:
        """When RIYA's own popup has the keyboard, hand it back to the window the person was using (Alt+Tab)."""

        try:
            active = [w for w in self.helper("tree", {"windows_only": True}).get("windows", []) if w.get("active")]

        except EyesError:
            return False

        if active and active[0]["app"] in OWN_APPS:
            self.helper("input", {"steps": [{"k": "key", "combo": "alt+Tab"}]})
            self._sleep(0.5)

            return True

        return False

    def snapshot(self, window: str = "", everything: bool = False) -> dict:
        """The accessibility tree of the active (or the named) window, shaped for reading."""

        args = {"window": window} if window else ({"all": True} if everything else {})

        return shape(self.helper("tree", args))

    def shot(self, path: str | None = None) -> str:
        """A picture of the screen, silently: one frame from GNOME's screen recorder. The Screenshot portal
        (which plays the camera-shutter sound) is only the last resort, when no silent capture works."""

        if not path:
            handle, path = tempfile.mkstemp(prefix="riya-eyes-", suffix=".png")
            os.close(handle)

        reasons = []

        try:
            result = self.helper("grab", {"path": path}, 20)

        except EyesError as error:
            result = {"ok": False, "reason": str(error)}

        if result.get("ok"):
            self.capture = {"method": result.get("method", "screencast"), "silent": True}

            return path

        reasons.append(result.get("reason", "no silent capture"))

        if os.environ.get("RIYA_ALLOW_SHUTTER", "1") == "0":
            raise EyesError("I could not capture the screen silently (" + "; ".join(reasons) + ").")

        result = self.helper("shot", {"path": path}, 20)

        if not result.get("ok"):
            raise EyesError(result.get("reason", "could not take a screenshot"))

        self.capture = {"method": result.get("method", "portal"), "silent": False}

        return path

    def ocr(self, path: str | None = None) -> list:
        """Lines of text with positions: [{"text", "box": [x, y, w, h]}]."""

        owned = path is None
        path = path or self.shot()

        try:
            if shutil.which("tesseract") and not (Path.home() / ".riya" / "eyes-venv").exists():
                return self._tesseract(path)

            if self._helper is run_helper and platform.system() == "Linux":
                try:
                    return OCR_SERVER.read(path)  # one resident worker: no model load for every picture

                except EyesError:
                    pass  # fall back to the one-shot helper below

            return self.helper("ocr", {"path": path}, 120).get("lines", [])

        finally:
            if owned:
                try:
                    os.remove(path)
                except OSError:
                    pass

    def _tesseract(self, path: str) -> list:
        done = subprocess.run(["tesseract", path, "stdout", "tsv"], capture_output=True, text=True, timeout=60)
        lines = []

        for row in done.stdout.splitlines()[1:]:
            cells = row.split("\t")

            if len(cells) == 12 and cells[11].strip():
                x, y, w, h = (int(c) for c in cells[6:10])
                lines.append({"text": cells[11].strip(), "box": [x, y, w, h]})

        return lines

    def read(self, ocr: str = "auto", window: str = "") -> dict:
        """screen.read: window, visible text, fields, clickable things, each with its pixel box. Reads the accessibility
        tree only (silent, no pointer, no key presses). A picture is the last resort: OCR when the tree is nearly empty
        (or ocr="always"), and the picture is taken silently."""

        view = self.snapshot(window)
        nudged = False

        if view.get("browser") and not view.get("page") and ocr != "always":
            # Chrome/Electron only expose a page once accessibility is on: ask again, give it a moment, read once more
            self.helper("tree", {"windows_only": True})
            self._sleep(0.4)
            view = self.snapshot(window)
            nudged = True

        thin = len(view["text"]) + len(view["clickable"]) + len(view["fields"]) < 6 or (view.get("browser") and not view.get("page"))
        lines = None
        self.capture = {}

        if ocr == "always" or (ocr == "auto" and thin):
            try:
                lines = self.ocr()

            except Exception as error:
                view["ocr_error"] = str(error)[:120]

        if lines:
            view["ocr_text"] = [line["text"] for line in lines][:80]
            view["ocr_at"] = [{"text": line["text"], "box": line["box"]} for line in lines][:80]
            view["source"] = "accessibility+ocr" if not thin else ("ocr" if not view["text"] else "accessibility+ocr")
            view["capture"] = dict(self.capture) if self.capture else {}

        else:
            view["source"] = "accessibility"

        if view.get("browser") and not view.get("page"):
            view["hint"] = ("This browser is not exposing its page to the accessibility tree" + (" even after asking" if nudged else "") +
                            "; open it through me (it starts with accessibility on) for exact positions without a picture.")

        view["summary"] = render(view)
        view.pop("all_windows", None)

        return view

    def watch(self, seconds: float = 10, fps: float = 4, window: str = "") -> dict:
        """screen.watch: follow the screen for a few seconds like frames per second, from the accessibility tree only (no
        pictures, no sound, no pointer). Returns the frames where something changed: what appeared and what went, each
        with its pixel box, plus a short summary."""

        seconds = min(max(float(seconds), 1), 60)
        result = self.helper("frames", {"seconds": seconds, "fps": fps, "window": window}, seconds + 20)
        frames = result.get("frames", [])
        result["changes"] = max(0, len(frames) - 1)
        result["summary"] = watch_summary(result)

        return result

    def describe(self, question: str | None = None) -> str:
        """The vision model, for pictures only (photos, images, charts). Use screen.read for text and buttons."""

        from riya.local.vision import VisionModel

        path = self.shot()

        try:
            with open(path, "rb") as file:
                png = file.read()

        finally:
            os.remove(path)

        return (self._vision or VisionModel()).describe(png, question)

    # -- doing --------------------------------------------------------------------------

    def _settle(self, before: dict, expect: str = "") -> dict:
        self._sleep(SETTLE)
        after = self.snapshot(everything=True)
        change = difference(before, after)

        if expect:
            blob = " ".join(after.get("text", []) + [f.get("value", "") for f in after.get("fields", [])] + [after.get("window", "")]).lower()
            change["verified"] = expect.lower() in blob

        else:
            change["verified"] = change["changed"]

        change["window"] = after.get("window", "")

        return change

    def pointer_click(self, x: int, y: int, button: str = "left", times: int = 1) -> dict:
        return self.helper("input", {"steps": [{"k": "click", "x": x, "y": y, "button": button, "times": times}]})

    def click(self, name: str, window: str = "", expect: str = "", button: str = "left", double: bool = False) -> dict:
        wanted = canonical(name)
        before = self.snapshot(everything=True)
        args = {"name": wanted, "window": window, "pointer": button != "left" or double}
        result = self.helper("click", args)
        how = result.get("how", "")

        if not result.get("ok") and result.get("box"):
            box = result["box"]
            self.pointer_click(box[0] + box[2] // 2, box[1] + box[3] // 2, button, 2 if double else 1)
            how, result["ok"] = "pointer", True

        if not result.get("ok"):
            where = self.ocr_locate(wanted) or self.vision_locate(wanted)

            if where is None:
                raise EyesError(f"I can't see '{name}' on the screen" + (f" (closest: '{result['best']}')" if result.get("best") else "") + ".")

            self.pointer_click(where[0], where[1], button, 2 if double else 1)
            how = "pointer (found by reading the picture)"

        change = self._settle(before, expect)

        return {"clicked": result.get("matched", name), "how": how, **change}

    def ocr_locate(self, name: str):
        """Centre of the best OCR match for `name`, in screen pixels, or None."""

        from riya.eyes.helper import score

        path = self.shot()

        try:
            lines = self.ocr(path)
            scale = self._scale(path)

        finally:
            try:
                os.remove(path)
            except OSError:
                pass

        best = max(lines, key=lambda line: score(name, line["text"]), default=None)

        if best is None or score(name, best["text"]) < 0.7:
            return None

        x, y, w, h = best["box"]

        return round((x + w / 2) * scale), round((y + h / 2) * scale)

    def vision_locate(self, name: str):
        """Last resort: ask the vision model where `name` is on a (downscaled) screenshot. Screen pixels, or None."""

        path = None

        try:
            from riya.local.vision import VisionModel, png_size

            path = self.shot()

            with open(path, "rb") as file:
                png = file.read()

            point = (self._vision or VisionModel()).locate(png, name)

            if point is None:
                return None

            width, height = png_size(png)
            scale = self._scale(path)

            return round(point[0] * width * scale), round(point[1] * height * scale)

        except Exception:
            return None

        finally:
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass

    def _scale(self, path: str) -> float:
        """Logical screen pixels per screenshot pixel (1.0 unless the display is scaled)."""

        try:
            from PIL import Image

            width = Image.open(path).size[0]
            logical = self.helper("tree", {"windows_only": True}).get("screen", [width])[0]

            return logical / width if width else 1.0

        except Exception:
            return 1.0

    def type(self, text: str, into: str = "", window: str = "", expect: str = "", append: bool = False) -> dict:
        before = self.snapshot(everything=True)
        how = ""

        if into:
            result = self.helper("settext", {"name": into, "text": text, "window": window, "append": append})

            if not result.get("ok"):
                # not an editable field by name: click it, then type with the keyboard
                try:
                    self.click(into, window)

                except EyesError as error:
                    raise EyesError(f"I can't find a place called '{into}' to type into.") from error

                self.helper("input", {"steps": [{"k": "type", "text": text}]})
                how = "keyboard"

            else:
                how = result["how"]

        else:
            self.to_window(window)
            before = self.snapshot(everything=True)

            focused = [f for f in before.get("fields", []) if f.get("focused")]

            if not focused:
                raise EyesError("Nothing has the keyboard. Say where to type (for example: into the search box).")

            self.helper("input", {"steps": [{"k": "type", "text": text}]})
            how = "keyboard"

        change = self._settle(before, expect or text.strip()[:40])

        return {"typed": text if len(text) < 80 else text[:77] + "...", "how": how, **change}

    def to_window(self, window: str) -> None:
        """Bring the named window forward before keys are sent to it (keys always go to whatever has the focus)."""

        if window:
            self.window("focus", window)
        else:
            self.yield_focus()

    def key(self, combo: str, expect: str = "", window: str = "") -> dict:
        self.to_window(window)
        before = self.snapshot(everything=True)
        self.helper("input", {"steps": [{"k": "key", "combo": combo}]})

        return {"pressed": combo, **self._settle(before, expect)}

    def scroll(self, direction: str = "down", amount: int = 3, expect: str = "", window: str = "") -> dict:
        direction = direction.lower().strip()
        self.to_window(window)

        if direction not in ("down", "up", "left", "right", "top", "bottom"):
            raise EyesError("direction must be up, down, left, right, top or bottom")

        before = self.snapshot(everything=True)
        keys = {"top": "ctrl+Home", "bottom": "ctrl+End", "left": "Left", "right": "Right"}
        amount = max(1, min(int(amount), 20))

        if direction in keys:
            steps = [{"k": "key", "combo": keys[direction]}] * (1 if direction in ("top", "bottom") else amount)

        else:
            steps = [{"k": "key", "combo": "Page_Down" if direction == "down" else "Page_Up"}] * amount

        self.helper("input", {"steps": steps})

        return {"scrolled": f"{direction} x{amount}", **self._settle(before, expect)}

    # -- windows ------------------------------------------------------------------------

    def windows(self) -> list:
        raw = self.helper("tree", {"windows_only": True})

        return [{"title": w["title"], "app": w["app"], "active": w["active"], "minimised": w["minimized"]}
                for w in raw.get("windows", []) if (w["title"] or w["app"]) and w["app"] not in OWN_APPS]

    def window(self, op: str, title: str = "") -> dict:
        if op not in ("focus", "close", "minimise", "maximise", "restore"):
            raise EyesError("op must be focus, close, minimise, maximise or restore")

        if not title:
            self.yield_focus()

        before = self.windows()
        result = self.helper("winop", {"op": op, "title": title}, 40)

        if not result.get("ok") and result.get("reason") == "needs keys":
            # a window that offers no actions of its own: bring it forward, then press its shortcut
            if not result.get("active"):
                focus = self.helper("winop", {"op": "focus", "title": title}, 40)

                if not focus.get("ok"):
                    raise EyesError(f"I couldn't bring '{title or 'that window'}' forward: {focus.get('reason', 'unknown')}.")

            combo = {"close": "alt+F4", "minimise": "super+h", "maximise": "super+Up", "restore": "super+Down"}.get(op)

            if combo is None:
                result = {"ok": True, "how": "already in front", "window": result.get("window", title)}

            else:
                self.helper("input", {"steps": [{"k": "key", "combo": combo}]})
                result = {"ok": True, "how": combo, "window": result.get("window", title)}

        if result.get("reason") == "ambiguous":
            raise EyesError(f"More than one window matches '{title}': " + "; ".join(f"'{c[:50]}'" for c in result.get("choices", [])) + ". Say which one.")

        if not result.get("ok"):
            raise EyesError(f"I can't find a window called '{title}'." if result.get("reason") == "no such window"
                            else f"That didn't work: {result.get('reason', 'unknown')}.")

        self._sleep(0.5)
        after = self.windows()
        target = result.get("window", title)
        verified = True

        if op == "close":
            verified = sum(1 for w in after if w["title"] == target) < sum(1 for w in before if w["title"] == target)

        elif op == "minimise":
            verified = any(w["title"] == target and w["minimised"] for w in after)

        elif op == "focus":
            verified = any(w["title"] == target and w["active"] for w in after)

        return {"window": target, "did": op, "how": result.get("how", ""), "verified": verified,
                "active_now": next((w["title"] for w in after if w["active"]), "")}

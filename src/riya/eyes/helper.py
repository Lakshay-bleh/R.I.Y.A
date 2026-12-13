"""The desktop helper: one short-lived process that talks to the Linux desktop.

It is run with a Python that can import `gi` (the system Python; the OCR engine lives in the
same environment) and prints one JSON document. RIYA's own process never imports gi or torch, so
the daemon stays small: this helper starts, does one thing and exits, freeing its memory.

    python helper.py shot   '{"path": "/tmp/x.png"}'
    python helper.py tree   '{"all": false}'
    python helper.py click  '{"name": "Log in"}'
    python helper.py settext '{"name": "search", "text": "hello"}'
    python helper.py winop  '{"op": "close", "title": "Calculator"}'
    python helper.py input  '{"steps": [{"k": "key", "combo": "ctrl+l"}]}'
    python helper.py ocr    '{"path": "/tmp/x.png"}'

Wayland rules this works around: windows cannot be screenshotted or poked by ordinary programs,
so the picture comes from the screenshot portal, buttons are pressed through the accessibility
tree (AT-SPI), and the keyboard and pointer are driven through GNOME's remote-desktop interface
(no permission prompt for the user's own session).
"""

from __future__ import annotations

import difflib
import json
import warnings
import os
import re
import sys
import time

warnings.filterwarnings("ignore")
ELEMENT_LIMIT = 400
TEXT_LIMIT = 160
WINDOW_ROLES = {"frame", "window", "dialog", "alert", "file chooser", "document frame"}
CLICK_ROLES = {"push button", "toggle button", "check box", "radio button", "menu item", "check menu item", "radio menu item",
               "link", "combo box", "page tab", "list item", "slider", "spin button", "switch", "tree item", "tab",
               "icon", "menu", "tool bar button", "button", "table cell", "option"}
FIELD_ROLES = {"entry", "text", "password text", "terminal", "document text", "document web", "search box", "spin button", "combo box"}
TEXT_ROLES = {"label", "heading", "paragraph", "static", "text", "list item", "table cell", "title bar", "caption", "section", "link"}
CLICK_ACTIONS = ("click", "press", "activate", "jump", "toggle", "select", "open", "check", "switch", "expand or contract",
                 "default.activate", "clicked")
NOISE = {"the", "a", "an", "button", "field", "box", "icon", "link", "menu", "tab", "text", "input", "bar", "on", "in", "my"}
FIELD_WORDS = {"field", "box", "bar", "input", "entry", "search"}


def out(data) -> None:
    sys.stdout.write(json.dumps(data, ensure_ascii=False))
    sys.stdout.flush()


def out_line(data) -> None:
    sys.stdout.write(json.dumps(data, ensure_ascii=False) + "\n")
    sys.stdout.flush()


# ------------------------------------------------------------------------------- names


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"\w+", (text or "").lower()) if w not in NOISE]


def score(query: str, name: str) -> float:
    """How well an on-screen name matches what was asked for (0 to 1)."""

    q, n = (query or "").strip().lower(), (name or "").strip().lower()

    if not q or not n:
        return 0.0

    if q == n:
        return 1.0

    qw, nw = words(q), words(n)

    if qw and qw == nw:
        return 0.97

    if qw and all(w in nw for w in qw):
        return 0.9 - 0.1 * min(1.0, (len(nw) - len(qw)) / 8)

    if q in n or n in q:
        return 0.8 if len(n) >= 3 else 0.5

    return difflib.SequenceMatcher(None, " ".join(qw) or q, " ".join(nw) or n).ratio() * 0.85


# ------------------------------------------------------------------------------- AT-SPI


def atspi():
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi

    return Atspi


def enable_accessibility() -> None:
    """Ask apps (Chrome, Electron) to expose their pages to the accessibility tree."""

    try:
        from gi.repository import Gio, GLib

        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        bus.call_sync("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties", "Set",
                      GLib.Variant("(ssv)", ("org.a11y.Status", "IsEnabled", GLib.Variant("b", True))),
                      None, Gio.DBusCallFlags.NONE, 2000, None)

    except Exception:
        pass


def states_of(node) -> set[str]:
    try:
        return {s.value_nick for s in node.get_state_set().get_states()}

    except Exception:
        return set()


def extents(node, A):
    try:
        comp = node.get_component_iface()

        if comp is None:
            return None

        e = comp.get_extents(A.CoordType.SCREEN)

        if e.width <= 0 or e.height <= 0 or e.x < -10000:
            return None

        return [e.x, e.y, e.width, e.height]

    except Exception:
        return None


def actions_of(node) -> list[str]:
    try:
        ac = node.get_action_iface()

        if ac is None:
            return []

        return [ac.get_action_name(i) for i in range(ac.get_n_actions())]

    except Exception:
        return []


def text_of(node, limit: int = TEXT_LIMIT) -> str:
    try:
        Atspi = atspi()
        ti = node.get_text_iface()

        if ti is not None:
            n = ti.get_character_count()

            if n:
                return Atspi.Text.get_text(ti, 0, min(n, limit)).replace("\n", " ").strip()

    except Exception:
        pass

    return ""


def children(node):
    try:
        for i in range(node.get_child_count()):
            child = node.get_child_at_index(i)

            if child is not None:
                yield i, child

    except Exception:
        return


class Walker:
    """Walks one window of the accessibility tree into flat lists."""

    def __init__(self, A, limit: int = ELEMENT_LIMIT):
        self.A, self.limit, self.count = A, limit, 0
        self.elements: list[dict] = []
        self.lines: list[str] = []
        self.items: list[dict] = []  # the same text lines, each with its box on the screen

    def walk(self, node, path, depth=0, parent_name="") -> None:
        if depth > 40 or self.count > self.limit * 6:
            return

        self.count += 1
        role = node.get_role_name() or ""
        name = (node.get_name() or "").strip()
        st = states_of(node)

        if "showing" not in st and role not in ("menu", "application") and depth > 1:
            return

        interesting = role in CLICK_ROLES or role in FIELD_ROLES
        acts = actions_of(node) if (interesting or role == "panel" or role == "label") else []
        can_click = any(a in CLICK_ACTIONS or a.endswith(".activate") for a in acts)
        editable = "editable" in st or role in ("entry", "password text", "terminal")

        if role in FIELD_ROLES and (editable or role in ("entry", "password text", "terminal", "document text", "document web")):
            if len(self.elements) < self.limit:
                self.elements.append({"path": path, "role": role, "name": name or text_of(node, 40), "value": text_of(node) if role != "password text" else "",
                                      "box": extents(node, self.A), "field": True, "focused": "focused" in st})

        elif (role in CLICK_ROLES or can_click) and (name or text_of(node, 60)) and role not in ("label",):
            if len(self.elements) < self.limit and name != parent_name:
                self.elements.append({"path": path, "role": role, "name": name or text_of(node, 60), "box": extents(node, self.A),
                                      "checked": "checked" in st or "pressed" in st or None, "selected": "selected" in st or None,
                                      "enabled": "enabled" in st or "sensitive" in st})

        elif role in TEXT_ROLES or role in ("label", "heading", "paragraph", "static"):
            line = name or text_of(node)

            if line and line != parent_name and len(self.lines) < 400:
                self.lines.append(line[:TEXT_LIMIT])
                self.items.append({"text": line[:TEXT_LIMIT], "role": role, "box": extents(node, self.A)})

        for index, child in children(node):
            self.walk(child, path + [index], depth + 1, name if role in CLICK_ROLES else "")


def app_list(A):
    desktop = A.get_desktop(0)

    for i, app in children(desktop):
        yield i, app


OWN_APPS = {"gtk_view.py"}  # RIYA's own popup


def windows(A, include_shell=False, include_own=False):
    """Every top-level window: {app, title, active, minimized, path, node}."""

    found = []

    for ai, app in app_list(A):
        app_name = (app.get_name() or "").strip()

        if app_name in ("gnome-shell", "") and not include_shell:
            continue

        if app_name in OWN_APPS and not include_own:
            continue

        for wi, win in children(app):
            role = win.get_role_name() or ""

            if role not in WINDOW_ROLES:
                continue

            st = states_of(win)
            found.append({"app": app_name, "title": (win.get_name() or "").strip(), "active": "active" in st,
                          "minimized": "iconified" in st, "showing": "showing" in st or "visible" in st,
                          "path": [ai, wi], "node": win, "role": role, "modal": "modal" in st})

    return found


def node_at(A, path):
    node = A.get_desktop(0)

    for index in path:
        node = node.get_child_at_index(index)

        if node is None:
            return None

    return node


LAST_ACTIVE = os.path.expanduser("~/.riya/tmp/last_active_window.json")


def remember_active(wins) -> str:
    """The window the person was last in, other than RIYA's own popup. When the popup (or nothing) has the
    focus, this is what 'the screen' means: reading must never press Alt+Tab to find it."""

    active = next((w for w in wins if w["active"]), None)

    try:
        if active:
            os.makedirs(os.path.dirname(LAST_ACTIVE), exist_ok=True)

            with open(LAST_ACTIVE, "w") as file:
                json.dump({"title": active["title"], "app": active["app"]}, file)

            return active["title"]

        with open(LAST_ACTIVE) as file:
            return json.load(file).get("title", "")

    except Exception:
        return ""


BROWSERS = ("chrome", "chromium", "firefox", "brave", "edge", "opera", "vivaldi")


def is_browser(win) -> bool:
    return any(b in (win["app"] or "").lower() for b in BROWSERS)


def cmd_tree(args: dict) -> dict:
    A = atspi()
    enable_accessibility()
    wins = windows(A, bool(args.get("shell")), bool(args.get("windows_only")))
    which = args.get("window", "")
    chosen = []

    if args.get("windows_only"):
        return {"windows": [{k: v for k, v in w.items() if k != "node"} for w in wins], "elements": [], "text": [], "screen": screen_size()}

    last = remember_active(wins)

    for win in wins:
        if which:
            if score(which, win["title"]) >= 0.6 or score(which, win["app"]) >= 0.6:
                chosen.append(win)

        elif win["active"] or args.get("all"):
            chosen.append(win)

    if not chosen and not which:
        shown = [w for w in wins if w["showing"] and not w["minimized"]]
        chosen = ([w for w in shown if last and w["title"] == last] or shown)[:1]

    result = {"windows": [], "elements": [], "text": [], "text_items": []}

    for win in wins:
        result["windows"].append({k: v for k, v in win.items() if k != "node"})

    for win in chosen:
        walker = Walker(A)
        walker.walk(win["node"], list(win["path"]), 1)
        result["elements"] += [dict(e, window=win["title"]) for e in walker.elements]
        result["text"] += walker.lines
        result["text_items"] += [dict(i, window=win["title"]) for i in walker.items]

    result["browser"] = bool(chosen) and is_browser(chosen[0])
    result["screen"] = screen_size()

    return result


def frame_items(tree: dict) -> dict:
    """One frame: every element and text line of the read window, keyed so two frames can be compared."""

    items = {}

    for e in tree.get("elements", []):
        key = (e["role"], e["name"], tuple(e["box"]) if e.get("box") else None, e.get("value", ""))
        items[key] = {"role": e["role"], "name": e["name"], "box": e.get("box"), **({"value": e["value"]} if e.get("value") else {})}

    for t in tree.get("text_items", []):
        key = ("text", t["text"], tuple(t["box"]) if t.get("box") else None, "")
        items[key] = {"role": "text", "name": t["text"], "box": t.get("box")}

    return items


def cmd_frames(args: dict) -> dict:
    """Follow the screen like a video, without a picture: a few accessibility snapshots per second, keeping only the
    frames where something changed (what appeared, what went, each with its pixel box). Quiet and low priority."""

    try:
        os.nice(10)

    except Exception:
        pass

    seconds = min(max(float(args.get("seconds", 10)), 1), 60)
    fps = min(max(float(args.get("fps", 4)), 0.5), 8)
    keep = int(args.get("max_frames", 60))
    per_frame = int(args.get("per_frame", 30))
    started = time.time()
    previous, frames, looked, window = None, [], 0, ""

    while time.time() - started < seconds:
        tick = time.time()
        tree = cmd_tree({"window": args.get("window", "")})
        looked += 1
        now = frame_items(tree)
        active = next((w["title"] for w in tree["windows"] if w["active"]), "") or window

        if previous is None:
            window = active
            frames.append({"t": 0.0, "window": window, "first": True, "count": len(now),
                           "added": list(now.values())[:per_frame]})

        else:
            added = [v for k, v in now.items() if k not in previous]
            gone = [v for k, v in previous.items() if k not in now]
            moved = bool(added or gone)

            if moved or active != window:
                window = active
                bulk = len(added) + len(gone) > per_frame * 2
                frames.append({"t": round(time.time() - started, 2), "window": window, "count": len(now), "bulk": bulk,
                               "added": added[:per_frame], "removed": [] if bulk else gone[:per_frame]})

        previous = now

        if len(frames) >= keep:
            break

        time.sleep(max(0.0, 1.0 / fps - (time.time() - tick)))

    return {"frames": frames, "looked": looked, "seconds": round(time.time() - started, 1), "fps": round(looked / max(time.time() - started, 0.1), 1)}


def pick(A, name: str, args: dict, field: bool = False):
    """The best (score, path, node, info) for `name` in the wanted window(s), or None."""

    enable_accessibility()
    wins = windows(A)
    which = args.get("window", "")
    best = None

    for win in wins:
        if which:
            if max(score(which, win["title"]), score(which, win["app"])) < 0.6:
                continue

        elif not (win["active"] or args.get("anywhere")) and not win["showing"]:
            continue

        if win["minimized"]:
            continue

        walker = Walker(A, 1500)
        walker.walk(win["node"], list(win["path"]), 1)
        bonus = 0.05 if win["active"] else 0.0

        for el in walker.elements:
            if field and not el.get("field"):
                continue

            s = score(name, el["name"]) + bonus

            if field and el.get("focused"):
                s += 0.03

            if el.get("role") in ("check box", "radio button", "toggle button", "switch", "push button", "link") and not field:
                s += 0.01

            if best is None or s > best[0]:
                best = (s, el["path"], win, el)

    return best


def cmd_click(args: dict) -> dict:
    A = atspi()
    name = args.get("name", "")
    best = pick(A, name, args)

    if best is None or best[0] < 0.6:
        return {"ok": False, "reason": "not found", "best": best[3]["name"] if best else ""}

    _, path, win, el = best
    node = node_at(A, path)

    if node is None:
        return {"ok": False, "reason": "element went away"}

    acts = actions_of(node)
    ac = node.get_action_iface()
    chosen = next((i for i, a in enumerate(acts) if a in CLICK_ACTIONS), None)

    if chosen is None:
        chosen = next((i for i, a in enumerate(acts) if a.endswith(".activate")), None)

    if ac is not None and chosen is not None and not args.get("pointer"):
        ok = ac.do_action(chosen)

        return {"ok": bool(ok), "how": "accessibility:" + acts[chosen], "matched": el["name"], "role": el["role"], "score": round(best[0], 2)}

    box = el.get("box")

    if box and box[0] > 0 and box[1] > 0:
        return {"ok": False, "reason": "no action", "matched": el["name"], "role": el["role"], "box": box, "score": round(best[0], 2)}

    try:
        comp = node.get_component_iface()

        if comp is not None and comp.grab_focus():
            return {"ok": True, "how": "accessibility:focus", "matched": el["name"], "role": el["role"], "score": round(best[0], 2)}

    except Exception:
        pass

    return {"ok": False, "reason": "no action", "matched": el["name"], "role": el["role"]}


def cmd_settext(args: dict) -> dict:
    A = atspi()
    name, text = args.get("name", ""), args.get("text", "")
    best = pick(A, name, args, field=True) if name else None

    if best is None and not name:
        # the field that has the keyboard
        for win in windows(A):
            if not win["active"]:
                continue

            walker = Walker(A, 1500)
            walker.walk(win["node"], list(win["path"]), 1)

            for el in walker.elements:
                if el.get("field") and el.get("focused"):
                    best = (1.0, el["path"], win, el)

    if best is None or best[0] < 0.5:
        # a field with no label: the only one in the window
        wins = [w for w in windows(A) if w["active"]] or windows(A)[:1]

        if wins and not name.strip():
            return {"ok": False, "reason": "no field has the keyboard"}

        if wins:
            walker = Walker(A, 1500)
            walker.walk(wins[0]["node"], list(wins[0]["path"]), 1)
            fields = [e for e in walker.elements if e.get("field")]

            if len(fields) == 1:
                best = (0.55, fields[0]["path"], wins[0], fields[0])

    if best is None or best[0] < 0.5:
        return {"ok": False, "reason": "not found", "best": best[3]["name"] if best else ""}

    _, path, win, el = best
    node = node_at(A, path)
    editable = node.get_editable_text_iface() if node is not None else None

    if editable is None:
        return {"ok": False, "reason": "not editable", "matched": el["name"], "role": el["role"]}

    if args.get("append"):
        ti = node.get_text_iface()
        pos = ti.get_character_count() if ti is not None else 0
        ok = editable.insert_text(pos, text, len(text))

    else:
        ok = editable.set_text_contents(text)

    return {"ok": bool(ok), "how": "accessibility:set_text", "matched": el["name"], "role": el["role"], "value": text_of(node)}


def cmd_winop(args: dict) -> dict:
    A = atspi()
    op, title = args.get("op", ""), args.get("title", "")
    every = windows(A)
    wins = [w for w in every if w["showing"] or w["minimized"] or op == "focus"]

    if title:
        def rank(w):
            # a match on the window's own title beats a match on the app's name
            return max(score(title, w["title"]), 0.9 * score(title, w["app"]))

        ranked = sorted(wins, key=lambda w: -rank(w))
        wins = [w for w in ranked if rank(w) >= 0.6]

        if len(wins) > 1:
            top = rank(wins[0])
            tied = [w for w in wins if abs(rank(w) - top) < 0.001]

            if len(tied) > 1:
                active = [w for w in tied if w["active"]]

                if active:
                    wins = active + [w for w in wins if w not in active]

                elif op == "close":
                    return {"ok": False, "reason": "ambiguous", "choices": [w["title"] for w in tied][:6]}

    else:
        wins = [w for w in wins if w["active"]]

    if not wins:
        return {"ok": False, "reason": "no such window"}

    win = wins[0]
    node = win["node"]
    acts = actions_of(node)
    wanted = {"close": ("window.close", "close"), "minimise": ("window.minimize", "minimize"),
              "maximise": ("window.toggle-maximized", "maximize", "toggle-maximized"), "restore": ("window.toggle-maximized",)}.get(op, ())

    if wanted:
        ac = node.get_action_iface()

        for want in wanted:
            if want in acts and ac is not None:
                return {"ok": bool(ac.do_action(acts.index(want))), "how": "accessibility:" + want, "window": win["title"], "app": win["app"]}

    if op == "focus":
        if "active" in states_of(node):
            return {"ok": True, "how": "already active", "window": win["title"], "app": win["app"]}

        try:
            comp = node.get_component_iface()

            if comp is not None and comp.grab_focus():
                time.sleep(0.3)

                if "active" in states_of(win["node"]):
                    return {"ok": True, "how": "accessibility:focus", "window": win["title"], "app": win["app"]}

        except Exception:
            pass

        # Wayland lets nobody raise a window directly: use the Alt+Tab switcher, one more step each try.
        pointer = Pointer()
        apps = len({w["app"] for w in every}) + 1

        try:
            for tries in range(1, apps + 1):
                pointer.key(KEYSYMS["alt"], True)

                for _ in range(tries):
                    pointer.key(KEYSYMS["tab"], True)
                    pointer.key(KEYSYMS["tab"], False)
                    time.sleep(0.08)

                pointer.key(KEYSYMS["alt"], False)
                time.sleep(0.4)

                if "active" in states_of(win["node"]):
                    return {"ok": True, "how": f"alt+tab x{tries}", "window": win["title"], "app": win["app"]}

                if win["app"] in {w["app"] for w in windows(A) if w["active"]}:
                    # the right app, another of its windows: Alt+` steps through an app's windows
                    for _ in range(4):
                        pointer.combo("alt+grave")
                        time.sleep(0.3)

                        if "active" in states_of(win["node"]):
                            return {"ok": True, "how": "alt+grave", "window": win["title"], "app": win["app"]}

        finally:
            pointer.close()

        return {"ok": False, "reason": "could not bring it forward", "window": win["title"], "app": win["app"]}

    return {"ok": False, "reason": "needs keys", "window": win["title"], "app": win["app"], "active": win["active"]}


# ------------------------------------------------------------------------------- screenshots


def screen_size():
    try:
        from gi.repository import Gio, GLib

        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        state = bus.call_sync("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig", "org.gnome.Mutter.DisplayConfig",
                              "GetCurrentState", None, None, Gio.DBusCallFlags.NONE, 2000, None).unpack()
        monitors = state[1]
        modes = [m for mon in monitors for m in mon[1] if m[6].get("is-current")]
        logical = state[2]

        if logical:
            scale = logical[0][2]
            mode = modes[0]

            return [int(mode[1] / scale), int(mode[2] / scale)]

    except Exception:
        pass

    return [1920, 1080]


def cmd_grab(args: dict) -> dict:
    """One silent frame of the screen: GNOME Shell's screencast recorder for a moment, first frame out with ffmpeg.
    No camera-shutter sound, no flash (unlike the Screenshot portal). The recorder is tied to the caller's D-Bus
    connection, so this process keeps it open until the recording is stopped, which also avoids the
    'Screencast ended unexpectedly' notice."""

    import shutil
    import subprocess
    import tempfile
    from gi.repository import Gio, GLib

    ffmpeg = shutil.which("ffmpeg")

    if not ffmpeg:
        return {"ok": False, "reason": "ffmpeg is not installed"}

    folder = os.path.expanduser("~/.riya/tmp")
    os.makedirs(folder, exist_ok=True)
    handle, video = tempfile.mkstemp(prefix="riya-grab-", suffix=".webm", dir=folder)
    os.close(handle)
    os.remove(video)
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)

    def call(method, params=None):
        return bus.call_sync("org.gnome.Shell.Screencast", "/org/gnome/Shell/Screencast", "org.gnome.Shell.Screencast", method, params,
                             None, Gio.DBusCallFlags.NONE, 5000, None).unpack()

    try:
        started = call("Screencast", GLib.Variant("(sa{sv})", (video, {"framerate": GLib.Variant("i", 10), "draw-cursor": GLib.Variant("b", False)})))

        if not started or not started[0]:
            return {"ok": False, "reason": "the screen recorder is busy or not allowed"}

        time.sleep(float(args.get("seconds", 0.5)))

        try:
            call("StopScreencast")

        except Exception:
            pass

        time.sleep(0.1)

        if not os.path.exists(video) or not os.path.getsize(video):
            return {"ok": False, "reason": "the screen recorder wrote nothing"}

        done = subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-i", video, "-frames:v", "1", args["path"]], capture_output=True, timeout=20)

        if done.returncode != 0 or not os.path.exists(args["path"]):
            return {"ok": False, "reason": "could not take a frame out of the recording"}

        return {"ok": True, "path": args["path"], "method": "screencast", "silent": True}

    except Exception as error:
        return {"ok": False, "reason": f"{type(error).__name__}: {error}"[:160]}

    finally:
        try:
            os.remove(video)

        except OSError:
            pass


def cmd_shot(args: dict) -> dict:
    from gi.repository import Gio, GLib

    path = args["path"]
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    loop = GLib.MainLoop()
    result = {}
    token = "riya%d" % int(time.time() * 1000)
    sender = bus.get_unique_name()[1:].replace(".", "_")
    request = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"

    def done(_conn, _s, _p, _i, _sig, params):
        result["r"] = params.unpack()
        loop.quit()

    bus.signal_subscribe(None, "org.freedesktop.portal.Request", "Response", request, None, Gio.DBusSignalFlags.NONE, done)
    bus.call_sync("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Screenshot", "Screenshot",
                  GLib.Variant("(sa{sv})", ("", {"handle_token": GLib.Variant("s", token), "interactive": GLib.Variant("b", False)})),
                  None, Gio.DBusCallFlags.NONE, 8000, None)
    GLib.timeout_add(12000, loop.quit)
    loop.run()

    if "r" not in result or result["r"][0] != 0:
        return {"ok": False, "reason": "the screenshot portal refused"}

    source = result["r"][1]["uri"]

    if source.startswith("file://"):
        from urllib.parse import unquote

        source = unquote(source[7:])

    import shutil

    shutil.move(source, path)

    return {"ok": True, "path": path, "method": "portal", "silent": False}


# ------------------------------------------------------------------------------- OCR


def _ocr_reader(args: dict):
    import easyocr

    gpu = False

    try:
        import torch

        if torch.cuda.is_available() and not args.get("cpu"):
            free, _total = torch.cuda.mem_get_info()
            gpu = free > 2.5e9

    except Exception:
        pass

    folder = os.path.expanduser("~/.EasyOCR/model")

    return easyocr.Reader(["en"], gpu=gpu, model_storage_directory=folder, user_network_directory=os.path.expanduser("~/.EasyOCR/user_network"),
                          download_enabled=False, verbose=False), gpu


def _ocr_read(reader, gpu: bool, args: dict) -> dict:
    started = time.time()
    found = reader.readtext(args["path"], paragraph=False, canvas_size=int(args.get("canvas", 1280)), mag_ratio=1.0)
    lines = []

    for box, text, confidence in found:
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        lines.append({"text": text, "box": [int(min(xs)), int(min(ys)), int(max(xs) - min(xs)), int(max(ys) - min(ys))], "conf": round(float(confidence), 2)})

    return {"lines": lines, "gpu": gpu, "seconds": round(time.time() - started, 1)}


def cmd_ocr(args: dict) -> dict:
    reader, gpu = _ocr_reader(args)

    return _ocr_read(reader, gpu, args)


OCR_IDLE_SECONDS = 90


def serve_ocr() -> int:
    """A long-lived OCR worker: the model loads once (10+ seconds), then each picture takes about a second.
    One JSON request per line on stdin, one JSON answer per line on stdout; it exits after a quiet spell to give the memory back."""

    import select

    reader = gpu = None
    out_line({"ready": True})

    while True:
        ready, _w, _x = select.select([sys.stdin], [], [], OCR_IDLE_SECONDS)

        if not ready:
            return 0

        line = sys.stdin.readline()

        if not line:
            return 0

        try:
            args = json.loads(line)

            if reader is None:
                reader, gpu = _ocr_reader(args)

            out_line(_ocr_read(reader, gpu, args))

        except Exception as error:
            out_line({"ok": False, "error": f"{type(error).__name__}: {error}"})


# ------------------------------------------------------------------------------- input

KEYSYMS = {"ctrl": 0xFFE3, "control": 0xFFE3, "shift": 0xFFE1, "alt": 0xFFE9, "super": 0xFFEB, "win": 0xFFEB, "meta": 0xFFEB, "cmd": 0xFFEB,
           "enter": 0xFF0D, "return": 0xFF0D, "tab": 0xFF09, "esc": 0xFF1B, "escape": 0xFF1B, "backspace": 0xFF08, "delete": 0xFFFF, "del": 0xFFFF,
           "up": 0xFF52, "down": 0xFF54, "left": 0xFF51, "right": 0xFF53, "home": 0xFF50, "end": 0xFF57, "pageup": 0xFF55, "pagedown": 0xFF56,
           "space": 0x20, "insert": 0xFF63, "menu": 0xFF67, "capslock": 0xFFE5,
           "grave": 0x60, "slash": 0x2F, "backslash": 0x5C, "minus": 0x2D, "equal": 0x3D, "plus": 0x2B, "comma": 0x2C, "period": 0x2E, "semicolon": 0x3B,
           "apostrophe": 0x27, "bracketleft": 0x5B, "bracketright": 0x5D}
for n in range(1, 13):
    KEYSYMS[f"f{n}"] = 0xFFBD + n
BUTTONS = {"left": 272, "right": 273, "middle": 274}


def keysym(name: str) -> int:
    key = name.strip().lower()

    if key in KEYSYMS:
        return KEYSYMS[key]

    if len(name) == 1:
        code = ord(name)

        return code if code < 0x100 else 0x01000000 + code

    raise ValueError(f"unknown key '{name}'")


class Pointer:
    """A short remote-desktop session on the user's own desktop (no prompt: it is their session)."""

    RD = "org.gnome.Mutter.RemoteDesktop"
    SC = "org.gnome.Mutter.ScreenCast"

    def __init__(self):
        from gi.repository import Gio, GLib

        self.Gio, self.GLib = Gio, GLib
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.path = self.call(self.RD, "/org/gnome/Mutter/RemoteDesktop", self.RD, "CreateSession")[0]
        sid = self.call(self.RD, self.path, "org.freedesktop.DBus.Properties", "Get", ("org.gnome.Mutter.RemoteDesktop.Session", "SessionId"), "(ss)")[0]
        cast = self.call(self.SC, "/org/gnome/Mutter/ScreenCast", self.SC, "CreateSession", ({"remote-desktop-session-id": GLib.Variant("s", sid)},), "(a{sv})")[0]
        self.stream = self.call(self.SC, cast, "org.gnome.Mutter.ScreenCast.Session", "RecordMonitor", ("", {}), "(sa{sv})")[0]
        self.session = "org.gnome.Mutter.RemoteDesktop.Session"
        self.call(self.RD, self.path, self.session, "Start")

    def call(self, dest, path, iface, method, args=None, sig=None):
        body = self.GLib.Variant(sig, args) if sig else None

        return self.bus.call_sync(dest, path, iface, method, body, None, self.Gio.DBusCallFlags.NONE, 5000, None).unpack()

    def send(self, method, args, sig):
        self.call(self.RD, self.path, self.session, method, args, sig)

    def move(self, x, y):
        self.send("NotifyPointerMotionAbsolute", (self.stream, float(x), float(y)), "(sdd)")
        time.sleep(0.03)

    def click(self, x, y, button="left", times=1):
        self.move(x, y)

        for _ in range(times):
            self.send("NotifyPointerButton", (BUTTONS[button], True), "(ib)")
            self.send("NotifyPointerButton", (BUTTONS[button], False), "(ib)")
            time.sleep(0.05)

    def scroll(self, steps):
        self.send("NotifyPointerAxisDiscrete", (0, int(steps)), "(ui)")

    def key(self, sym, down):
        self.send("NotifyKeyboardKeysym", (int(sym), bool(down)), "(ub)")

    def combo(self, combo):
        parts = [p for p in re.split(r"\s*\+\s*", combo.strip()) if p] or [combo]
        syms = [keysym(p) for p in parts]

        for s in syms:
            self.key(s, True)

        time.sleep(0.03)

        for s in reversed(syms):
            self.key(s, False)

    def type(self, text):
        for ch in text:
            sym = KEYSYMS["enter"] if ch == "\n" else (KEYSYMS["tab"] if ch == "\t" else keysym(ch))
            shift = ch.isupper() or ch in '~!@#$%^&*()_+{}|:"<>?'

            if shift:
                self.key(KEYSYMS["shift"], True)

            self.key(sym, True)
            self.key(sym, False)

            if shift:
                self.key(KEYSYMS["shift"], False)

            time.sleep(0.012)

    def close(self):
        try:
            self.call(self.RD, self.path, self.session, "Stop")

        except Exception:
            pass


def cmd_input(args: dict) -> dict:
    pointer = Pointer()
    done = []

    try:
        for step in args["steps"]:
            kind = step["k"]

            if kind == "key":
                pointer.combo(step["combo"])

            elif kind == "type":
                pointer.type(step["text"])

            elif kind == "click":
                pointer.click(step["x"], step["y"], step.get("button", "left"), int(step.get("times", 1)))

            elif kind == "move":
                pointer.move(step["x"], step["y"])

            elif kind == "scroll":
                if "x" in step:
                    pointer.move(step["x"], step["y"])

                pointer.scroll(step["steps"])

            elif kind == "wait":
                time.sleep(float(step["seconds"]))

            done.append(kind)

    finally:
        pointer.close()

    return {"ok": True, "did": done}


COMMANDS = {"tree": cmd_tree, "click": cmd_click, "settext": cmd_settext, "winop": cmd_winop, "frames": cmd_frames, "grab": cmd_grab, "shot": cmd_shot, "ocr": cmd_ocr, "input": cmd_input}


def main(argv: list[str]) -> int:
    command = argv[1]

    if command == "ocr-serve":
        return serve_ocr()

    args = json.loads(argv[2]) if len(argv) > 2 else {}

    try:
        out(COMMANDS[command](args))

    except Exception as error:
        out({"ok": False, "error": f"{type(error).__name__}: {error}"})

        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

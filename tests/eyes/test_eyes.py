"""1.6 EYES + HANDS: reading the screen, acting on it, and checking the result (with a fake desktop helper)."""

import platform

import pytest

from riya.eyes import Eyes, EyesError
from riya.eyes import screen as screen_module
from riya.eyes.helper import score, words
from riya.eyes.screen import canonical, difference, render, run_helper, shape
from riya.tools.builtin.screen import create_screen_tools
from riya.wake.intents import match, say_screen

CALC = {
    "windows": [
        {"app": "gnome-calculator", "title": "Calculator", "active": True, "minimized": False},
        {"app": "Google Chrome", "title": "Docs - Chrome", "active": False, "minimized": False},
        {"app": "gtk_view.py", "title": "RIYA", "active": False, "minimized": False},
    ],
    "elements": [
        {"path": [1], "role": "text", "name": "", "value": "7+8", "field": True, "focused": True, "window": "Calculator"},
        {"path": [2], "role": "push button", "name": "7", "window": "Calculator", "enabled": True},
        {"path": [3], "role": "push button", "name": "+", "window": "Calculator", "enabled": True},
        {"path": [4], "role": "toggle button", "name": "Advanced", "checked": True, "window": "Calculator"},
    ],
    "text": ["7+8", "=", "15", "7+8"],
    "screen": [1920, 1080],
}


class FakeDesktop:
    """Answers the helper's commands from a list of canned screens, one per `tree` call."""

    def __init__(self, screens=None, clicks=None, texts=None):
        self.screens = list(screens or [CALC])
        self.clicks = clicks if clicks is not None else [{"ok": True, "how": "accessibility:click", "matched": "7"}]
        self.texts = texts if texts is not None else [{"ok": True, "how": "accessibility:set_text", "matched": "Search"}]
        self.calls = []

    def __call__(self, command, args=None, timeout=30):
        self.calls.append((command, args))

        if command == "tree":
            return self.screens.pop(0) if len(self.screens) > 1 else self.screens[0]

        if command == "click":
            return self.clicks.pop(0) if len(self.clicks) > 1 else self.clicks[0]

        if command == "settext":
            return self.texts.pop(0) if len(self.texts) > 1 else self.texts[0]

        if command == "winop":
            return self.windows_result(args)

        if command == "grab":
            return {"ok": True, "path": args["path"]}

        return {"ok": True}

    def windows_result(self, args):
        return {"ok": True, "how": "accessibility:window.close", "window": "Calculator"}

    def of(self, command):
        return [a for c, a in self.calls if c == command]


def with_screen(**changes):
    screen = dict(CALC)
    screen.update(changes)

    return screen


def eyes_for(desktop):
    return Eyes(helper=desktop, sleep=lambda s: None)


# -- matching and views --------------------------------------------------------------------


def test_names_match_fuzzily_and_exact_beats_loose():
    assert score("log in", "Log in") == 1.0
    assert score("the search box", "Search") > 0.8
    assert score("Log in", "Sign up") < 0.6
    assert score("save", "Save as...") > score("save", "Save all my work to the cloud")
    assert words("click the Log in button") == ["click", "log"]


def test_spoken_button_names_become_symbols():
    assert [canonical(n) for n in ("plus", "seven", "Equals", "Save")] == ["+", "7", "=", "Save"]


def test_view_is_compact_and_skips_the_popup():
    view = shape(CALC)
    assert view["window"] == "Calculator" and view["app"] == "gnome-calculator"
    assert all("RIYA" not in w for w in view["open_windows"])
    assert view["fields"][0]["value"] == "7+8"
    assert {"name": "Advanced", "role": "toggle button", "checked": True} in view["clickable"]
    assert view["text"] == ["7+8", "=", "15"]
    assert "Window: Calculator" in render(view)


def test_difference_reports_what_changed_and_nothing_when_same():
    before, after = shape(CALC), shape(with_screen(text=["7+8", "=", "15", "Done"],
                                                    elements=[dict(CALC["elements"][0], value="15")] + CALC["elements"][1:]))
    change = difference(before, after)
    assert change["changed"] and "new on screen: Done" in change["what"][-1]
    assert any("field" in line and "15" in line for line in change["what"])
    assert difference(before, shape(CALC)) == {"changed": False, "what": [], "new_text": []}


# -- reading ---------------------------------------------------------------------------------


def test_read_uses_the_accessibility_tree_and_skips_ocr_when_it_has_enough():
    desktop = FakeDesktop()
    view = eyes_for(desktop).read()
    assert view["source"] == "accessibility" and "Calculator" in view["summary"]
    assert not desktop.of("ocr")


def test_read_adds_ocr_when_the_page_exposes_nothing():
    thin = {"windows": [{"app": "Google Chrome", "title": "Docs", "active": True, "minimized": False}], "elements": [], "text": []}

    class D(FakeDesktop):
        def __call__(self, command, args=None, timeout=30):
            if command == "ocr":
                return {"lines": [{"text": "Welcome back", "box": [10, 10, 80, 20]}, {"text": "Log in", "box": [100, 200, 60, 20]}]}

            return super().__call__(command, args, timeout)

    view = eyes_for(D(screens=[thin])).read()
    assert view["source"] == "ocr" and view["ocr_text"] == ["Welcome back", "Log in"]
    assert "Seen on the picture" in view["summary"]


def test_describe_uses_the_vision_model_on_a_screenshot(tmp_path):
    seen = {}

    class Vision:
        def describe(self, png, question=None):
            seen["png"], seen["q"] = png, question

            return "a cat"

    class D(FakeDesktop):
        def __call__(self, command, args=None, timeout=30):
            if command == "grab":
                open(args["path"], "wb").write(b"\x89PNGdata")

            return super().__call__(command, args, timeout)

    assert Eyes(helper=D(), vision=Vision()).describe("what animal?") == "a cat"
    assert seen == {"png": b"\x89PNGdata", "q": "what animal?"}


# -- acting ----------------------------------------------------------------------------------


def test_click_by_accessibility_action_and_verifies_the_change():
    after = with_screen(elements=[dict(CALC["elements"][0], value="7")] + CALC["elements"][1:], text=["7"])
    desktop = FakeDesktop(screens=[CALC, after])
    result = eyes_for(desktop).click("seven")
    assert result["how"] == "accessibility:click" and result["changed"] and result["verified"]
    assert desktop.of("click")[0]["name"] == "7"
    assert not desktop.of("input")


def test_click_reports_when_nothing_changed():
    result = eyes_for(FakeDesktop()).click("7")
    assert result["changed"] is False and result["verified"] is False


def test_click_expect_text_is_checked():
    after = with_screen(text=["7+8", "=", "15"])
    assert eyes_for(FakeDesktop(screens=[CALC, after])).click("equals", expect="15")["verified"] is True
    assert eyes_for(FakeDesktop(screens=[CALC, after])).click("equals", expect="99")["verified"] is False


def test_click_falls_back_to_the_elements_box_then_to_reading_the_picture(monkeypatch):
    desktop = FakeDesktop(clicks=[{"ok": False, "reason": "no action", "box": [100, 200, 40, 20], "matched": "Link"}])
    result = eyes_for(desktop).click("Link")
    assert result["how"] == "pointer" and desktop.of("input")[0]["steps"][0]["x"] == 120

    desktop = FakeDesktop(clicks=[{"ok": False, "reason": "not found"}])
    eyes = eyes_for(desktop)
    monkeypatch.setattr(eyes, "ocr_locate", lambda name: (300, 400))
    result = eyes.click("Log in")
    assert "reading the picture" in result["how"] and desktop.of("input")[0]["steps"][0]["y"] == 400

    monkeypatch.setattr(eyes, "ocr_locate", lambda name: None)

    with pytest.raises(EyesError, match="can't see 'Log in'"):
        eyes.click("Log in")


def test_ocr_locate_scales_to_the_screen(monkeypatch, tmp_path):
    PIL = pytest.importorskip("PIL.Image")
    picture = tmp_path / "s.png"
    PIL.new("RGB", (3840, 2160)).save(picture)

    class D(FakeDesktop):
        def __call__(self, command, args=None, timeout=30):
            if command == "grab":
                import shutil

                shutil.copy(picture, args["path"])

                return {"ok": True}

            if command == "ocr":
                return {"lines": [{"text": "Log in", "box": [1000, 600, 200, 100]}, {"text": "Sign up", "box": [0, 0, 10, 10]}]}

            return super().__call__(command, args, timeout)

    # a 3840-wide picture on a 1920-wide logical screen: pixels are halved
    assert eyes_for(D()).ocr_locate("log in") == (550, 325)


def test_type_into_a_named_field_verifies_the_text():
    after = with_screen(elements=[{"path": [1], "role": "entry", "name": "Search", "value": "hello", "field": True, "window": "Calculator"}])
    result = eyes_for(FakeDesktop(screens=[CALC, after])).type("hello", into="search box")
    assert result["how"] == "accessibility:set_text" and result["verified"]


def test_type_without_a_field_that_has_the_keyboard_refuses():
    no_focus = with_screen(elements=[{"path": [1], "role": "entry", "name": "Search", "value": "", "field": True, "focused": False, "window": "Calculator"}])

    with pytest.raises(EyesError, match="Nothing has the keyboard"):
        eyes_for(FakeDesktop(screens=[no_focus])).type("hello")


def test_type_falls_back_to_click_then_keyboard():
    desktop = FakeDesktop(texts=[{"ok": False, "reason": "not editable"}])
    result = eyes_for(desktop).type("hi", into="Name")
    assert result["how"] == "keyboard" and desktop.of("input")[-1]["steps"] == [{"k": "type", "text": "hi"}]


def test_scroll_and_keys_go_through_the_keyboard():
    desktop = FakeDesktop()
    eyes = eyes_for(desktop)
    eyes.scroll("down", 2)
    assert desktop.of("input")[0]["steps"] == [{"k": "key", "combo": "Page_Down"}] * 2
    eyes.scroll("bottom")
    assert desktop.of("input")[1]["steps"] == [{"k": "key", "combo": "ctrl+End"}]
    eyes.key("ctrl+l")
    assert desktop.of("input")[2]["steps"] == [{"k": "key", "combo": "ctrl+l"}]

    with pytest.raises(EyesError):
        eyes.scroll("sideways")


def test_popup_gives_the_keyboard_back_before_keys():
    popup_active = {"windows": [{"app": "gtk_view.py", "title": "RIYA", "active": True, "minimized": False}], "elements": [], "text": []}
    desktop = FakeDesktop(screens=[popup_active, CALC])
    eyes_for(desktop).key("ctrl+l")
    first_keys = desktop.of("input")[0]["steps"][0]["combo"]
    assert first_keys == "alt+Tab"


# -- windows ---------------------------------------------------------------------------------


def window_screens(before, after):
    mk = lambda titles, active="": {"windows": [{"app": "app", "title": t, "active": t == active, "minimized": False} for t in titles], "elements": [], "text": []}

    return [mk(*before), mk(*after)]


def test_close_window_is_verified_by_it_disappearing():
    desktop = FakeDesktop(screens=window_screens((["Calculator", "Notes"],), (["Notes"],)))
    result = eyes_for(desktop).window("close", "Calculator")
    assert result["verified"] and result["did"] == "close"


def test_window_without_its_own_actions_uses_focus_and_a_shortcut():
    class D(FakeDesktop):
        def windows_result(self, args):
            if args["op"] == "focus":
                return {"ok": True, "how": "alt+tab x1", "window": "Docs"}

            return {"ok": False, "reason": "needs keys", "window": "Docs", "app": "Google Chrome", "active": False}

    desktop = D(screens=window_screens((["Docs"], "Docs"), ([],)))
    result = eyes_for(desktop).window("close", "Docs")
    assert result["how"] == "alt+F4" and desktop.of("input")[0]["steps"][0]["combo"] == "alt+F4"
    assert [a["op"] for a in desktop.of("winop")] == ["close", "focus"]


def test_missing_window_is_a_plain_error():
    class D(FakeDesktop):
        def windows_result(self, args):
            return {"ok": False, "reason": "no such window"}

    with pytest.raises(EyesError, match="can't find a window called 'Nope'"):
        eyes_for(D()).window("focus", "Nope")


# -- tools and the helper process ------------------------------------------------------------


def test_screen_tools_are_registered_with_sensible_risk():
    tools = {t.name: t for t in create_screen_tools(eyes_for(FakeDesktop()))}
    assert {"screen.read", "screen.describe", "screen.click", "screen.type", "screen.scroll", "screen.key", "window.list",
            "window.focus", "window.close", "window.minimise", "window.maximise"} <= set(tools)
    assert tools["screen.read"].metadata["risk"] == "safe"
    assert tools["window.close"].metadata["risk"] == "dangerous" and tools["screen.key"].metadata["risk"] == "dangerous"
    assert tools["screen.click"].input_schema["required"] == ["name"]
    assert tools["screen.read"].handler()["window"] == "Calculator"


@pytest.mark.skipif(platform.system() == "Linux", reason="the Linux desktop is supported")
def test_other_systems_get_a_clear_message():
    with pytest.raises(EyesError, match="Linux desktop"):
        run_helper("tree")


def test_helper_failures_become_eyes_errors(monkeypatch):
    class Done:
        stdout, stderr = "", "boom"

    monkeypatch.setattr(screen_module.platform, "system", lambda: "Linux")
    monkeypatch.setattr(screen_module.subprocess, "run", lambda *a, **k: Done())

    with pytest.raises(EyesError, match="no answer"):
        run_helper("tree")

    class Err:
        stdout, stderr = '{"ok": false, "error": "AtspiError: no bus"}', ""

    monkeypatch.setattr(screen_module.subprocess, "run", lambda *a, **k: Err())

    with pytest.raises(EyesError, match="no bus"):
        run_helper("tree")


# -- voice -----------------------------------------------------------------------------------


def runner_for(answers):
    calls = []

    def run(tool, args):
        calls.append((tool, args))

        return answers[tool]

    run.calls = calls

    return run


@pytest.mark.parametrize("said, name", [
    ("what's on my screen", "read screen"), ("What is on the screen?", "read screen"), ("read this page", "read screen"),
    ("click Log in", "click"), ("click on the 7 button", "click"), ("press enter", "key"), ("tap Save", "click"),
    ("type hello into the search box", "type"), ("scroll down", "scroll"), ("scroll up a bit", "scroll"), ("go to the bottom of the page", "scroll"),
    ("close this window", "window close"), ("close the calculator window", "window close"), ("minimise this window", "window minimise"),
    ("switch to Chrome", "window focus"), ("focus the terminal", "window focus"),
    ("what's plugged in", "plugged in"), ("list audio outputs", "sound devices"), ("mute the mic", "mic off"), ("record five seconds", "record"),
    ("switch to headphones", "sound output"), ("switch the audio output to bluetooth", "sound output"),
])
def test_spoken_screen_and_sound_requests_are_fast_intents(said, name):
    assert match(said).name == name


@pytest.mark.parametrize("said", ["press play", "open youtube", "go to youtube", "write an email to Sam", "what time is it", "type"])
def test_other_requests_are_left_alone(said):
    found = match(said)
    assert found is None or found.name not in {"click", "type", "scroll", "window focus", "read screen"}


def test_type_keeps_the_case_of_what_was_said():
    runner = runner_for({"screen.type": {"verified": True, "what": ["field 'Search' now says 'Hello World'"]}})
    match('Please type "Hello World" into the search box').run(runner)
    assert runner.calls == [("screen.type", {"text": "Hello World", "into": "search box"})]


def test_spoken_answers_say_what_happened_and_admit_when_unsure():
    ok = runner_for({"screen.click": {"clicked": "7", "verified": True, "changed": True, "what": ["field 'text' now says '7'"]}})
    assert match("click 7").run(ok) == "Clicked 7. Now: field 'text' now says '7'."
    no = runner_for({"screen.click": {"clicked": "7", "verified": False, "changed": False, "what": []}})
    assert "could not see anything change" in match("click 7").run(no)
    closed = runner_for({"window.close": {"window": "Calculator", "verified": True}})
    assert match("close this window").run(closed) == "Closed Calculator."
    assert closed.calls == [("window.close", {})]
    unsure = runner_for({"window.close": {"window": "Calculator", "verified": False}})
    assert "cannot confirm" in match("close this window").run(unsure)


def test_say_screen_reads_a_few_lines():
    text = say_screen(shape(CALC))
    assert text.startswith("You are in Calculator.") and "7+8" in text and "Buttons: 7, +, Advanced." in text
    assert say_screen({"window": "", "text": [], "clickable": [], "ocr_text": ["Hello", "world"]}) == "I can read: Hello world."
    assert "can't read anything" in say_screen({})


def test_helper_key_names_become_keysyms():
    from riya.eyes.helper import keysym

    assert keysym("ctrl") == 0xFFE3 and keysym("Enter") == 0xFF0D and keysym("F5") == 0xFFC2 and keysym("a") == ord("a")
    assert keysym("é") == ord("é") and keysym("€") == 0x01000000 + ord("€")

    with pytest.raises(ValueError):
        keysym("nonsense")


def test_ambiguous_window_is_asked_about_not_guessed():
    class D(FakeDesktop):
        def windows_result(self, args):
            return {"ok": False, "reason": "ambiguous", "choices": ["Docs - Chrome", "Mail - Chrome"]}

    with pytest.raises(EyesError, match="More than one window matches 'chrome'.*'Docs - Chrome'; 'Mail - Chrome'. Say which one"):
        eyes_for(D()).window("close", "chrome")


def test_keys_can_name_the_window_they_are_for():
    desktop = FakeDesktop(screens=window_screens((["Notes"], "Calculator"), (["Notes"], "Notes")))
    eyes_for(desktop).key("ctrl+n", window="Notes")
    assert desktop.of("winop")[0] == {"op": "focus", "title": "Notes"}
    assert desktop.of("input")[0]["steps"] == [{"k": "key", "combo": "ctrl+n"}]


def test_vision_model_is_the_last_way_to_find_a_button(monkeypatch, tmp_path):
    class Vision:
        def locate(self, png, name):
            return (0.5, 0.25)

    class D(FakeDesktop):
        def __call__(self, command, args=None, timeout=30):
            if command == "grab":
                from PIL import Image

                Image.new("RGB", (200, 100)).save(args["path"])

            return super().__call__(command, args, timeout)

    pytest.importorskip("PIL")
    desktop = D(clicks=[{"ok": False, "reason": "not found"}])
    eyes = Eyes(helper=desktop, vision=Vision(), sleep=lambda s: None)
    monkeypatch.setattr(eyes, "ocr_locate", lambda name: None)
    monkeypatch.setattr(eyes, "_scale", lambda path: 2.0)
    assert eyes.click("Mystery")["how"].startswith("pointer")
    step = desktop.of("input")[0]["steps"][0]
    assert (step["x"], step["y"]) == (200, 50)


def test_vision_prefers_qwen_and_falls_back_to_moondream():
    from riya.local.vision import VisionModel, downscale

    class Client:
        def __init__(self, have):
            self.have, self.used = have, []

        def running(self):
            return True

        def has(self, name):
            return name in self.have

        def models(self):
            return [{"name": n, "size_gb": 1.0} for n in self.have]

        def chat(self, model, messages, **kw):
            self.used.append(model)

            return {"message": {"content": "ok"}}

    both = Client({"qwen3.5:4b-q4_K_M", "moondream:latest"})
    VisionModel(both).describe(b"\x89PNG\r\n\x1a\n")
    only = Client({"moondream:latest"})
    VisionModel(only).describe(b"\x89PNG\r\n\x1a\n")
    assert both.used == ["qwen3.5:4b-q4_K_M"] and only.used == ["moondream:latest"]
    assert downscale(b"not an image") == b"not an image"


def test_close_this_window_is_a_request_not_a_goodbye():
    from riya.wake.session import PopupSession

    assert not PopupSession._is_closer("close this window")
    assert not PopupSession._is_closer("Close the calculator window")
    assert PopupSession._is_closer("close") and PopupSession._is_closer("close it up, thanks")


# -- 1.18: silent eyes -----------------------------------------------------------------------

POINTER_COMMANDS = {"input", "click", "settext", "winop", "shot"}


def test_the_picture_is_taken_silently_and_the_shutter_portal_is_the_last_resort(tmp_path):
    class Silent(FakeDesktop):
        def __call__(self, command, args=None, timeout=30):
            self.calls.append((command, args))

            return {"ok": True, "method": "screencast", "silent": True} if command == "grab" else {"ok": True}

    desktop = Silent()
    eyes = eyes_for(desktop)
    eyes.shot(str(tmp_path / "a.png"))
    assert [c for c, _ in desktop.calls] == ["grab"] and eyes.capture == {"method": "screencast", "silent": True}

    class Broken(FakeDesktop):
        def __call__(self, command, args=None, timeout=30):
            self.calls.append((command, args))

            return {"ok": False, "reason": "recorder busy"} if command == "grab" else {"ok": True, "method": "portal"}

    desktop = Broken()
    eyes = eyes_for(desktop)
    eyes.shot(str(tmp_path / "b.png"))
    assert [c for c, _ in desktop.calls] == ["grab", "shot"] and eyes.capture["silent"] is False


def test_no_shutter_at_all_when_it_is_forbidden(monkeypatch, tmp_path):
    monkeypatch.setenv("RIYA_ALLOW_SHUTTER", "0")

    class Broken(FakeDesktop):
        def __call__(self, command, args=None, timeout=30):
            self.calls.append((command, args))

            return {"ok": False, "reason": "recorder busy"}

    desktop = Broken()

    with pytest.raises(EyesError, match="silently"):
        eyes_for(desktop).shot(str(tmp_path / "c.png"))

    assert "shot" not in [c for c, _ in desktop.calls]


def test_reading_never_touches_the_pointer_or_keys():
    desktop = FakeDesktop(screens=[with_screen(windows=[
        {"app": "gtk_view.py", "title": "RIYA", "active": True, "minimized": False}] + CALC["windows"][:2])])
    eyes = eyes_for(desktop)
    eyes.read()
    eyes.read("never")
    eyes.snapshot()
    eyes.snapshot(everything=True)
    eyes.windows()
    assert not [c for c, _ in desktop.calls if c in POINTER_COMMANDS]


def test_read_gives_every_element_and_line_its_pixel_box():
    screen = with_screen(
        elements=[{"path": [2], "role": "push button", "name": "7", "window": "Calculator", "enabled": True, "box": [10, 20, 30, 40]},
                  {"path": [1], "role": "entry", "name": "Search", "value": "", "field": True, "window": "Calculator", "box": [5, 6, 7, 8]}],
        text_items=[{"text": "Hello", "role": "heading", "box": [1, 2, 3, 4]}, {"text": "Hello", "role": "static", "box": [1, 2, 3, 4]}])
    view = eyes_for(FakeDesktop(screens=[screen])).read("never")
    assert view["clickable"][0]["box"] == [10, 20, 30, 40] and view["fields"][0]["box"] == [5, 6, 7, 8]
    assert view["text_at"] == [{"text": "Hello", "box": [1, 2, 3, 4]}]
    assert view["source"] == "accessibility"


CHROME_UI_ONLY = {"windows": [{"app": "Google Chrome", "title": "Docs - Google Chrome", "active": True, "minimized": False}],
                  "elements": [{"path": [i], "role": "push button", "name": f"b{i}", "window": "Docs", "box": [0, 0, 5, 5]} for i in range(8)],
                  "text": [], "browser": True, "screen": [1920, 1080]}
CHROME_WITH_PAGE = dict(CHROME_UI_ONLY, elements=CHROME_UI_ONLY["elements"] + [
    {"path": [99], "role": "document web", "name": "Docs", "value": "", "field": True, "window": "Docs", "box": [0, 100, 900, 900]}],
    text=["Quarterly report"], text_items=[{"text": "Quarterly report", "role": "heading", "box": [20, 120, 200, 30]}])


def test_a_browser_page_that_is_not_exposed_is_asked_again_once_then_read_silently():
    class D(FakeDesktop):
        def __call__(self, command, args=None, timeout=30):
            self.calls.append((command, args))

            if command == "tree":
                return CHROME_UI_ONLY

            if command == "grab":
                return {"ok": True, "method": "screencast", "silent": True}

            if command == "ocr":
                return {"lines": [{"text": "Quarterly report", "box": [20, 120, 200, 30]}]}

            return {"ok": True}

    desktop = D()
    view = eyes_for(desktop).read()
    trees = [a for c, a in desktop.calls if c == "tree"]
    assert len(trees) == 3  # read, the nudge, the second read: never a third try
    assert view["source"] == "ocr" or "ocr" in view["source"]
    assert view["capture"]["silent"] is True and "shot" not in [c for c, _ in desktop.calls]
    assert view["ocr_at"][0]["box"] == [20, 120, 200, 30] and "hint" in view


def test_a_browser_page_in_the_tree_needs_no_picture():
    desktop = FakeDesktop(screens=[CHROME_WITH_PAGE])
    view = eyes_for(desktop).read()
    assert view["source"] == "accessibility" and view["page"] is True
    assert view["text_at"][0] == {"text": "Quarterly report", "box": [20, 120, 200, 30]}
    assert not [c for c, _ in desktop.calls if c in ("grab", "shot", "ocr")]


def test_chromium_browsers_are_started_with_page_accessibility_on():
    from riya.wake.apps import chromium_command

    which = lambda name: f"/usr/bin/{name}"
    assert chromium_command("google-chrome.desktop", ["http://a"], which) == ["/usr/bin/google-chrome", "--force-renderer-accessibility", "http://a"]
    assert chromium_command("firefox", (), which) is None
    assert chromium_command("google-chrome", (), lambda name: None) is None


# -- 1.19: frame reading ---------------------------------------------------------------------


def _tree(*names, window="Docs"):
    return {"windows": [{"app": "Google Chrome", "title": window, "active": True}],
            "elements": [{"role": "push button", "name": n, "box": [i, i, 10, 10]} for i, n in enumerate(names)],
            "text_items": [{"text": "Hello", "role": "heading", "box": [0, 0, 5, 5]}]}


def test_frames_keep_only_the_moments_something_changed(monkeypatch):
    from riya.eyes import helper

    ticks = iter([_tree("a"), _tree("a"), _tree("a", "Done"), _tree("a", "Done"), _tree("a", "Done", window="Other")])
    last = [_tree("a")]

    def fake_tree(args):
        last[0] = next(ticks, last[0])

        return last[0]

    monkeypatch.setattr(helper, "cmd_tree", fake_tree)
    result = helper.cmd_frames({"seconds": 1, "fps": 8, "max_frames": 3})
    frames = result["frames"]
    assert frames[0]["first"] and frames[0]["count"] == 2
    assert [i["name"] for i in frames[1]["added"]] == ["Done"] and frames[1]["added"][0]["box"] == [1, 1, 10, 10]
    assert len(frames) == 3 and frames[2]["window"] == "Other"  # unchanged looks are not frames


def test_watch_is_read_only_and_summarises():
    frames = {"frames": [{"t": 0, "window": "Docs", "first": True, "count": 3, "added": []},
                         {"t": 1.2, "window": "Docs", "count": 4, "added": [{"name": "Upload complete", "box": [1, 2, 3, 4]}], "removed": []}],
              "looked": 8, "seconds": 2.0, "fps": 4.0}

    class D(FakeDesktop):
        def __call__(self, command, args=None, timeout=30):
            self.calls.append((command, args))

            return frames if command == "frames" else {"ok": True}

    desktop = D()
    result = eyes_for(desktop).watch(2)
    assert "1 changes" in result["summary"] and "Upload complete" in result["summary"]
    assert [c for c, _ in desktop.calls] == ["frames"] and desktop.calls[0][1]["seconds"] == 2


def test_watch_the_screen_is_a_voice_phrase_and_a_tool():
    seen = []
    intent = match("watch the screen for 5 seconds")
    assert intent and intent.name == "watch screen"
    said = intent.run(lambda tool, args: seen.append((tool, args)) or {"summary": "Watched 5 seconds."})
    assert seen == [("screen.watch", {"seconds": 5})] and said == "Watched 5 seconds."
    assert "screen.watch" in [t.name for t in create_screen_tools(Eyes(helper=FakeDesktop()))]


# -- the resident OCR worker --------------------------------------------------------------------------------

FAKE_WORKER = (
    "import json, sys\n"
    "print(json.dumps({'ready': True}), flush=True)\n"
    "for line in sys.stdin:\n"
    "    request = json.loads(line)\n"
    "    if request['path'] == 'boom':\n"
    "        print(json.dumps({'ok': False, 'error': 'broken'}), flush=True)\n"
    "    else:\n"
    "        print(json.dumps({'lines': [{'text': request['path'], 'box': [1, 2, 3, 4]}]}), flush=True)\n"
)


def fake_worker_server(counter):
    import subprocess
    import sys

    from riya.eyes.screen import OcrServer

    def spawn():
        counter.append(1)

        return subprocess.Popen([sys.executable, "-c", FAKE_WORKER], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    return OcrServer(spawn=spawn)


linux_only = pytest.mark.skipif(platform.system() != "Linux", reason="the screen helper is Linux-only (select on pipes)")


@linux_only
def test_the_ocr_worker_is_started_once_and_reused():
    started = []
    server = fake_worker_server(started)

    try:
        assert server.read("a.png", timeout=10)[0]["text"] == "a.png"
        assert server.read("b.png", timeout=10)[0]["text"] == "b.png"
        assert started == [1]

        server.process.kill()
        server.process.wait()

        assert server.read("c.png", timeout=10)[0]["text"] == "c.png"  # a dead worker is replaced
        assert started == [1, 1]

    finally:
        server.stop()


@linux_only
def test_an_ocr_worker_error_is_an_eyes_error():
    server = fake_worker_server([])

    try:
        with pytest.raises(EyesError, match="broken"):
            server.read("boom", timeout=10)

    finally:
        server.stop()


def test_named_keys_the_window_switch_uses_exist():
    from riya.eyes.helper import keysym

    assert keysym("grave") == ord("`") and keysym("slash") == ord("/") and keysym("alt") and keysym("Tab")

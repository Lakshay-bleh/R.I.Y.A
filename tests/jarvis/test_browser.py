"""Browser and video tools against a REAL Chromium (skipped when none is installed)."""

import pytest

from riya.tools.builtin import youtube
from riya.tools.builtin.browser import (
    BrowserError, BrowserSession, BrowserTools, create_browser_tools, find_browser, normalize_url,
)
from riya.tools.builtin.youtube import VideoTools, create_video_tools, ytdlp_search
from tests.jarvis import site

needs_browser = pytest.mark.skipif(find_browser() is None, reason="no Chromium/Chrome installed")


# ---- pure logic ----

@pytest.mark.parametrize("typed,expected", [
    ("youtube.com", "https://youtube.com"),
    ("https://x.org/a?b=1", "https://x.org/a?b=1"),
    ("lofi hip hop", "https://duckduckgo.com/?q=lofi+hip+hop"),
    ("cats", "https://duckduckgo.com/?q=cats"),
    ("about:blank", "about:blank"),
    ("file:///tmp/a.html", "file:///tmp/a.html"),
    ("localhost:3000", "http://localhost:3000"),
    ("192.168.1.20/admin", "http://192.168.1.20/admin"),
    ("127.0.0.1:8931/x", "http://127.0.0.1:8931/x"),
    ("printer.local", "http://printer.local"),
])
def test_normalize_url(typed, expected):
    assert normalize_url(typed) == expected


def test_javascript_urls_are_never_opened():
    # browser.eval exists for that, and it always asks.
    assert normalize_url("javascript:alert(document.cookie)").startswith("https://duckduckgo.com/?q=")
    assert normalize_url("data:text/html,<script>x</script>").startswith("https://duckduckgo.com/?q=")


def test_find_browser_honours_explicit_choice(tmp_path):
    fake = tmp_path / "mychrome"
    fake.write_text("x")

    assert find_browser(str(fake)) == str(fake)
    assert find_browser("definitely-not-installed-xyz") is None


def test_tool_risk_and_consent_tags():
    from riya.tools.safety import is_dangerous

    tools = {t.name: t for t in create_browser_tools(BrowserSession()) + create_video_tools(BrowserSession())}

    assert "always-confirm" in tools["browser.eval"].metadata.tags and is_dangerous(tools["browser.eval"])

    for name in ("browser.click", "browser.type", "browser.press"):
        assert {"needs-consent", "per-site"} <= set(tools[name].metadata.tags)

    for name in ("browser.snapshot", "browser.read", "browser.tabs", "video.status", "browser.open"):
        assert not is_dangerous(tools[name]) and "needs-consent" not in tools[name].metadata.tags

    import inspect

    for tool in tools.values():
        assert bool(tool.input_schema) == bool(inspect.signature(tool.handler).parameters), tool.name


def test_ytdlp_results_are_normalised(monkeypatch):
    import sys
    from types import ModuleType

    class YDL:
        def __init__(self, opts): self.opts = opts
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def extract_info(self, query, download=False):
            assert query == "ytsearch2:lofi" and not download
            return {"entries": [
                {"id": "abc", "title": "Lofi 1", "channel": "Chill", "duration": 3725, "url": "https://www.youtube.com/watch?v=abc"},
                {"id": "def", "title": "Lofi 2", "uploader": "Other", "duration": None},
                None]}

    module = ModuleType("yt_dlp")
    module.YoutubeDL = YDL
    monkeypatch.setitem(sys.modules, "yt_dlp", module)

    assert ytdlp_search("lofi", 2) == [
        {"title": "Lofi 1", "channel": "Chill", "duration": "62:05", "url": "https://www.youtube.com/watch?v=abc"},
        {"title": "Lofi 2", "channel": "Other", "duration": "", "url": "https://www.youtube.com/watch?v=def"},
    ]


def test_ytdlp_missing_means_fall_back_to_the_page(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "yt_dlp", None)
    monkeypatch.setattr(youtube.shutil, "which", lambda name: None)

    assert ytdlp_search("x", 3) is None


def test_video_control_validates_before_touching_the_browser():
    video = VideoTools(BrowserSession())

    with pytest.raises(ValueError, match="needs a value"):
        video.control("seek")

    with pytest.raises(ValueError, match="action must be"):
        video.control("explode")

    with pytest.raises(ValueError):
        video.play()


# ---- the real thing ----

@pytest.fixture(scope="module")
def web(tmp_path_factory):
    import os

    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1"
    server, url = site.serve(tmp_path_factory.mktemp("site"))
    yield url
    server.shutdown()


@pytest.fixture(scope="module")
def session(tmp_path_factory):
    sess = BrowserSession(profile_dir=tmp_path_factory.mktemp("profile"), port=_free_port(), headless="yes")
    yield sess
    sess.close()


def _free_port():
    from riya.tools.builtin.browser import _free_port as free

    return free()


@pytest.fixture
def b(session, web):
    tools = BrowserTools(session)
    tools.open(web + "/index.html", new_tab=False)

    return tools


@needs_browser
def test_open_snapshot_and_read(b, web):
    snap = b.snapshot()
    kinds = [(e["tag"], e["text"]) for e in snap["elements"]]

    assert snap["title"] == "RIYA Test Page" and snap["url"].endswith("/index.html")
    assert "intro text" in snap["text_excerpt"]
    assert ("input", "type your name") in kinds and ("button", "Greet me") in kinds
    assert ("a", "Open second page") in kinds
    assert ("button", "Shadow button") in kinds  # buttons inside shadow DOM are found too
    assert [e["ref"] for e in snap["elements"]] == list(range(1, len(snap["elements"]) + 1))
    assert b.read("h1")["text"] == "Welcome"


@needs_browser
def test_type_click_and_shadow_dom(b):
    elements = b.snapshot()["elements"]
    ref = lambda text: next(e["ref"] for e in elements if e["text"] == text)

    b.type("Lakshay", ref=ref("type your name"), submit=True)
    assert b.read("#out")["text"] == "Hello, Lakshay"

    b.click(ref=ref("Shadow button"))
    assert b.read("#out")["text"] == "shadow clicked"

    b.click(text="Plain button")
    assert b.read("#out")["text"] == "clicked plain button"


@needs_browser
def test_a_link_that_opens_a_new_tab_leads_to_that_tab(b):
    link = next(e["ref"] for e in b.snapshot()["elements"] if e["tag"] == "a")
    landed = b.click(ref=link)

    assert landed["title"] == "Second Page"
    tabs = b.tabs()

    assert [t["title"] for t in tabs if t["active"]] == ["Second Page"] and len(tabs) >= 2

    first = next(t["index"] for t in tabs if t["title"] == "RIYA Test Page")

    assert b.switch(first)["title"] == "RIYA Test Page"
    assert b.close_tab(next(t["index"] for t in b.tabs() if t["title"] == "Second Page"))["closed"]


@needs_browser
def test_stale_refs_and_unknown_text_fail_fast_with_advice(b):
    with pytest.raises(BrowserError, match="stale"):
        b.click(ref=999)

    with pytest.raises(BrowserError):
        b.type("x", ref=999)

    with pytest.raises(ValueError):
        b.click()

    with pytest.raises(BrowserError, match="No tab"):
        b.switch(42)


@needs_browser
def test_screenshot_scroll_nav_and_eval(b, web):
    shot = b.screenshot()

    assert shot["_image"] and shot["width"] > 0 and shot["url"].endswith("/index.html")
    assert b.scroll("down")["scrolled"] == "down"
    assert b.eval("1 + 2")["result"] == 3

    b.open(web + "/second.html", new_tab=False)
    assert b.nav("back")["title"] == "RIYA Test Page"
    assert b.nav("forward")["title"] == "Second Page"

    with pytest.raises(ValueError):
        b.nav("sideways")


@needs_browser
def test_the_current_site_is_tracked_for_per_site_consent(b, session):
    assert session.host == "127.0.0.1"


@needs_browser
def test_youtube_style_playback_control_on_a_real_video(session, web):
    video = VideoTools(session, search=lambda q, n: [{"title": "x", "url": web + "/index.html"}])
    state = video.play(query="anything")

    assert state["paused"] is False and state["duration"] == 20

    assert video.control("pause")["paused"] is True
    assert video.control("seek", 7.5)["time"] == 7.5
    assert video.control("forward", 2)["time"] == 9.5
    assert video.control("back", 4)["time"] == 5.5
    assert video.control("volume", 35)["volume"] == 35
    assert video.control("mute")["muted"] is True and video.control("unmute")["muted"] is False
    assert video.control("speed", 1.5)["speed"] == 1.5
    assert video.control("play")["paused"] is False
    assert video.control("skip_ad")["ad_skipped"] is False  # no ad on this page
    assert video.status()["title"] == "RIYA Test Page"


@needs_browser
def test_video_commands_find_the_tab_that_is_playing(session, web):
    video = VideoTools(session, search=lambda q, n: [{"title": "x", "url": web + "/index.html"}])
    video.play(query="x")
    BrowserTools(session).open(web + "/second.html")  # now a different tab is in front

    assert video.status()["title"] == "RIYA Test Page"
    assert video.control("pause")["paused"] is True


@needs_browser
def test_no_video_open_is_a_clear_error(session, web):
    tabs = BrowserTools(session)
    tabs.open(web + "/second.html", new_tab=False)

    # close every tab that has a video, leaving only the plain page
    while any(t["title"] == "RIYA Test Page" for t in tabs.tabs()):
        tabs.close_tab(next(t["index"] for t in tabs.tabs() if t["title"] == "RIYA Test Page"))

    with pytest.raises(BrowserError, match="No video or audio"):
        VideoTools(session).status()


@needs_browser
def test_search_falls_back_to_reading_the_results_page(session, web, monkeypatch):
    monkeypatch.setattr(youtube, "YT_RESULTS", web + "/results.html?q=")
    video = VideoTools(session, search=lambda q, n: None)  # yt-dlp not installed
    results = video.search("lofi", limit=2)

    assert [r["title"] for r in results] == ["Lofi beats to relax", "Second result"]
    assert results[0]["channel"] == "Chill Channel" and results[0]["url"].endswith("/watch1")
    assert len(video.search("lofi", limit=1)) == 1


@needs_browser
def test_session_survives_a_failing_call_and_can_be_closed_and_reopened(tmp_path, web):
    sess = BrowserSession(profile_dir=tmp_path, port=_free_port(), headless="yes")

    try:
        tools = BrowserTools(sess)
        tools.open(web + "/index.html")

        with pytest.raises(BrowserError):
            tools.click(ref=12345)

        assert tools.read("h1")["text"] == "Welcome"  # still alive after the error
        tools.quit()
        assert tools.open(web + "/second.html")["title"] == "Second Page"  # relaunches
    finally:
        sess.close()


def test_a_missing_browser_says_how_to_fix_it(tmp_path, monkeypatch):
    monkeypatch.setattr("riya.tools.builtin.browser.find_browser", lambda configured="": None)
    sess = BrowserSession(profile_dir=tmp_path, port=_free_port(), headless="yes")

    with pytest.raises(BrowserError, match="jarvis config browser"):
        BrowserTools(sess).open("https://example.com")


# ---- through the whole stack: agent -> safety -> executor threads -> browser worker ----

@needs_browser
def test_an_agent_drives_the_real_browser_through_the_full_stack(tmp_path, web):
    from riya.jarvis.assistant import Jarvis
    from riya.jarvis.brain import ScriptedBrain, Step, ToolCall
    from riya.jarvis.settings import JarvisSettings

    class Quiet:
        def available(self):
            return False

        def speak(self, text):
            pass

    def use(name, args, id):
        return Step(tool_calls=[ToolCall(id, name, args)], stop="tool_use")

    jarvis = Jarvis(JarvisSettings(browser_headless="yes", browser_port=_free_port()),
                    brain=ScriptedBrain([]), speaker=Quiet(), out=lambda t: None)
    jarvis.browser.profile_dir = tmp_path / "profile"
    asked = []

    def confirm(tool, arguments):
        asked.append((tool.name, arguments.get("on_site")))
        return True

    try:
        # element 1 on this page is the name input (inputs sort before buttons by DOM order)
        jarvis.brain.steps = [
            use("browser.open", {"url": web + "/index.html"}, "1"),
            use("browser.snapshot", {}, "2"),
            use("browser.type", {"text": "Lakshay", "ref": 1, "submit": True}, "3"),
            use("browser.read", {"selector": "#out"}, "4"),
            use("video.control", {"action": "play"}, "5"),
            Step(text="Done."),
        ]
        agent = jarvis.new_agent(confirm=confirm)
        result = agent.run("fill in the form and play the video")

        assert result.stopped == "done" and all(c["success"] for c in result.tool_calls), result.tool_calls
        assert "Hello, Lakshay" in result.tool_calls[3]["result"]

        # Consent: asked once for the browser on this site, once for video playback; not for reading.
        assert ("browser.type", "127.0.0.1") in asked
        assert [name for name, _ in asked].count("browser.type") == 1
        assert not any(name in ("browser.open", "browser.snapshot", "browser.read") for name, _ in asked)
    finally:
        jarvis.browser.close()


@needs_browser
def test_unattended_agents_cannot_click_in_a_logged_in_browser(tmp_path, web):
    from riya.jarvis.assistant import Jarvis
    from riya.jarvis.brain import ScriptedBrain, Step, ToolCall
    from riya.jarvis.settings import JarvisSettings

    class Quiet:
        def available(self):
            return False

        def speak(self, text):
            pass

    jarvis = Jarvis(JarvisSettings(browser_headless="yes", browser_port=_free_port()),
                    brain=ScriptedBrain([
                        Step(tool_calls=[ToolCall("1", "browser.open", {"url": web + "/index.html"})], stop="tool_use"),
                        Step(tool_calls=[ToolCall("2", "browser.click", {"text": "Plain button"})], stop="tool_use"),
                        Step(text="done"),
                    ]), speaker=Quiet(), out=lambda t: None)
    jarvis.browser.profile_dir = tmp_path / "profile"

    try:
        result = jarvis.new_agent(confirm=None).run("click it")  # nobody to ask, as in a scheduled task

        assert result.tool_calls[0]["success"] is True            # reading/navigating is allowed
        assert result.tool_calls[1]["approved"] == "denied"       # acting is not
    finally:
        jarvis.browser.close()


def test_close_waits_for_the_worker_to_exit(tmp_path):
    sess = BrowserSession(profile_dir=tmp_path, port=_free_port(), headless="yes")

    for _ in range(20):  # the race was timing-dependent
        assert sess.call(lambda s: 1) == 1
        sess.close()
        assert not sess._thread.is_alive()

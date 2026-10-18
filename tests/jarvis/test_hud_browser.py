"""The web console in a REAL Chromium: typing, live steps, approval buttons, no script injection."""

import pytest

from riya.jarvis.assistant import Jarvis
from riya.jarvis.brain import ScriptedBrain, Step, ToolCall
from riya.jarvis.hud import Hud
from riya.jarvis.settings import JarvisSettings
from riya.tools.builtin.browser import find_browser

playwright = pytest.importorskip("playwright.sync_api")
pytestmark = pytest.mark.skipif(find_browser() is None, reason="no Chromium/Chrome installed")


def call(name, args, id="c1"):
    return Step(tool_calls=[ToolCall(id, name, args)], stop="tool_use")


@pytest.fixture
def page_for():
    handles = []

    def start(steps):
        jarvis = Jarvis(JarvisSettings(), brain=ScriptedBrain(steps), out=lambda text: None)
        hud = Hud(jarvis, port=0)
        hud.start()
        pw = playwright.sync_playwright().start()
        browser = pw.chromium.launch(executable_path=find_browser(), headless=True, args=["--no-sandbox"])
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        handles.append((hud, pw, browser))
        page.goto(hud.url)

        return hud, page, errors

    yield start

    for hud, pw, browser in handles:
        browser.close()
        pw.stop()
        hud.stop()


def test_chat_with_live_steps_and_no_script_injection(page_for, tmp_path):
    payload = tmp_path / "evil.txt"
    payload.write_text('<img src=x onerror="window.pwned=1"><script>window.pwned=2</script>')
    hud, page, errors = page_for([call("filesystem.read", {"path": str(payload)}), Step(text="Read it: <b>done</b>")])

    page.wait_for_selector("#brain:has-text('scripted')")
    page.fill("#box", "read the file")
    page.press("#box", "Enter")
    page.wait_for_selector(".msg.answer")

    assert page.inner_text(".msg.user") == "read the file"
    assert page.inner_text(".msg.answer") == "Read it: <b>done</b>"  # shown literally, not rendered
    page.click(".step summary")
    assert "onerror" in page.inner_text(".step details")
    assert page.evaluate("window.pwned") is None
    assert page.locator(".msg.answer b").count() == 0
    assert not errors  # includes Content-Security-Policy violations


def test_approval_buttons_in_the_page(page_for, tmp_path):
    keep = tmp_path / "keep.txt"
    gone = tmp_path / "gone.txt"
    keep.write_text("k")
    gone.write_text("g")
    hud, page, errors = page_for([
        call("filesystem.delete", {"path": str(keep)}, "c1"),
        call("filesystem.delete", {"path": str(gone)}, "c2"),
        Step(text="finished"),
    ])

    page.fill("#box", "tidy up")
    page.press("#box", "Enter")

    page.wait_for_selector("#approvals.show")
    assert "filesystem.delete" in page.inner_text("#card") and str(keep) in page.inner_text("#card")
    page.click("button.deny")
    page.wait_for_selector(f"#card pre:has-text('{gone.name}')")
    page.click("text=Allow")

    page.wait_for_selector(".msg.answer")
    assert keep.exists() and not gone.exists()
    assert "denied by you" in page.inner_text("#feed") and "allowed by you" in page.inner_text("#feed")
    page.wait_for_selector("#approvals:not(.show)", state="attached")
    assert not errors


def test_stop_and_clear_buttons(page_for):
    hud, page, errors = page_for([Step(text="hello")])

    page.fill("#box", "hi")
    page.press("#box", "Enter")
    page.wait_for_selector(".msg.answer")
    page.click("#clear")
    page.wait_for_selector(".msg.notice")

    assert page.locator(".msg.answer").count() == 0 and not hud.agent.messages
    assert not errors

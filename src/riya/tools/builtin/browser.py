"""Control a real Chrome (or Chromium/Edge) the way a person would.

RIYA launches the browser with a remote-debugging port and a persistent
profile of its own (log in to your sites there once, and it stays logged in),
then drives it through Playwright over CDP. It can also attach to a browser
you started yourself with --remote-debugging-port.

Pages are shown to the model as a numbered list of what can be clicked or
typed into (browser.snapshot), so a text-only local model can operate any
site without guessing pixel positions.

Playwright's sync API is bound to the thread that created it, but tools run
on a pool of threads, so every browser call is marshalled onto one dedicated
worker thread.
"""

from __future__ import annotations

import base64
import os
import queue
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import quote_plus, urlparse

from riya.tools.builtin.helpers import enum, i, make_tool, props, s

DEFAULT_PORT = 9222
SEARCH_URL = "https://duckduckgo.com/?q="

# ----------------------------------------------------------------------
# finding a browser
# ----------------------------------------------------------------------

_LINUX = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
          "microsoft-edge", "microsoft-edge-stable", "brave-browser"]
_MAC = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"]


def _windows_candidates() -> list[str]:
    roots = [os.environ.get(k, "") for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]

    return [
        str(Path(root) / sub)
        for root in roots if root
        for sub in ("Google/Chrome/Application/chrome.exe",
                    "Microsoft/Edge/Application/msedge.exe",
                    "BraveSoftware/Brave-Browser/Application/brave.exe")
    ]


def find_browser(configured: str = "") -> str | None:
    """A Chromium-family executable: configured, then the user's, then Playwright's own."""

    wanted = configured or os.environ.get("RIYA_BROWSER", "")

    if wanted:
        return shutil.which(wanted) or (wanted if os.path.isfile(wanted) else None)

    from riya.tools.builtin.desktop import current_os

    system = current_os()

    if system == "mac":
        found = next((p for p in _MAC if os.path.isfile(p)), None)
    elif system == "windows":
        found = next((p for p in _windows_candidates() if os.path.isfile(p)), None)
    else:
        found = next((shutil.which(n) for n in _LINUX if shutil.which(n)), None)

    if found:
        return found

    return _playwright_chromium()


def _playwright_chromium() -> str | None:
    """Any Chromium that Playwright installed (not only the revision this
    version of the package expects)."""

    roots = [os.environ.get("PLAYWRIGHT_BROWSERS_PATH", ""),
             str(Path.home() / ".cache/ms-playwright"),
             str(Path.home() / "Library/Caches/ms-playwright"),
             str(Path(os.environ.get("LOCALAPPDATA", "")) / "ms-playwright")]
    patterns = ["chromium-*/chrome-linux/chrome", "chromium-*/chrome-win/chrome.exe",
                "chromium-*/chrome-mac/Chromium.app/Contents/MacOS/Chromium"]

    for root in filter(None, roots):
        for pattern in patterns:
            found = sorted(Path(root).glob(pattern), reverse=True)

            if found:
                return str(found[0])

    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            path = p.chromium.executable_path

        return path if os.path.isfile(path) else None
    except Exception:
        return None


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))

        return sock.getsockname()[1]


def _cdp_alive(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1) as r:
            return r.status == 200
    except Exception:
        return False


# ----------------------------------------------------------------------
# page scripts
# ----------------------------------------------------------------------

SNAPSHOT_JS = """
(max) => {
  const sel = 'a[href],button,input,select,textarea,summary,video,[role=button],[role=link],'
    + '[role=tab],[role=menuitem],[role=checkbox],[role=switch],[role=option],'
    + '[contenteditable=""],[contenteditable=true],[onclick]';
  const clear = (root) => {
    root.querySelectorAll('[data-riya-ref]').forEach(e => e.removeAttribute('data-riya-ref'));
    root.querySelectorAll('*').forEach(e => { if (e.shadowRoot) clear(e.shadowRoot); });
  };
  clear(document);
  const visible = (e) => {
    const r = e.getBoundingClientRect(), st = getComputedStyle(e);
    return r.width > 1 && r.height > 1 && st.visibility !== 'hidden'
      && st.display !== 'none' && st.opacity !== '0';
  };
  const label = (e) => (e.getAttribute('aria-label') || e.innerText || e.value
    || e.placeholder || e.title || e.alt || e.name || '').replace(/\\s+/g, ' ').trim().slice(0, 90);
  const found = [];
  const walk = (root) => {
    root.querySelectorAll(sel).forEach(e => { if (found.length < 600 && visible(e)) found.push(e); });
    root.querySelectorAll('*').forEach(e => { if (e.shadowRoot) walk(e.shadowRoot); });
  };
  walk(document);
  const inView = (e) => { const r = e.getBoundingClientRect(); return r.bottom > 0 && r.top < innerHeight; };
  found.sort((a, b) => Number(inView(b)) - Number(inView(a)));
  return found.slice(0, max).map((e, i) => {
    e.setAttribute('data-riya-ref', String(i + 1));
    return {ref: i + 1, tag: e.tagName.toLowerCase(), role: e.getAttribute('role') || '',
            type: e.type || '', text: label(e), href: e.href || '',
            checked: e.checked === undefined ? null : !!e.checked, disabled: !!e.disabled,
            in_view: inView(e)};
  });
}
"""

VIDEO_STATE_JS = """
() => {
  const vids = [...document.querySelectorAll('video, audio')];
  const v = vids.find(x => !x.paused) || vids.sort((a, b) => b.duration - a.duration)[0];
  if (!v) return null;
  return {title: document.title, paused: v.paused, ended: v.ended,
          time: Math.round(v.currentTime * 10) / 10,
          duration: isFinite(v.duration) ? Math.round(v.duration * 10) / 10 : null,
          volume: Math.round(v.volume * 100), muted: v.muted, speed: v.playbackRate,
          url: location.href};
}
"""

VIDEO_ACT_JS = """
([action, value]) => {
  const vids = [...document.querySelectorAll('video, audio')];
  const v = vids.find(x => !x.paused) || vids.sort((a, b) => b.duration - a.duration)[0];
  if (!v) return false;
  switch (action) {
    case 'play': v.play(); break;
    case 'pause': v.pause(); break;
    case 'toggle': v.paused ? v.play() : v.pause(); break;
    case 'seek': v.currentTime = Math.max(0, value); break;
    case 'forward': v.currentTime = Math.min(v.duration || 1e9, v.currentTime + value); break;
    case 'back': v.currentTime = Math.max(0, v.currentTime - value); break;
    case 'volume': v.muted = false; v.volume = Math.min(1, Math.max(0, value / 100)); break;
    case 'mute': v.muted = true; break;
    case 'unmute': v.muted = false; break;
    case 'speed': v.playbackRate = value; break;
    case 'loop': v.loop = !v.loop; break;
    default: return false;
  }
  return true;
}
"""


# ----------------------------------------------------------------------
# the session
# ----------------------------------------------------------------------

class BrowserError(RuntimeError):
    pass


class BrowserSession:
    """One Chrome connection, owned by one worker thread."""

    def __init__(self, profile_dir=None, port: int = DEFAULT_PORT, executable: str = "",
                 headless: str = "auto"):
        from riya.jarvis.settings import jarvis_dir

        self.profile_dir = Path(profile_dir) if profile_dir else jarvis_dir() / "browser-profile"
        self.port = port
        self.executable = executable
        self.headless = headless
        self.host = ""  # site of the active page, for per-site consent

        self._jobs: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        # Worker-thread state
        self._pw = None
        self._browser = None
        self._proc: subprocess.Popen | None = None
        self._page = None

    # -- running things on the worker ---------------------------------

    def call(self, fn, *args, timeout: float = 60):
        """Run fn(session, *args) on the worker thread and return its result."""

        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._loop, daemon=True, name="riya-browser")
                self._thread.start()

        done = threading.Event()
        box: dict = {}
        self._jobs.put((fn, args, box, done))

        if not done.wait(timeout):
            raise BrowserError(f"The browser did not respond within {int(timeout)}s.")

        if "error" in box:
            raise box["error"]

        return box["value"]

    def _loop(self):
        while True:
            fn, args, box, done = self._jobs.get()

            if fn is None:
                done.set()
                return

            try:
                box["value"] = fn(self, *args)
            except BrowserError as error:
                box["error"] = error
            except Exception as error:
                box["error"] = BrowserError(f"{type(error).__name__}: {str(error)[:300]}")
            finally:
                done.set()

    # -- connecting (worker thread only) --------------------------------

    def _want_headless(self) -> bool:
        if self.headless in ("yes", "true", True):
            return True

        if self.headless in ("no", "false", False):
            return False

        from riya.tools.builtin.desktop import current_os

        return current_os() == "linux" and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))

    def _launch(self) -> None:
        exe = find_browser(self.executable)

        if not exe:
            raise BrowserError(
                "No Chrome, Chromium or Edge found. Install one, or set "
                "`jarvis config browser /path/to/chrome`."
            )

        if _cdp_alive(self.port):
            return  # attach to what is already listening

        self.profile_dir.mkdir(parents=True, exist_ok=True)
        flags = [
            exe, f"--remote-debugging-port={self.port}", f"--user-data-dir={self.profile_dir}",
            "--no-first-run", "--no-default-browser-check",
            "--autoplay-policy=no-user-gesture-required",
            # RIYA's profile is its own; no need for Chrome to phone home.
            "--disable-background-networking", "--disable-component-update", "--disable-sync",
        ]

        if self._want_headless():
            flags.append("--headless=new")

        if hasattr(os, "geteuid") and os.geteuid() == 0:
            flags.append("--no-sandbox")  # Chrome refuses to run as root otherwise

        self._proc = subprocess.Popen(
            flags + ["about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )

        for _ in range(60):
            if _cdp_alive(self.port):
                return

            if self._proc.poll() is not None:
                raise BrowserError("The browser exited right after starting.")

            time.sleep(0.25)

        raise BrowserError("The browser did not open its debugging port.")

    def _ensure(self):
        if self._browser is not None and self._browser.is_connected():
            return

        from playwright.sync_api import sync_playwright

        self._launch()

        if self._pw is None:
            self._pw = sync_playwright().start()

        self._browser = self._pw.chromium.connect_over_cdp(f"http://127.0.0.1:{self.port}")
        self._page = None

    def context(self):
        self._ensure()

        return self._browser.contexts[0] if self._browser.contexts else self._browser.new_context()

    def page(self):
        """The active page, creating one if there are none."""

        context = self.context()
        pages = [p for p in context.pages if not p.is_closed()]

        if self._page is None or self._page.is_closed() or self._page not in pages:
            self._page = pages[-1] if pages else context.new_page()

        self._page.set_default_timeout(15000)

        return self._page

    def touch(self, page=None):
        page = page or self._page

        try:
            self.host = urlparse(page.url).hostname or ""
        except Exception:
            self.host = ""

    def close(self, kill: bool = True) -> None:
        def stop(session):
            try:
                if session._browser is not None:
                    session._browser.close()
            except Exception:
                pass

            if session._pw is not None:
                try:
                    session._pw.stop()
                except Exception:
                    pass

            session._browser = session._pw = session._page = None

            if kill and session._proc is not None and session._proc.poll() is None:
                session._proc.terminate()

        if self._thread is not None and self._thread.is_alive():
            self.call(stop, timeout=20)

            done = threading.Event()
            self._jobs.put((None, (), {}, done))
            done.wait(5)
            # Until the worker has really exited, a reopen would queue its job
            # on a thread that is about to die and wait forever.
            self._thread.join(5)

        self.host = ""


# ----------------------------------------------------------------------
# tool implementations
# ----------------------------------------------------------------------

def normalize_url(text: str) -> str:
    """An address as typed, or a search for it. `javascript:` is never opened:
    that is what browser.eval is for, and it asks first."""

    text = text.strip()

    if text.lower().startswith(("javascript:", "data:")):
        return SEARCH_URL + quote_plus(text)

    if "://" in text or text.lower().startswith(("about:", "chrome:", "file:")):
        return text

    if " " in text or ("." not in text and not text.startswith("localhost")):
        return SEARCH_URL + quote_plus(text)

    host = text.split("/")[0].split(":")[0].lower()
    local = (host == "localhost" or host.endswith(".local") or host.startswith(("127.", "192.168.", "10."))
             or re.match(r"172\.(1[6-9]|2\d|3[01])\.", host))

    return ("http://" if local else "https://") + text


def _summary(session, page) -> dict:
    session.touch(page)

    return {"title": page.title(), "url": page.url}


def _settle(page, ms: int = 4000) -> None:
    try:
        page.wait_for_load_state("domcontentloaded", timeout=ms)
    except Exception:
        pass


class BrowserTools:
    def __init__(self, session: BrowserSession):
        self.s = session

    # -- navigation -----------------------------------------------------

    def open(self, url: str, new_tab: bool = True) -> dict:
        target = normalize_url(url)

        def go(sess):
            context = sess.context()
            pages = [p for p in context.pages if not p.is_closed()]
            blank = next((p for p in pages if p.url in ("about:blank", "chrome://newtab/")), None)
            # Reuse the browser's empty starting tab instead of piling up tabs.
            page = blank or (context.new_page() if new_tab and pages else sess.page())
            page.goto(target, wait_until="domcontentloaded")
            sess._page = page
            page.bring_to_front()

            return _summary(sess, page)

        return self.s.call(go)

    def search(self, query: str) -> dict:
        return self.open(SEARCH_URL + quote_plus(query), new_tab=False)

    def nav(self, action: str) -> dict:
        def go(sess):
            page = sess.page()
            # "commit", not load/domcontentloaded: a page restored from Chromium's
            # back/forward cache fires no lifecycle events, and streaming pages
            # may never finish loading. Settle by hand afterwards.
            {"back": page.go_back, "forward": page.go_forward, "reload": page.reload}[action](wait_until="commit")
            _settle(page)

            return _summary(sess, page)

        if action not in ("back", "forward", "reload"):
            raise ValueError("action must be back, forward or reload")

        return self.s.call(go)

    def tabs(self) -> list:
        def listing(sess):
            context = sess.context()
            active = sess.page()

            return [{"index": n, "title": p.title(), "url": p.url, "active": p == active}
                    for n, p in enumerate(pg for pg in context.pages if not pg.is_closed())]

        return self.s.call(listing)

    def switch(self, index: int) -> dict:
        def go(sess):
            pages = [p for p in sess.context().pages if not p.is_closed()]

            if not 0 <= index < len(pages):
                raise BrowserError(f"No tab {index}. There are {len(pages)} tabs.")

            sess._page = pages[index]
            sess._page.bring_to_front()

            return _summary(sess, sess._page)

        return self.s.call(go)

    def close_tab(self, index: int | None = None) -> dict:
        def go(sess):
            pages = [p for p in sess.context().pages if not p.is_closed()]
            page = pages[index] if index is not None and 0 <= index < len(pages) else sess.page()
            page.close()
            sess._page = None
            sess.touch(sess.page())

            return {"closed": True, "tabs_left": len(pages) - 1}

        return self.s.call(go)

    def quit(self) -> dict:
        self.s.close(kill=True)

        return {"closed": True}

    # -- looking --------------------------------------------------------

    def snapshot(self, max_items: int = 60) -> dict:
        def look(sess):
            page = sess.page()
            _settle(page)
            elements = page.evaluate(SNAPSHOT_JS, max(5, min(int(max_items), 150)))
            text = page.inner_text("body")[:1500] if page.query_selector("body") else ""
            sess.touch(page)

            return {"title": page.title(), "url": page.url,
                    "text_excerpt": " ".join(text.split()), "elements": elements}

        return self.s.call(look)

    def read(self, selector: str = "", max_chars: int = 6000) -> dict:
        def get(sess):
            page = sess.page()
            _settle(page)
            text = page.inner_text(selector or "body")
            sess.touch(page)

            return {"title": page.title(), "url": page.url,
                    "text": text[:max_chars], "truncated": len(text) > max_chars}

        return self.s.call(get)

    def screenshot(self, question: str = "") -> dict:
        def shot(sess):
            page = sess.page()
            data = page.screenshot(type="png")
            # Over CDP the page has no emulated viewport, so read the real size from the image.
            from riya.tools.builtin.desktop import _png_size

            width, height = _png_size(data)

            return {"width": width, "height": height, "url": page.url,
                    "_image": base64.standard_b64encode(data).decode("ascii")}

        return self.s.call(shot)

    # -- acting ---------------------------------------------------------

    def click(self, ref: int | None = None, text: str = "") -> dict:
        if ref is None and not text:
            raise ValueError("Give a ref (from browser.snapshot) or the visible text.")

        def act(sess):
            page = sess.page()
            context = sess.context()
            before = len(context.pages)

            if ref is not None:
                locator = page.locator(f'[data-riya-ref="{int(ref)}"]').first

                if not locator.count():
                    raise BrowserError("That ref is stale. Call browser.snapshot again.")
            else:
                locator = page.get_by_role("button", name=text).or_(
                    page.get_by_role("link", name=text)).or_(page.get_by_text(text, exact=False)).first

            locator.click(timeout=8000)

            # A click can open a new tab (target=_blank); the page event
            # arrives a moment later, so give it a short window.
            for _ in range(8):
                if len(context.pages) > before:
                    sess._page = context.pages[-1]
                    page = sess._page
                    break

                page.wait_for_timeout(100)

            _settle(page, 2500)

            return _summary(sess, page)

        return self.s.call(act)

    def type(self, text: str, ref: int | None = None, submit: bool = False, clear: bool = True) -> dict:
        def act(sess):
            page = sess.page()

            if ref is not None:
                locator = page.locator(f'[data-riya-ref="{int(ref)}"]').first

                if not locator.count():
                    raise BrowserError("That ref is stale. Call browser.snapshot again.")

                try:
                    locator.fill(text) if clear else locator.press_sequentially(text)
                except Exception:
                    locator.click()
                    page.keyboard.type(text)
            else:
                page.keyboard.type(text)

            if submit:
                page.keyboard.press("Enter")
                _settle(page, 3000)

            return _summary(sess, page)

        return self.s.call(act)

    def press(self, key: str) -> dict:
        def act(sess):
            page = sess.page()
            page.keyboard.press(key)

            return _summary(sess, page)

        return self.s.call(act)

    def scroll(self, direction: str = "down", amount: int = 600) -> dict:
        delta = abs(int(amount)) * (-1 if direction == "up" else 1)

        def act(sess):
            page = sess.page()
            page.mouse.wheel(0, delta)

            return {"scrolled": direction}

        return self.s.call(act)

    def wait(self, seconds: float = 1.0) -> dict:
        def act(sess):
            sess.page().wait_for_timeout(min(float(seconds), 30) * 1000)

            return {"waited": seconds}

        return self.s.call(act)

    def eval(self, script: str) -> dict:
        def act(sess):
            return {"result": sess.page().evaluate(script)}

        return self.s.call(act)


def create_browser_tools(session: BrowserSession) -> list:
    b = BrowserTools(session)
    T = make_tool
    consent = ("needs-consent", "per-site")
    ref = i("Element number from browser.snapshot.")

    return [
        T("browser.open", "Open a web page in Chrome (a new tab). A phrase that is not an address "
          "is searched for.", b.open,
          props(["url"], url=s("Address or search words."), new_tab={"type": "boolean", "description": "Default true."}),
          risk="low", category="browser", capabilities=("network",)),
        T("browser.snapshot", "List the page's clickable and typeable elements with numbers, plus its "
          "visible text. Call this before click or type.", b.snapshot,
          props(max_items=i("How many elements (default 60).")), risk="low", category="browser"),
        T("browser.click", "Click an element by its number from browser.snapshot (or by its visible text).",
          b.click, props(ref=ref, text=s("Visible text, if no number.")),
          category="browser", tags=consent, capabilities=("input",)),
        T("browser.type", "Type into an input (by number from browser.snapshot), optionally pressing Enter.",
          b.type, props(["text"], text=s("Text to type."), ref=ref,
                        submit={"type": "boolean", "description": "Press Enter afterwards."},
                        clear={"type": "boolean", "description": "Replace existing text (default true)."}),
          category="browser", tags=consent, capabilities=("input",)),
        T("browser.read", "Read the text of the page or of part of it.", b.read,
          props(selector=s("CSS selector (default the whole page)."), max_chars=i("Limit, default 6000.")),
          risk="low", category="browser"),
        T("browser.press", "Press a key in the page, e.g. Enter, Escape, ArrowDown, Control+f.", b.press,
          props(["key"], key=s("Key or combination.")), category="browser", tags=consent),
        T("browser.search", "Search the web in Chrome.", b.search,
          props(["query"], query=s("What to search for.")), risk="low", category="browser"),
        T("browser.screenshot", "Take a picture of the browser page, to look at it.", b.screenshot,
          props(question=s("What you want to know about the page.")), risk="low", category="browser"),
        T("browser.scroll", "Scroll the page.", b.scroll,
          props(direction=enum("Direction.", "up", "down"), amount=i("Pixels (default 600).")),
          risk="low", category="browser"),
        T("browser.tabs", "List open tabs.", b.tabs, risk="safe", category="browser"),
        T("browser.switch", "Switch to a tab by its index.", b.switch,
          props(["index"], index=i("Tab index from browser.tabs.")), risk="low", category="browser"),
        T("browser.nav", "Go back, forward or reload.", b.nav,
          props(["action"], action=enum("Action.", "back", "forward", "reload")), risk="low", category="browser"),
        T("browser.wait", "Wait for a page to update.", b.wait, props(seconds={"type": "number", "description": "Seconds."}),
          risk="safe", category="browser"),
        T("browser.close_tab", "Close a tab (the current one by default).", b.close_tab,
          props(index=i("Tab index.")), category="browser"),
        T("browser.eval", "Run JavaScript in the page. Powerful; always asks.", b.eval,
          props(["script"], script=s("JavaScript expression.")),
          risk="dangerous", category="browser", tags=("always-confirm",), capabilities=("execute",)),
        T("browser.quit", "Close the browser RIYA opened.", b.quit, category="browser"),
    ]

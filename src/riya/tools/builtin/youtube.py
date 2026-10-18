"""YouTube and video control through the browser.

Search uses yt-dlp when it is installed (fast, no page loaded) and otherwise
reads the results page. Playback control works on the <video> element of
whatever tab is playing, so it is not limited to YouTube: Netflix, Twitch,
Vimeo, a local file in a tab all answer to the same commands.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from urllib.parse import quote_plus

from riya.tools.builtin.browser import (
    VIDEO_ACT_JS,
    VIDEO_STATE_JS,
    BrowserError,
    BrowserSession,
)
from riya.tools.builtin.helpers import enum, i, make_tool, n, props, s

RESULTS_JS = """
() => [...document.querySelectorAll('ytd-video-renderer, ytd-rich-item-renderer')].slice(0, 20).map(e => {
  const a = e.querySelector('a#video-title, a#video-title-link');
  const ch = e.querySelector('ytd-channel-name a, #channel-name a');
  const meta = e.querySelector('#metadata-line, ytd-video-meta-block');
  return a ? {title: (a.getAttribute('title') || a.innerText || '').trim(),
              url: a.href, channel: ch ? ch.innerText.trim() : '',
              meta: meta ? meta.innerText.replace(/\\s+/g, ' ').trim() : ''} : null;
}).filter(Boolean)
"""

SKIP_AD_JS = """
() => { const b = document.querySelector('.ytp-skip-ad-button, .ytp-ad-skip-button-modern, .ytp-ad-skip-button');
        if (b) { b.click(); return true; } return false; }
"""

# action -> keyboard shortcut (YouTube's own)
YT_RESULTS = "https://www.youtube.com/results?search_query="
YTM_RESULTS = "https://music.youtube.com/search?q="

KEYS = {"fullscreen": "f", "captions": "c", "theater": "t", "next": "Shift+N", "previous": "Shift+P"}
VIDEO_ACTIONS = ["play", "pause", "toggle", "seek", "forward", "back", "volume", "mute", "unmute",
                 "speed", "loop", "fullscreen", "captions", "theater", "next", "previous", "skip_ad"]


def _duration(seconds) -> str:
    if not seconds:
        return ""

    seconds = int(seconds)

    return f"{seconds // 60}:{seconds % 60:02d}"


def ytdlp_search(query: str, limit: int) -> list[dict] | None:
    """Results via yt-dlp, or None when it is not available."""

    try:
        import yt_dlp

        options = {"quiet": True, "extract_flat": True, "skip_download": True, "no_warnings": True}

        with yt_dlp.YoutubeDL(options) as ydl:
            entries = ydl.extract_info(f"ytsearch{limit}:{query}", download=False).get("entries", [])
    except ImportError:
        binary = shutil.which("yt-dlp")

        if not binary:
            return None

        done = subprocess.run(
            [binary, "--flat-playlist", "--dump-json", "--no-warnings", f"ytsearch{limit}:{query}"],
            capture_output=True, text=True, timeout=45,
        )

        if done.returncode != 0:
            raise BrowserError(done.stderr.strip()[:200] or "yt-dlp failed")

        entries = [json.loads(line) for line in done.stdout.splitlines() if line.strip()]

    return [
        {"title": e.get("title", ""), "channel": e.get("channel") or e.get("uploader") or "",
         "duration": _duration(e.get("duration")),
         "url": e.get("url") or f"https://www.youtube.com/watch?v={e.get('id')}"}
        for e in entries if e
    ][:limit]


class VideoTools:
    def __init__(self, session: BrowserSession, search=ytdlp_search):
        self.session = session
        self._search = search

    def search(self, query: str, limit: int = 5, music: bool = False) -> list:
        limit = max(1, min(int(limit), 15))
        results = self._search(query, limit) if not music else None

        if results is not None:
            return results

        base = YTM_RESULTS if music else YT_RESULTS

        def scrape(sess):
            page = sess.page()
            page.goto(base + quote_plus(query), wait_until="domcontentloaded")
            _consent(page)

            try:
                page.wait_for_selector("ytd-video-renderer, ytmusic-responsive-list-item-renderer", timeout=10000)
            except Exception:
                pass

            sess.touch(page)

            return page.evaluate(RESULTS_JS)[:limit]

        return self.session.call(scrape)

    def play(self, query: str = "", url: str = "", index: int = 1, music: bool = False) -> dict:
        if not url:
            if not query:
                raise ValueError("Give a query or a url.")

            found = self.search(query, max(1, int(index)), music=music)

            if not found or len(found) < int(index):
                raise BrowserError(f"No video found for '{query}'.")

            url = found[int(index) - 1]["url"]

        def go(sess):
            context = sess.context()
            page = next((p for p in context.pages if not p.is_closed() and p.url in ("about:blank", "chrome://newtab/")),
                        None) or context.new_page()
            page.goto(url, wait_until="domcontentloaded")
            sess._page = page
            _consent(page)
            page.wait_for_selector("video", timeout=20000, state="attached")
            page.evaluate(VIDEO_ACT_JS, ["play", 0])
            page.wait_for_timeout(500)
            sess.touch(page)

            return page.evaluate(VIDEO_STATE_JS) or {"title": page.title(), "url": page.url}

        return self.session.call(go)

    def _video_page(self, sess):
        """The active page if it has media, else any tab that does."""

        page = sess.page()

        if page.evaluate(VIDEO_STATE_JS):
            return page

        for other in sess.context().pages:
            if not other.is_closed() and other.evaluate(VIDEO_STATE_JS):
                sess._page = other

                return other

        return None

    def status(self) -> dict:
        def get(sess):
            page = self._video_page(sess)

            if page is None:
                raise BrowserError("No video or audio is open in the browser.")

            sess.touch(page)

            return page.evaluate(VIDEO_STATE_JS)

        return self.session.call(get)

    def control(self, action: str, value: float | None = None) -> dict:
        if action not in VIDEO_ACTIONS:
            raise ValueError(f"action must be one of: {', '.join(VIDEO_ACTIONS)}")

        needs_value = {"seek", "forward", "back", "volume", "speed"}

        if action in needs_value and value is None:
            raise ValueError(f"'{action}' needs a value")

        def act(sess):
            page = self._video_page(sess)

            if page is None:
                raise BrowserError("No video or audio is open in the browser.")

            if action == "skip_ad":
                skipped = page.evaluate(SKIP_AD_JS)
                page.wait_for_timeout(300)

                return {**(page.evaluate(VIDEO_STATE_JS) or {}), "ad_skipped": skipped}

            if action in KEYS:
                page.keyboard.press(KEYS[action])
            else:
                page.evaluate(VIDEO_ACT_JS, [action, value if value is not None else 0])

            page.wait_for_timeout(300)
            sess.touch(page)

            return page.evaluate(VIDEO_STATE_JS)

        return self.session.call(act)


def _consent(page) -> None:
    """Dismiss the cookie dialog Google shows in some regions."""

    try:
        page.get_by_role("button", name=re.compile(r"^(reject all|accept all)$", re.I)).first.click(timeout=1500)
    except Exception:
        pass


def create_video_tools(session: BrowserSession, search=ytdlp_search) -> list:
    v = VideoTools(session, search)
    T = make_tool

    return [
        T("youtube.search", "Search YouTube and list the top videos with their links.", v.search,
          props(["query"], query=s("What to search for."), limit=i("How many results (default 5)."),
                music={"type": "boolean", "description": "Search YouTube Music."}),
          risk="low", category="youtube", capabilities=("network",)),
        T("youtube.play", "Play a YouTube video in Chrome: by search words (plays the top result, or "
          "result number `index`) or by link.", v.play,
          props(query=s("What to play, e.g. 'lofi hip hop'."), url=s("A video link instead."),
                index=i("Which search result (default 1)."),
                music={"type": "boolean", "description": "Use YouTube Music."}),
          category="youtube", tags=("needs-consent",), capabilities=("network",)),
        T("video.control", "Control the video or audio playing in the browser (YouTube, Netflix, Twitch, ...): "
          "play, pause, seek (seconds), forward/back (seconds), volume (0-100), mute, speed, "
          "fullscreen, captions, next, previous, skip_ad.", v.control,
          props(["action"], action=enum("What to do.", *VIDEO_ACTIONS),
                value=n("Seconds, percent or speed, for the actions that need one.")),
          category="video", tags=("needs-consent",)),
        T("video.status", "What is playing in the browser: title, position, volume, paused or not.",
          v.status, risk="low", category="video"),
    ]

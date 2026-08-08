import subprocess
import webbrowser
from urllib.parse import quote

from playwright.sync_api import sync_playwright

from jarvis.plugins.examples.youtube_music.browser import ensure_chromium


YOUTUBE_MUSIC_SEARCH = "https://music.youtube.com/search?q={}"


# ============================================================
# Search
# ============================================================

def search(query: str):

    url = YOUTUBE_MUSIC_SEARCH.format(
        quote(query)
    )

    webbrowser.open(url)

    return f"Opened YouTube Music search for: {query}"


# ============================================================
# Next Track
# ============================================================

def next_track():

    try:

        result = subprocess.run(
            ["playerctl", "next"],
            capture_output=True,
            text=True,
            timeout=5,
        )

        if result.returncode != 0:
            return "No active media player found."

        return "Skipped to next track."

    except FileNotFoundError:
        return "playerctl is not installed."

    except subprocess.TimeoutExpired:
        return "Music control timed out."


# ============================================================
# Play Song
# ============================================================
def play(query: str):

    try:

        if not ensure_chromium():
            return "Could not start Chromium."

        with sync_playwright() as p:

            print("[YT] Connecting to Chromium...")

            browser = p.chromium.connect_over_cdp(
                "http://127.0.0.1:9222"
            )

            print("[YT] Connected.")

            # ------------------------------------------------
            # Find pages
            # ------------------------------------------------

            pages = []

            for context in browser.contexts:
                pages.extend(context.pages)

            print(f"[YT] Open pages: {len(pages)}")

            if not pages:
                return "No Chromium pages found."

            # ------------------------------------------------
            # Find YouTube Music page
            # ------------------------------------------------

            page = None

            for current_page in pages:

                print(f"[YT] Page: {current_page.url}")

                if "music.youtube.com" in current_page.url:
                    page = current_page
                    break

            # ------------------------------------------------
            # Use first page if YouTube Music isn't open
            # ------------------------------------------------

            if page is None:
                page = pages[0]
                print("[YT] YouTube Music page not found.")

            # ------------------------------------------------
            # Open search
            # ------------------------------------------------

            search_url = (
                "https://music.youtube.com/search?q="
                + quote(query)
            )

            print(f"[YT] Opening: {search_url}")

            page.goto(
                search_url,
                wait_until="domcontentloaded",
                timeout=20000,
            )

            print("[YT] Search page loaded.")

            # Let YouTube Music render
            page.wait_for_timeout(5000)

            # ------------------------------------------------
            # Find actual song links
            # ------------------------------------------------

            print("[YT] Looking for song results...")

            song_links = page.locator(
                'a[href*="watch?v="]'
            )

            # Wait briefly for results
            try:
                song_links.first.wait_for(
                    state="attached",
                    timeout=10000,
                )
            except Exception:
                pass

            count = song_links.count()

            print(f"[YT] Song links found: {count}")

            if count == 0:
                return "No songs found."

            # ------------------------------------------------
            # Find first visible song
            # ------------------------------------------------

            first_song = None
            first_title = None

            for i in range(count):

                song = song_links.nth(i)

                try:

                    if not song.is_visible():
                        continue

                    href = song.get_attribute("href")

                    if not href:
                        continue

                    # Must actually be a watch URL
                    if "watch?v=" not in href:
                        continue

                    text = song.inner_text().strip()

                    if not text:
                        continue

                    first_song = song
                    first_title = text

                    print(
                        f"[YT] Selected first song: {first_title}"
                    )

                    print(
                        f"[YT] URL: {href}"
                    )

                    break

                except Exception:
                    continue

            if first_song is None:
                return "No visible song result found."

            # ------------------------------------------------
            # Play the first song
            # ------------------------------------------------

            print("[YT] Opening first song...")

            href = first_song.get_attribute("href")

            if href.startswith("http"):
                song_url = href
            else:
                song_url = (
                    "https://music.youtube.com/"
                    + href.lstrip("/")
                )

            print(f"[YT] Playing URL: {song_url}")

            # Navigate directly instead of clicking.
            # This avoids YouTube Music's hidden/virtualized
            # result elements causing click timeouts.

            page.goto(
                song_url,
                wait_until="domcontentloaded",
                timeout=20000,
            )

            print("[YT] Song page opened.")

            # ------------------------------------------------
            # Wait for playback
            # ------------------------------------------------

            page.wait_for_timeout(5000)

            print("[YT] Playback started.")

            return f"Playing: {first_title}"

    except Exception as e:

        return f"Music play error: {e}"
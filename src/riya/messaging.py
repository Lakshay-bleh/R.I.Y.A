"""Sending a message through the chat apps people already use (WhatsApp first), by driving the real app on the screen.

The order matters, because a message to the wrong person cannot be taken back:
  prepare: open the app (the installed app, else a new browser window), check it is logged in, search the name,
           open the first match, READ THE CHAT'S NAME OFF THE SCREEN, and only then type the text (nothing is sent);
  send:    read the screen again: it must still be the same chat with exactly that text waiting in the box;
           only then press Enter, and read the screen once more to see the message in the conversation.
The tools around this (message.prepare / message.send) put a spoken or tapped "approve" between the two steps.
"""

from __future__ import annotations

import difflib
import re
import shutil
import time
from dataclasses import dataclass

from riya.eyes import Eyes, EyesError


class MessagingError(RuntimeError):
    """A plain-words reason the message was not sent (said to the user as is)."""


@dataclass(frozen=True)
class Service:
    key: str
    name: str
    url: str
    window: str                      # a word in the window's title
    ready: tuple                     # on screen when the app is loaded and logged in
    logged_out: tuple                # on screen when it asks to log in
    search: str                      # what the search box says
    shortcut: str                    # the app's own "go to search" key, when clicking it fails
    compose: str                     # the message box's placeholder
    nothing_found: tuple = ("no chats, contacts", "no results", "nothing found", "no matches")
    ignore: tuple = ()               # words in the chat header that are not the chat's name
    header: tuple = (0.105, 0.20)    # where the chat's name sits, as fractions of the screen's height
    list_from: float = 0.20          # the chat list (search results) starts below this fraction of the height
    pane_from: float = 0.36          # the open chat starts right of this fraction of the width


SERVICES = {
    "whatsapp": Service(
        "whatsapp", "WhatsApp", "https://web.whatsapp.com", "whatsapp",
        ready=("start a new chat", "unread", "favourites", "favorites", "archived"),
        logged_out=("scan the qr", "scan to log in", "log in to whatsapp", "link with phone number", "steps to log in", "use whatsapp on your computer"),
        search="Search or start a new chat", shortcut="ctrl+alt+/", compose="Type a message",
        ignore=("click here", "online", "typing", "last seen", "open in app", "web.whatsapp", "contact info", "tap here", "business account")),
    "telegram": Service(
        "telegram", "Telegram", "https://web.telegram.org/a/", "telegram",
        ready=("saved messages", "new group", "archived chats", "search"),
        logged_out=("log in to telegram", "scan from mobile", "quick log in using qr", "your phone number"),
        search="Search", shortcut="ctrl+k", compose="Message",
        ignore=("online", "last seen", "typing", "subscribers", "members", "bot")),
    "slack": Service(
        "slack", "Slack", "https://app.slack.com/client", "slack",
        ready=("threads", "direct messages", "home", "more unreads"),
        logged_out=("sign in to slack", "enter your email", "sign in with google", "workspace url"),
        search="Search", shortcut="ctrl+k", compose="Message",
        ignore=("pins", "bookmarks", "add a bookmark", "huddle", "members")),
}
SERVICE_WORDS = {"whatsapp": "whatsapp", "whats app": "whatsapp", "watsapp": "whatsapp", "whatsap": "whatsapp", "wa": "whatsapp",
                 "telegram": "telegram", "slack": "slack"}
MAX_TEXT = 600
SIDE = (0.0, 0.10, 0.42, 0.50)       # the top of the chat list
SIDE_TOP = (0.0, 0.10, 0.42, 0.30)   # the search box
HEADER = (0.30, 0.10, 1.0, 0.22)     # the open chat's name
LIST = (0.0, 0.20, 0.42, 0.60)       # the chat list (search results)
BOTTOM = (0.30, 0.80, 1.0, 1.0)      # the message box
CHAT = (0.30, 0.55, 1.0, 1.0)        # the end of the conversation
PAGE = (0.0, 0.10, 1.0, 0.80)
BROWSERS = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "brave-browser", "microsoft-edge", "firefox")


# ------------------------------------------------------------------------------------------- reading the picture


def tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.lower())


def squash(text: str) -> str:
    return " ".join(tokens(text))


def group_lines(items: list) -> list:
    """OCR sometimes returns single words: put the words of one line back together, left to right."""

    rows: list[list] = []

    for item in sorted(items, key=lambda i: (i["box"][1] + i["box"][3] / 2, i["box"][0])):
        centre = item["box"][1] + item["box"][3] / 2
        height = max(item["box"][3], 8)

        for row in rows:
            last = row[-1]

            if abs((last["box"][1] + last["box"][3] / 2) - centre) <= height * 0.6 and 0 <= item["box"][0] - (last["box"][0] + last["box"][2]) <= height * 2.5:
                row.append(item)

                break

        else:
            rows.append([item])

    grouped = []

    for row in rows:
        row.sort(key=lambda i: i["box"][0])
        x0 = row[0]["box"][0]
        y0 = min(i["box"][1] for i in row)
        x1 = max(i["box"][0] + i["box"][2] for i in row)
        y1 = max(i["box"][1] + i["box"][3] for i in row)
        grouped.append({"text": " ".join(i["text"] for i in row), "box": [x0, y0, x1 - x0, y1 - y0]})

    return grouped


def _centre(line: dict) -> tuple:
    x, y, w, h = line["box"]

    return x + w / 2, y + h / 2


def header_title(lines: list, size: tuple, service: Service) -> str:
    """The name of the open chat: the top line of the chat pane (below the browser's own bar)."""

    width, height = size
    top, bottom = service.header
    found = []

    for line in group_lines(lines):
        x, y = _centre(line)
        low = line["text"].lower()

        if x < width * service.pane_from or not (height * top <= y <= height * bottom):
            continue

        if any(word in low for word in service.ignore) or not tokens(line["text"]):
            continue

        found.append((y, line["box"][0], line["text"].strip()))

    return min(found)[2] if found else ""


def compose_top(length: int = 0) -> float:
    return max(0.78, 0.935 - 0.03 * (length // 90))


STAMP = re.compile(r"\b\d{1,2}[.:]\d{2}\s*(?:am|pm)\b", re.I)


def compose_rows(lines: list, size: tuple, service: Service, length: int = 0) -> list[str]:
    """The lines in the message box: the last strip of the chat pane (taller for a long message, which wraps upward).
    Lines carrying a time stamp are sent messages above the box, not the draft."""

    width, height = size
    top = compose_top(length)
    rows = []

    for line in group_lines(lines):
        x, y = _centre(line)

        if x >= width * service.pane_from and y >= height * top and service.compose.lower() not in line["text"].lower() and not STAMP.search(line["text"]):
            rows.append((y, line["text"]))

    return [text for _y, text in sorted(rows)]


def compose_text(lines: list, size: tuple, service: Service, length: int = 0) -> str:
    return " ".join(compose_rows(lines, size, service, length))


def chat_candidates(lines: list, size: tuple, service: Service, wanted: str) -> list[str]:
    """Distinct chats in the list (the search results) whose name has every word that was asked for."""

    width, height = size
    found = []

    for line in group_lines(lines):
        x, y = _centre(line)

        if x < width * service.pane_from and y > height * service.list_from and name_matches(wanted, line["text"]) and line["text"] not in found:
            found.append(line["text"])

    return found


def name_matches(wanted: str, title: str) -> bool:
    """Every word asked for is a word of the title (small mishearings allowed)."""

    have = tokens(title)
    want = tokens(wanted)

    if not want or not have:
        return False

    return all(any(w == h or (len(w) > 3 and difflib.SequenceMatcher(None, w, h).ratio() >= 0.8) for h in have) for w in want)


def name_exact(wanted: str, title: str) -> bool:
    """Same as name_matches, but with no fuzziness: safe enough to send without asking again."""

    have = set(tokens(title))
    want = tokens(wanted)

    return bool(want) and all(w in have for w in want)


def text_in_box(text: str, box) -> bool:
    """The typed message is what the box holds, and nothing else was in it before. `box` is the box's text, or its rows:
    a short message must be one row of its own (another window's text in the same strip does not matter), a long one the rows together."""

    wanted = squash(text)
    rows = [box] if isinstance(box, str) else list(box)

    def close(a, b):
        return bool(a) and bool(b) and difflib.SequenceMatcher(None, a[:300], b[:300]).ratio() >= 0.85

    return any(close(wanted, squash(row)) for row in rows) or close(wanted, squash(" ".join(rows)))


def tidy(text: str) -> str:
    """One line: a line break typed into the box would send the message half way."""

    return re.sub(r"\s+", " ", text or "").strip()[:MAX_TEXT]


# ---------------------------------------------------------------------------------------------- the messenger


class Messenger:
    def __init__(self, eyes: Eyes | None = None, sleep=time.sleep, clock=time.monotonic, which=shutil.which, spawn=None, apps=None, look=None, open_timeout: float = 60.0, trace=None):
        self.eyes = eyes or Eyes()
        self.sleep = sleep
        self.clock = clock
        self.which = which
        self._spawn = spawn
        self._apps = apps
        self._look_override = look
        self.open_timeout = open_timeout
        self._current = None
        self._trace = trace
        self._t0 = clock()

    def trace(self, step: str, **info) -> None:
        """One line per step in ~/.riya/voice.log (what was seen, how long it took), so a failed message can be explained."""

        try:
            if self._trace is None:
                from riya.wake.voicelog import log_turn as writer
            else:
                writer = self._trace

            writer(event="message-step", step=step, seconds=round(self.clock() - self._t0, 1), **info)

        except Exception:
            pass

    # -- the screen

    def _look(self, *regions) -> tuple:
        """(OCR lines, (width, height)): lines are in full-screenshot pixels. `regions` are (left, top, right, bottom) strips as
        fractions of the screenshot: reading only the strips that matter is several times faster than the whole screen."""

        if self._look_override is not None:
            return self._look_override(*regions)

        seen = self._tree_look(regions)

        if seen is not None:
            return seen

        import os

        path = self.eyes.shot()
        extra = []

        try:
            from PIL import Image

            image = Image.open(path)
            size = image.size
            lines = []

            for region in regions or [None]:
                if region is None:
                    lines += self.eyes.ocr(path)

                    continue

                left, top, right, bottom = (int(region[0] * size[0]), int(region[1] * size[1]), int(region[2] * size[0]), int(region[3] * size[1]))
                crop = f"{path}.{len(extra)}.png"
                extra.append(crop)
                image.crop((left, top, right, bottom)).save(crop)

                for line in self.eyes.ocr(crop):
                    line["box"] = [line["box"][0] + left, line["box"][1] + top, line["box"][2], line["box"][3]]
                    lines.append(line)

            return lines, size

        finally:
            for leftover in [path, *extra]:
                try:
                    os.remove(leftover)
                except OSError:
                    pass

    def _tree_look(self, regions) -> tuple | None:
        """The page read from the browser's accessibility tree (exact, silent, no picture) when it exposes the page; else None."""

        try:
            view = self.eyes.snapshot()

        except Exception:
            return None

        if not view.get("page") or not view.get("screen"):
            return None

        rows = list(view.get("text_at") or [])
        rows += [{"text": f.get("value") or f.get("name", ""), "box": f.get("box")} for f in view.get("fields", []) if f.get("box")]
        rows = [r for r in rows if r.get("box") and r.get("text")]

        if len(rows) < 8:
            return None

        width, height = view["screen"][:2]

        if regions:
            rows = [r for r in rows if any(g[0] * width <= r["box"][0] + r["box"][2] / 2 <= g[2] * width
                                           and g[1] * height <= r["box"][1] + r["box"][3] / 2 <= g[3] * height for g in regions)]

        return [{"text": r["text"], "box": list(r["box"])} for r in rows], (width, height)

    def _guard(self) -> None:
        """Keys go to whatever window has the keyboard (another program or lane may take it): check it is still the chat app."""

        service = self._current

        if service is None:
            return

        for _attempt in range(2):
            active = [w for w in self.eyes.windows() if w.get("active")]

            if active and service.window in active[0]["title"].lower():
                return

            title = self._window(service)

            if title is None:
                raise MessagingError(f"The {service.name} window went away, so I stopped and sent nothing")

            self.eyes.window("focus", title)
            self.sleep(0.5)

        raise MessagingError(f"Another window kept taking the keyboard, so I stopped before typing in {service.name}")

    def _press(self, combo: str, times: int = 1) -> None:
        self._guard()
        self.eyes.helper("input", {"steps": [{"k": "key", "combo": combo}] * times})

    def _type(self, text: str) -> None:
        self._guard()
        self.eyes.helper("input", {"steps": [{"k": "type", "text": text}]})

    # -- opening the app

    def _window(self, service: Service) -> str | None:
        found = [w for w in self.eyes.windows() if service.window in w["title"].lower()]
        found.sort(key=lambda w: (not w.get("active", False), w.get("minimised", False)))

        return found[0]["title"] if found else None

    def _launch(self, service: Service) -> str:
        """Start the app: an installed (non-browser-shortcut) app if there is one, else a NEW browser window on the website."""

        from riya.wake.apps import find_app, installed_apps, spawn_detached

        apps = self._apps if self._apps is not None else installed_apps()
        app = find_app(service.name, apps)

        # a browser "app shortcut" (--app-id) is just the website in a frame, and may not start: use a browser window instead
        if app is not None and "chrome-" not in app.app_id and "--app-id" not in _exec_line(app.path):
            from riya.wake.apps import launch

            (self._spawn or launch)(app)

            return f"the {app.name} app"

        browser = next((b for b in BROWSERS if self.which(b)), None)

        if browser is None:
            raise MessagingError(f"{service.name} is not installed and there is no browser to open {service.name} Web in")

        from riya.wake.apps import A11Y_FLAG, CHROMIUM_BINARIES

        # a browser that starts with page accessibility on can be read from its tree: exact, silent, fast
        argv = [self.which(browser), *([A11Y_FLAG] if browser in CHROMIUM_BINARIES else []), "--new-window", service.url]

        if self._spawn is not None:
            self._spawn(argv)
        else:
            spawn_detached(argv)

        return f"{service.name} Web in a new browser window"

    def open(self, service: Service) -> str:
        """The app's window, in front, loaded and logged in. Returns its title."""

        title = self._window(service)
        opened = ""

        if title is None:
            opened = self._launch(service)
            end = self.clock() + self.open_timeout

            while title is None and self.clock() < end:
                self.sleep(1.0)
                title = self._window(service)

            if title is None:
                raise MessagingError(f"I started {opened} but no {service.name} window appeared")

        self.eyes.window("focus", title)
        self.trace("window", title=title[:60], launched=opened or None, active=[w["title"][:40] for w in self.eyes.windows() if w.get("active")][:2])
        self._wait_ready(service)
        self.trace("ready")

        return title

    def _wait_ready(self, service: Service) -> None:
        end = self.clock() + 45

        while True:
            lines, _size = self._look(SIDE)
            screen = " ".join(line["text"] for line in lines).lower()

            if any(marker in screen for marker in service.ready) and not any(marker in screen for marker in service.logged_out):
                return

            lines, _size = self._look(PAGE)  # not the chat list: log-in page, "open in another window", or still loading
            screen = " ".join(line["text"] for line in lines).lower()

            if any(marker in screen for marker in service.logged_out):
                raise MessagingError(f"{service.name} is not logged in on this computer. Log in once (scan the code with your phone), then ask me again.")

            if "open in another window" in screen or "use here" in screen:
                try:
                    self.eyes.click("Use here")  # WhatsApp Web lives in one window at a time

                except EyesError:
                    pass

                self.sleep(3.0)

            elif any(marker in screen for marker in service.ready):
                return

            if self.clock() >= end:
                raise MessagingError(f"{service.name} did not finish loading, so I did not send anything")

            self.sleep(2.0)

    # -- the steps

    def _open_chat(self, service: Service, contact: str) -> tuple:
        """Search the name, open the first match. Returns (chat title, other chats that also match)."""

        self._press("Escape")  # clears an old search; harmless anywhere else
        typed = False

        for how in ("shortcut", "click"):
            if how == "shortcut":
                self._press(service.shortcut)
            else:
                try:
                    self._guard()
                    self.eyes.click(service.search)

                except EyesError:
                    continue

            self.sleep(0.4)
            self._type(contact)
            self.sleep(1.2)
            lines, size = self._look(SIDE_TOP)

            state = self._search_state(lines, size, service, contact)
            self.trace("search", how=how, state=state, seen=[g["text"][:30] for g in group_lines(lines)][:8])

            if state == "dirty":
                # the keys landed in the search box, but an old search was still in it: replace the whole box (safe, it is the search box)
                self._press("ctrl+a")
                self._type(contact)
                self.sleep(1.2)
                lines, size = self._look(SIDE_TOP)
                state = self._search_state(lines, size, service, contact)
                self.trace("search", how="replaced", state=state, seen=[g["text"][:30] for g in group_lines(lines)][:8])

            if state == "ok":
                typed = True

                break

            self._press("BackSpace", len(contact))  # the keys went somewhere else: take them back, and never press Enter

        if not typed:
            raise MessagingError(f"I could not get into the {service.name} search box, so I stopped and sent nothing")

        for _ in range(6):  # the results take a moment: pressing Enter before they are listed would open nothing
            found, _size = self._look(LIST)
            listed = " ".join(line["text"] for line in found).lower()

            if any(word in listed for word in ("chats", "contacts", "messages") + service.nothing_found):
                break

            self.sleep(1.0)

        self._press("Return")
        title = ""

        for _ in range(5):  # and the chat takes a moment to open
            self.sleep(1.0)
            lines, size = self._look(HEADER, LIST)  # the search results stay listed beside the chat that opened: one look reads both
            title = header_title(lines, size, service)

            if (title and name_matches(contact, title)) or any(word in " ".join(line["text"] for line in lines).lower() for word in service.nothing_found):
                break

        candidates = chat_candidates(lines, size, service, contact)
        self.trace("chat", header=title, matches=len(candidates))
        screen = " ".join(line["text"] for line in lines).lower()

        if any(word in screen for word in service.nothing_found):
            self._press("Escape")

            raise MessagingError(f"I could not find anyone called {contact} in {service.name}")

        if not title or not name_matches(contact, title):
            self._press("Escape")

            raise MessagingError(f"I searched {service.name} for {contact}, but the chat that opened was "
                                 f"{title or 'not one I could read'}, so I stopped and sent nothing")

        return title, candidates

    @staticmethod
    def _search_state(lines: list, size: tuple, service: Service, contact: str) -> str:
        """"ok": the name just typed is in the search box (the top of the chat list). "dirty": it is there but with more
        (an old search was still in the box). "no": not there, so the keys went somewhere else."""

        width, height = size
        band = " ".join(line["text"] for line in group_lines(lines)
                        if _centre(line)[0] < width * service.pane_from and height * service.header[0] <= _centre(line)[1] <= height * service.list_from)
        want = "".join(tokens(contact))

        if not want:
            return "no"

        for token in tokens(band):
            if token == want or (len(want) > 3 and difflib.SequenceMatcher(None, want, token).ratio() >= 0.85):
                return "ok"

        if want in "".join(tokens(band)) and name_matches(contact, band) is False:
            return "dirty"

        return "ok" if name_matches(contact, band) else "no"

    def prepare(self, service_key: str, contact: str, text: str) -> dict:
        """Everything except pressing send. Raises MessagingError with a plain reason."""

        service = SERVICES.get((service_key or "whatsapp").lower())
        text = tidy(text)
        contact = tidy(contact)

        if service is None:
            raise MessagingError(f"I can message on {', '.join(s.name for s in SERVICES.values())}, not {service_key}")

        if not contact:
            raise MessagingError("Who should I message?")

        if not text:
            raise MessagingError(f"What should I say to {contact}?")

        window = self.open(service)
        self._current = service
        title, candidates = self._open_chat(service, contact)

        for attempt in (1, 2):
            if attempt == 2:
                try:
                    self.eyes.click(service.compose)  # the chat did not have the keyboard: click its message box and try once more

                except EyesError:
                    break

            self._type(text)
            self.sleep(0.6)
            lines, size = self._look(BOTTOM)
            self.trace("typed", attempt=attempt, box=compose_text(lines, size, service, len(text))[:80])

            if text_in_box(text, compose_rows(lines, size, service, len(text))):
                break

            self._press("BackSpace", len(text))  # take back exactly what was typed; a draft that was already there stays

            if squash(text) in squash(compose_text(lines, size, service, len(text))):
                break  # it did land, next to an old draft: typing again would not help

        if not text_in_box(text, compose_rows(lines, size, service, len(text))):
            raise MessagingError(f"I could not type into the chat with {title} (or there is already a draft in it), so I did not add to it. Nothing was sent")

        return {"ready": True, "service": service.key, "chat": title, "text": text, "window": window,
                "exact": name_exact(contact, title) and len(candidates) <= 1, "matches": len(candidates)}

    def _check(self, service: Service, chat: str, text: str) -> None:
        self.eyes.window("focus", self._window(service) or service.window)
        lines, size = self._look(HEADER, BOTTOM)
        title = header_title(lines, size, service)

        if not title or squash(title) != squash(chat):
            raise MessagingError(f"The open chat is {title or 'not one I can read'}, not {chat}, so I did not send anything")

        if not text_in_box(text, compose_rows(lines, size, service, len(text))):
            raise MessagingError(f"The message is no longer waiting in the chat with {chat}, so I did not send anything")

    def send(self, service_key: str, chat: str, text: str) -> dict:
        """Press send, but only if the screen still shows `chat` with `text` waiting. Reads the result back."""

        service = SERVICES.get((service_key or "whatsapp").lower())
        text = tidy(text)

        if service is None:
            raise MessagingError(f"I do not know {service_key}")

        self._current = service
        self._check(service, chat, text)
        self._press("Return")
        self.sleep(1.8)
        lines, size = self._look(HEADER, CHAT)
        left = compose_text(lines, size, service, len(text))
        width, height = size
        above = " ".join(line["text"] for line in group_lines(lines)
                         if _centre(line)[0] >= width * service.pane_from and height * service.header[1] <= _centre(line)[1] < height * compose_top(len(text)))
        shown = squash(text)[:40] in squash(above)
        self.trace("sent", chat=chat, shown=bool(shown), box=left[:60])
        cleared = not text_in_box(text, left) and squash(text)[:20] not in squash(left)

        return {"sent": True, "chat": chat, "confirmed": bool(shown and cleared), "service": service.name}

    def discard(self, service_key: str, chat: str, text: str) -> dict:
        """Take back a typed, unsent message (only when the screen still shows that exact text in that chat)."""

        service = SERVICES.get((service_key or "whatsapp").lower())
        text = tidy(text)

        if service is None:
            return {"discarded": False}

        self._current = service

        try:
            self._check(service, chat, text)

        except MessagingError:
            return {"discarded": False}

        self._press("BackSpace", len(text))

        return {"discarded": True}


def _exec_line(path: str) -> str:
    try:
        text = open(path, encoding="utf-8", errors="replace").read()

    except OSError:
        return ""

    return " ".join(line for line in text.splitlines() if line.startswith("Exec="))

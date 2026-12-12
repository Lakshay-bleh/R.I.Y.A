"""The fast path: common spoken commands run directly, with no language model.

"set the volume to 30", "what is my battery", "open YouTube and play lofi music",
"lock the screen" ... are recognised with patterns and executed in well under a
second. Anything that is not clearly one of these goes to the AI agent.

Only benign actions live here: the OS-control tools (volume, brightness, battery,
lock, Wi-Fi, Bluetooth, screenshot, media keys), opening a web address or one of a
fixed list of everyday apps, a web search, the time, and the weather. Nothing here
runs arbitrary programs or deletes anything.
"""

from __future__ import annotations

import datetime
import re
import shutil
import subprocess
import sys
import webbrowser
from dataclasses import dataclass
from urllib.parse import quote_plus

WORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
         "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
         "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
         "hundred": 100, "half": 50, "full": 100, "max": 100, "maximum": 100}
FILLER = re.compile(r"^(?:(?:hey|hi|ok|okay|please|could you|can you|would you|will you|riya|ria|rhea)[ ,]+)+")
ONE_WORD = {"mute", "unmute", "pause", "play", "resume", "next", "previous", "skip", "screenshot", "lock", "battery", "time"}


def normalise(text: str) -> str:
    text = text.lower().replace("wi-fi", "wifi").replace("wi fi", "wifi")
    text = re.sub(r"[^\w\s%.'-]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    text = FILLER.sub("", text).strip(" .")

    # "Riya open ..." said in one breath is often written "Riya re-open ..."
    return re.sub(r"^re-?(open|start|launch)\b", r"\1", text)


def to_number(token: str) -> int | None:
    token = token.strip().rstrip("%").replace("percent", "").strip()

    if token.isdigit():
        return int(token)

    parts = token.replace("-", " ").split()
    total = 0

    for part in parts:
        if part not in WORDS:
            return None

        total += WORDS[part]

    return total if parts else None


@dataclass
class Intent:
    name: str
    run: object  # run(runner) -> spoken/shown answer
    changes: bool = False  # alters something: shown as "I heard: ..." before it runs
    heard: str = ""
    stream: object = None  # stream() -> ("step"|"text"|"sources", value) events, for answers shown as they are written


def clamp(value: int) -> int:
    return max(0, min(100, int(value)))


# ----------------------------------------------------------------------------------- actions


def _volume_set(level):
    return lambda run: f"Volume set to {run('os.volume_set', {'level': clamp(level)})['volume']} percent."


def _step(tool_get, tool_set, key, label, delta):
    def go(run):
        now = int(run(tool_get, {})[key])
        new = clamp(now + delta)
        run(tool_set, {"level": new})

        return f"{label} {new} percent."

    return go


def _mute(muted: bool):
    return lambda run: (run("os.mute", {"muted": muted}), "Muted." if muted else "Unmuted.")[1]


def _battery(run) -> str:
    info = run("os.battery", {})

    if not info.get("present"):
        return "This computer has no battery."

    return f"Battery is at {round(info['percent'])} percent, {'charging' if info['plugged_in'] else 'not charging'}."


def _time(_run) -> str:
    return "It is " + datetime.datetime.now().strftime("%I:%M %p").lstrip("0") + "."


def _date(_run) -> str:
    return "Today is " + datetime.datetime.now().strftime("%A, %d %B %Y") + "."


def _lock(run) -> str:
    run("os.lock", {})

    return "Locked."


def _screenshot(run) -> str:
    import os
    import time

    folder = os.path.join(os.path.expanduser("~"), "Pictures")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, time.strftime("riya-screenshot-%Y%m%d-%H%M%S.png"))
    run("os.screenshot", {"path": path})

    return f"Saved a screenshot to {path}."


def _radio(tool, name, on: bool):
    return lambda run: (run(tool, {"enabled": on}), f"{name} {'on' if on else 'off'}.")[1]


def _media(action: str):
    return lambda run: (run("os.media_control", {"action": action}), action.replace("_", " ").capitalize() + ".")[1]


def open_url(url: str, opener=None) -> bool:
    if not url.startswith(("http://", "https://")):
        raise ValueError("only web addresses are opened")

    return bool((opener or webbrowser.open)(url))


def _url(url: str, said: str):
    return lambda run: (open_url(url), said)[1]


def first_video(query: str, get=None) -> str | None:
    """The first YouTube result for a search (its video id), or None. Reaching YouTube is the user's request."""

    from riya.local.policy import allow_network

    try:
        with allow_network():
            if get is None:
                import requests

                text = requests.get("https://www.youtube.com/results", params={"search_query": query}, timeout=6,
                                    headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"}).text
            else:
                text = get(query)

    except Exception:
        return None

    found = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', text or "")

    return found.group(1) if found else None


def _play_youtube(query: str, get=None):
    def go(run):
        video = first_video(query, get)

        if video:
            open_url(f"https://www.youtube.com/watch?v={video}")

            return f"Playing {query} on YouTube."

        open_url("https://www.youtube.com/results?search_query=" + quote_plus(query))

        return f"Here are YouTube results for {query}."

    return go


APPS = {
    "linux": {"terminal": ["gnome-terminal"], "calculator": ["gnome-calculator"], "files": ["nautilus"], "file manager": ["nautilus"],
              "settings": ["gnome-control-center"], "text editor": ["gedit"]},
    "darwin": {"terminal": ["open", "-a", "Terminal"], "calculator": ["open", "-a", "Calculator"], "files": ["open", "-a", "Finder"],
               "settings": ["open", "-a", "System Settings"], "notes": ["open", "-a", "Notes"]},
    "win32": {"terminal": ["wt"], "calculator": ["calc"], "notepad": ["notepad"], "files": ["explorer"], "file manager": ["explorer"],
              "settings": ["cmd", "/c", "start", "ms-settings:"], "paint": ["mspaint"]},
}
SITES = {"youtube": "https://www.youtube.com", "gmail": "https://mail.google.com", "google": "https://www.google.com",
         "github": "https://github.com", "maps": "https://maps.google.com", "wikipedia": "https://www.wikipedia.org",
         "browser": "https://www.google.com", "the browser": "https://www.google.com", "netflix": "https://www.netflix.com",
         "spotify": "https://open.spotify.com", "whatsapp": "https://web.whatsapp.com", "chatgpt": "https://chatgpt.com"}


def _open_thing(name: str, system: str | None = None, popen=subprocess.Popen, which=shutil.which, opener=None):
    name = name.strip().strip(".")
    system = system or sys.platform
    table = APPS["linux" if system.startswith("linux") else system] if (system.startswith("linux") or system in APPS) else {}

    def go(run):
        if name in SITES:
            open_url(SITES[name], opener)

            return f"Opening {name}."

        if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+(/\S*)?", name):
            open_url("https://" + name, opener)

            return f"Opening {name}."

        command = table.get(name)

        if command is not None and which(command[0]):
            popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)

            return f"Opening {name}."

        from riya.wake.apps import find_app, installed_apps, launch

        app = find_app(name, installed_apps(system))

        if app is None:
            raise LookupError(f"I could not find an app called {name} on this computer")

        launch(app, system)

        return f"Opening {app.name}."

    return go


WEATHER_WORDS = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy", 48: "foggy", 51: "light drizzle", 53: "drizzle",
                 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 71: "light snow", 73: "snow", 75: "heavy snow",
                 80: "rain showers", 81: "rain showers", 82: "heavy showers", 95: "a thunderstorm", 96: "a thunderstorm", 99: "a thunderstorm"}


def weather_for(city: str, get=None) -> str:
    """Current weather from Open-Meteo (no key). Reaching it is the user's explicit request."""

    from riya.local.policy import allow_network

    if get is None:
        import requests

        get = lambda url, **kw: requests.get(url, timeout=10, **kw).json()

    try:
        with allow_network():
            found = get("https://geocoding-api.open-meteo.com/v1/search", params={"name": city, "count": 1}).get("results") or []

            if not found:
                return f"I could not find a place called {city}."

            place = found[0]
            now = get("https://api.open-meteo.com/v1/forecast",
                      params={"latitude": place["latitude"], "longitude": place["longitude"], "current_weather": "true"})["current_weather"]

    except Exception:
        return "I could not reach the weather service."

    sky = WEATHER_WORDS.get(int(now.get("weathercode", 0)), "mixed")

    return f"In {place['name']} it is {round(now['temperature'])} degrees and {sky}, wind {round(now['windspeed'])} kilometres per hour."


# ------------------------------------------------------------------------------------------ matching


def match(text: str, system: str | None = None) -> Intent | None:
    t = normalise(text)

    if not t or len(t.split()) > 14:
        return None

    heard = t
    # "what is my battery and volume" is two requests: leave it to the agent rather than answer half
    compound = bool(re.search(r"\b(?:and|then|also|after that|before)\b", t))
    web = ("youtube", "search", "open")

    def intent(name, run, changes=False):
        if compound and name not in web and not name.startswith(web):
            return None

        return Intent(name, run, changes, heard)

    # volume
    m = re.fullmatch(r"(?:set |turn |change |make |put )?(?:the )?(?:volume|sound)(?: level)?(?: to| at)? ([\w -]+?)(?: percent| ?%)?", t)

    if m and (n := to_number(m.group(1))) is not None:
        return intent("volume", _volume_set(n), True)

    if re.fullmatch(r"(?:turn |make )?(?:it |the volume |the sound )?(?:up|louder)|(?:volume|sound) up|(?:raise|increase|turn up) (?:the )?(?:volume|sound)|louder", t):
        return intent("volume up", _step("os.volume_get", "os.volume_set", "volume", "Volume", +10), True)

    if re.fullmatch(r"(?:turn |make )?(?:it |the volume |the sound )?(?:down|quieter|softer)|(?:volume|sound) down|(?:lower|reduce|decrease|turn down) (?:the )?(?:volume|sound)|quieter", t):
        return intent("volume down", _step("os.volume_get", "os.volume_set", "volume", "Volume", -10), True)

    if re.fullmatch(r"mute(?: (?:the )?(?:volume|sound|speakers|computer|laptop))?|silence", t):
        return intent("mute", _mute(True), True)

    if re.fullmatch(r"unmute(?: (?:the )?(?:volume|sound|speakers))?|turn (?:the )?sound back on", t):
        return intent("unmute", _mute(False), True)

    # brightness
    m = re.fullmatch(r"(?:set |turn |change |make )?(?:the )?(?:screen )?brightness(?: level)?(?: to| at)? ([\w -]+?)(?: percent| ?%)?", t)

    if m and (n := to_number(m.group(1))) is not None:
        return intent("brightness", lambda run, n=n: f"Brightness set to {run('os.brightness_set', {'level': clamp(n)})['brightness']} percent.", True)

    if re.fullmatch(r"(?:turn |make )?(?:the )?(?:screen |brightness )?(?:up|brighter)|increase (?:the )?brightness|brightness up", t):
        return intent("brightness up", _step("os.brightness_get", "os.brightness_set", "brightness", "Brightness", +15), True)

    if re.fullmatch(r"(?:turn |make )?(?:the )?(?:screen |brightness )?(?:down|dimmer|darker)|(?:decrease|lower|reduce) (?:the )?brightness|brightness down|dim (?:the )?screen", t):
        return intent("brightness down", _step("os.brightness_get", "os.brightness_set", "brightness", "Brightness", -15), True)

    # information
    if re.search(r"\bbattery\b", t) and re.match(r"(?:what|how|check|show|tell|battery|is|do)", t):
        return intent("battery", _battery)

    if re.fullmatch(r"(?:what(?:'s| is) )?(?:the )?(?:current )?time(?: is it| now| please)?|what time is it(?: now)?|tell me the time|time", t):
        return intent("time", _time)

    if re.fullmatch(r"(?:what(?:'s| is) )?(?:the |today's |todays )?(?:date|day)(?: today| is it)?|what day is it(?: today)?", t):
        return intent("date", _date)

    m = re.fullmatch(r"(?:what(?:'s| is) )?(?:the )?weather(?: like)?(?: (?:in|at|for) ([a-z .'-]+?))?(?: today| now| right now)?", t)

    if m and m.group(1):
        return intent("weather", lambda run, c=m.group(1): weather_for(c.title()))

    # "tell me what the weather is like in Delhi today" (and the same said in another language, translated)
    m = re.search(r"\bweather\b(?: is| like| is like)* (?:in|at|for) ([a-z .'-]+?)(?: today| now| right now| at the moment)?$", t)

    if m and not re.search(r"\b(?:tomorrow|yesterday|week|weekend|forecast|will it|was)\b", t) and len(m.group(1).split()) <= 3:
        return intent("weather", lambda run, c=m.group(1): weather_for(c.title()))

    # system actions
    if re.fullmatch(r"lock(?: (?:the |my )?(?:screen|computer|laptop|pc|it))?", t):
        return intent("lock", _lock, True)

    if re.fullmatch(r"(?:take (?:a )?|grab (?:a )?)?screenshot(?: of (?:the |my )?screen)?|take a screen shot|capture (?:the )?screen", t):
        return intent("screenshot", _screenshot, True)

    m = re.fullmatch(r"(?:turn|switch|put) (on|off) (?:the |my )?(wifi|bluetooth)|(enable|disable) (?:the |my )?(wifi|bluetooth)", t)

    if m:
        on = (m.group(1) or {"enable": "on", "disable": "off"}[m.group(3)]) == "on"
        which = m.group(2) or m.group(4)

        return intent(which, _radio("os.wifi_set" if which == "wifi" else "os.bluetooth_set", "Wi-Fi" if which == "wifi" else "Bluetooth", on), True)

    media = {"pause": "pause", "pause music": "pause", "pause the music": "pause", "play": "play", "resume": "play", "play music": "play",
             "resume music": "play", "next": "next", "next song": "next", "next track": "next", "skip": "next", "skip song": "next",
             "previous": "previous", "previous song": "previous", "previous track": "previous", "play pause": "play_pause", "stop music": "pause"}

    if t in media:
        return intent("media " + media[t], _media(media[t]))

    # the web
    m = (re.fullmatch(r"(?:open )?youtube(?: and)? (?:play|search(?: for)?|find) (.+)", t)
         # "on" is often heard glued to the word before it ("takon youtube"), so it is optional here
         or re.fullmatch(r"(?:play|search(?: for)?|find) (.+?)(?: (?:on|in|at|from))? youtube", t)
         or re.fullmatch(r"(?:open youtube and |go to youtube and )(?:play|search(?: for)?) (.+)", t))

    if m:
        query = re.sub(r"(on|in)$", "", m.group(1).strip()).strip() or m.group(1).strip()

        if t.startswith(("search", "find")) or " search" in t[:20]:
            return intent("youtube", _url("https://www.youtube.com/results?search_query=" + quote_plus(query), f"Searching YouTube for {query}."))

        return intent("youtube", _play_youtube(query))

    # "play <song>" with no app named: play it on YouTube
    m = re.fullmatch(r"play (?:the )?(?:song |music |video )?(.+)", t)

    if m and m.group(1).strip() not in ("music", "something", "it", "that"):
        return intent("youtube", _play_youtube(m.group(1).strip()))

    m = re.fullmatch(r"(?:search|google|look up|search for|search google for|google search for) (?:for )?(.+)", t)

    if m:
        query = m.group(1).strip()

        return intent("search", _url("https://www.google.com/search?q=" + quote_plus(query), f"Searching for {query}."))

    m = re.fullmatch(r"(?:open|launch|start|go to|take me to) (?:the )?(?:website |site |app |application )?(.+)", t)

    if m:
        name = m.group(1).strip()

        if name in SITES or re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+(/\S*)?", name) or name in {k for table in APPS.values() for k in table}:
            return intent("open", _open_thing(name, system))

        from riya.wake.apps import find_app, installed_apps

        if len(name.split()) <= 4 and find_app(name, installed_apps(system)) is not None:
            return intent("open", _open_thing(name, system))

    return None

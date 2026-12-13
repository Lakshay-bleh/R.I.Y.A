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


# ----------------------------------------------------------------------------------- the screen, windows, sound, devices


def say_screen(view: dict) -> str:
    """A screen.read result as a few spoken sentences."""

    parts = []

    if view.get("window"):
        parts.append(f"You are in {view['window'][:80]}.")

    text = [line for line in view.get("text", []) if len(line) > 1][:6]
    seen = view.get("ocr_text") or []

    if text:
        parts.append("It shows: " + "; ".join(line[:80] for line in text) + ".")

    elif seen:
        parts.append("I can read: " + " ".join(seen[:25])[:300] + ".")

    buttons = [c["name"] for c in view.get("clickable", []) if c.get("name")][:6]

    if buttons:
        parts.append("Buttons: " + ", ".join(buttons) + ".")

    return " ".join(parts) or "I can't read anything on the screen right now."


def _read_screen(run) -> str:
    return say_screen(run("screen.read", {}))


def _said_change(result: dict, done: str) -> str:
    """'Clicked 7.' plus what the check after the action found."""

    if result.get("verified") or result.get("changed"):
        what = "; ".join(result.get("what", [])[:2])

        return f"{done}" + (f" Now: {what}." if what else "")

    return f"{done} I could not see anything change on the screen."


def _click(name: str):
    def go(run):
        result = run("screen.click", {"name": name})

        return _said_change(result, f"Clicked {result.get('clicked', name)}.")

    return go


def _type(text: str, into: str):
    def go(run):
        args = {"text": text}

        if into:
            args["into"] = into

        result = run("screen.type", args)

        return _said_change(result, f"Typed {text[:40]}" + (f" into {into}." if into else "."))

    return go


def _scroll(direction: str, amount: int = 3):
    def go(run):
        result = run("screen.scroll", {"direction": direction, "amount": amount})

        return _said_change(result, f"Scrolled {direction}.")

    return go


def _window(op: str, title: str = ""):
    def go(run):
        result = run("window." + op, {"title": title} if title else {})
        verb = {"close": "Closed", "minimise": "Minimised", "maximise": "Maximised", "focus": "Switched to", "restore": "Restored"}[op]
        name = result.get("window") or title or "the window"

        if result.get("verified"):
            return f"{verb} {name[:60]}."

        return f"I tried to {op} {name[:60]} but I cannot confirm it worked."

    return go


def _plugged(run) -> str:
    return run("devices.plugged", {})["summary"]


def _sound_list(run) -> str:
    return run("sound.list", {})["summary"]


def _sound_switch(kind: str, name: str):
    def go(run):
        result = run("sound.output" if kind == "output" else "sound.input", {"name": name})

        return f"Now using {result['now']}." if result.get("verified") else f"I tried to switch to {name} but it still says {result.get('now')}."

    return go


def _mic(muted: bool):
    def go(run):
        result = run("sound.mic_mute", {"muted": muted})

        return ("Microphone muted." if muted else "Microphone on.") if result.get("verified") else "I could not change the microphone."

    return go


def _record(seconds: float):
    def go(run):
        result = run("sound.record", {"seconds": seconds})

        return f"Recorded {result['seconds']} seconds to {result['path']}."

    return go



# ----------------------------------------------------------------------------------- connectivity


def _wifi_connect(ssid: str):
    def go(run):
        result = run("wifi.connect", {"ssid": ssid})

        return result["message"]

    return go


def _say(tool: str, args: dict | None = None, key: str = "message"):
    return lambda run: run(tool, args or {}).get(key) or "Done."


def _wifi_status(run) -> str:
    info = run("wifi.status", {})

    if not info.get("connected"):
        return info["summary"]

    extra = f" Link speed {info['rate']}." if info.get("rate") else ""

    return info["summary"] + extra


def _wifi_list(run) -> str:
    nets = run("wifi.scan", {})["networks"][:6]

    return "Nearby Wi-Fi: " + ", ".join(f"{n['ssid']} ({n['signal']}%)" for n in nets) + "." if nets else "I see no Wi-Fi networks."


def _hotspot(on: bool):
    def go(run):
        result = run("wifi.hotspot", {"on": on})

        return result["message"]

    return go


def _bluetooth_do(tool: str, name: str):
    def go(run):
        result = run(tool, {"name": name})

        return result["message"]

    return go


def _bluetooth_battery(run) -> str:
    items = run("bluetooth.battery", {})["batteries"]

    return ", ".join(f"{i['name']} is at {i['battery']} percent" for i in items) + "." if items else "No connected Bluetooth device reports a battery level."


def _local_ip(run) -> str:
    info = run("net.status", {})
    main = next((i for i in info.get("interfaces", []) if i.get("name") == info.get("main")), None)

    if not main:
        return "You are not online."

    return f"This computer's address on your network is {main['ipv4'][0].split('/')[0]}. Ask for your public IP to see what the internet sees; I will ask first."


def _cast(target: str, device: str):
    def go(run):
        url = target

        if not re.match(r"https?://", url):
            if re.fullmatch(r"(?:youtube|you tube|video|a video|something|netflix)", url):
                return "What should I play? Say, for example, cast lofi beats to the TV."

            query = re.sub(r"^(?:youtube|you tube|a video of|some|the video|video)\s+", "", url).strip() or url
            video = first_video(query)

            if video is None:
                return f"I could not find '{query}' on YouTube."

            url = "https://www.youtube.com/watch?v=" + video

        return run("cast.play", {"url": url, "device": device})["message"]

    return go


def _send_phone(what: str):
    return lambda run: run("share.send", {"what": what})["message"]


def _print_clipboard(run) -> str:
    import os

    from riya.connectivity.base import run as plain
    from riya.connectivity.share import clipboard_text

    try:
        text = clipboard_text(sys.platform == "win32" and "windows" or sys.platform == "darwin" and "mac" or "linux", shutil.which, plain).strip().strip("'\"")
    except Exception:
        text = ""

    if text and os.path.isfile(os.path.expanduser(text)):
        return run("print.file", {"path": os.path.expanduser(text)})["message"]

    return "Tell me which file to print, for example: print report dot pdf. Or copy the file's path and say print this."


def _print_file(path: str):
    return lambda run: run("print.file", {"path": path})["message"]


# ----------------------------------------------------------------------------------- files and media

KIND_WORDS = {"picture": "image", "pic": "image", "image": "image", "photo": "image", "screenshot": "image", "video": "video", "clip": "video", "movie": "video",
              "song": "audio", "audio": "audio", "recording": "audio", "track": "audio", "pdf": "pdf", "document": "document", "doc": "document",
              "spreadsheet": "spreadsheet", "sheet": "spreadsheet", "model": "model", "3d model": "model", "3d file": "model", "stl": "model", "file": "", "folder": ""}
THING = r"(this|that|the latest|the last|my latest|my last|the newest|it)(?: (?:one|file))?"
FOLDERS = {"downloads": "~/Downloads", "documents": "~/Documents", "desktop": "~/Desktop", "pictures": "~/Pictures", "videos": "~/Videos", "music": "~/Music", "home": "~"}


def _files_say(tool: str, args: dict, key: str = "message"):
    def go(run):
        result = run(tool, args)

        return result.get(key) or result.get("summary") or result.get("message") or "Done."

    return go


def _find_files(kind: str, words: str):
    def go(run):
        result = run("files.search", {"folder": "~", "name": words, "kind": kind, "limit": 5})

        if result["count"]:
            return result["summary"]

        for folder in ("~/Documents", "~/Downloads", "~/Desktop"):
            result = run("files.search", {"folder": folder, "content": words, "kind": kind, "limit": 5})

            if result["count"]:
                return result["summary"]

        return f"I found no {kind or 'file'} about {words}."

    return go


def _add_subtitles(run) -> str:
    result = run("media.subtitles", {"path": "this"})

    return result["message"] + (f' It says: "{result["text"][:160]}".' if result.get("text") else "")


def _media_match(t: str):
    """Spoken file/picture/video/3D requests -> (name, tool, args, says). `this` is the file just talked about, else the newest download."""

    m = re.fullmatch(rf"how (?:big|large|much space)(?: is| does| are)? (?:my |the )?(downloads|documents|desktop|pictures|videos|music|home)(?: folder| directory)?(?: take| use)?", t)

    if m:
        return "folder size", "files.size", {"path": FOLDERS[m.group(1)]}, "summary"

    m = re.fullmatch(r"(?:what(?:'s| is) in|what do i have in|show me what(?:'s| is) in|list|summari[sz]e) (?:my |the )?(downloads|documents|desktop|pictures|videos|music|home)(?: folder| directory)?", t)

    if m:
        return "folder contents", "files.describe_folder", {"path": FOLDERS[m.group(1)]}, "summary"

    if re.fullmatch(rf"what(?:'s| is) in {THING} folder|what(?:'s| is) in (?:this|that) (?:folder|directory)", t):
        return "folder contents", "files.describe_folder", {"path": "this"}, "summary"

    m = re.fullmatch(rf"how (?:big|large|tall|wide|heavy) is (?:{THING}|(?:this|that|the) (?:3d )?(?:model|stl|print|object|3d file))|(?:measure|inspect|check) (?:this|that|the) (?:3d )?(?:model|stl|object|3d file)|(?:info|details) (?:on|about|for) (?:this|that) (?:3d )?(?:model|stl|3d file)", t)

    if m and re.search(r"model|stl|print|object|3d", t):
        return "3d info", "mesh.info", {"path": "this"}, "summary"

    m = re.fullmatch(r"(?:render|make|show|give me|create) (?:me )?(?:a )?(?:preview|picture|image|photo)(?: of)? (?:this|that|the) (?:3d )?(?:model|stl|object|3d file)", t)

    if m:
        return "3d preview", "mesh.preview", {"path": "this"}, "message"

    m = re.fullmatch(r"convert (?:this|that|the|my)? ?(?:3d )?(?:model|stl|obj|glb|3d file) (?:in)?to (stl|obj|glb|ply|off)", t)

    if m:
        return "3d convert", "mesh.convert", {"path": "this", "format": m.group(1)}, "message"

    m = re.fullmatch(r"(?:what(?:'s| is) (?:in|on)|describe|tell me about|look at) (?:this|that|the|my latest|the latest|the last) (?:picture|image|photo|pic|screenshot)(?: file)?", t)

    if m:
        return "describe image", "image.describe", {"path": "this"}, "description"

    m = re.fullmatch(r"(?:read|ocr|get|extract) (?:the )?text (?:from|in|on|of) (?:this|that|the|my latest) (?:picture|image|photo|pic|screenshot)", t)

    if m:
        return "image text", "image.ocr", {"path": "this"}, "summary"

    if re.fullmatch(r"(?:remove|erase|delete|cut out|take out|get rid of) (?:the )?background(?: (?:of|from|in) (?:this|that|the|my latest|the latest|the last) (?:picture|image|photo|pic|screenshot))?", t):
        return "remove background", "image.remove_background", {"path": "this"}, "message"

    if re.fullmatch(r"(?:add|make|generate|create|write|put) (?:the )?(?:subtitles?|captions?) (?:to|for|on|in) (?:this|that|the|my latest|the latest) (?:video|clip|movie|recording|song|audio)", t):
        return "subtitles", "media.subtitles", {"path": "this"}, "message"

    m = re.fullmatch(r"(?:convert|change|turn|make) (?:this|that|the|my latest|the latest)? ?(video|clip|movie|audio|song|recording|file)(?: file)? (?:in)?to (mp4|mkv|webm|mov|avi|gif|mp3|wav|m4a|ogg|flac)(?: file)?", t)

    if m:
        return "convert media", "media.convert", {"path": "this", "format": m.group(2)}, "message"

    if re.fullmatch(r"(?:make|shrink|compress|reduce) (?:the size of )?(?:this|that|the|my latest|the latest) (?:video|clip|movie|recording)(?: file)?(?: smaller| size)?|compress (?:this|that|the) (?:video|clip|movie)", t):
        return "compress video", "media.compress", {"path": "this"}, "message"

    if re.fullmatch(r"(?:extract|pull out|get|rip|save) (?:the )?(?:audio|sound|music)(?: out)? (?:from|of|in) (?:this|that|the|my latest|the latest) (?:video|clip|movie)", t):
        return "extract audio", "media.extract_audio", {"path": "this"}, "message"

    if re.fullmatch(r"(?:mute|remove the (?:sound|audio) (?:from|of|in)) (?:this|that|the|my latest|the latest) (?:video|clip|movie)", t):
        return "mute video", "media.mute", {"path": "this"}, "message"

    if re.fullmatch(r"how long is (?:this|that|the|my latest|the latest) (?:video|clip|movie|song|audio|recording|track)|(?:info|details) (?:on|about|for) (?:this|that) (?:video|clip|song|audio)", t):
        return "media info", "media.info", {"path": "this"}, "summary"

    m = re.fullmatch(r"(?:make|create|turn (?:this|that|the) (?:video|clip) into) (?:a |an )?gif(?: from| of| out of)?(?: this| that| the)?(?: video| clip)?", t)

    if m:
        return "gif", "media.gif", {"path": "this"}, "message"

    if re.fullmatch(r"(?:unzip|extract|open up) (?:this|that|the|my latest|the latest) (?:zip|archive|zip file)|unzip (?:this|that|it)", t):
        return "unzip", "files.unzip", {"path": "this"}, "message"

    if re.fullmatch(r"(?:zip|compress|archive) (?:up )?(?:this|that) (?:folder|file)", t):
        return "zip", "files.zip", {"paths": ["this"]}, "message"

    if re.fullmatch(r"(?:summari[sz]e|read|what(?:'s| is) in|what does) (?:this|that|the|my latest|the latest) (?:pdf|document|doc|word file|spreadsheet|sheet|powerpoint|presentation|file)(?: say)?", t):
        return "document summary", "doc.summary", {"path": "this"}, "summary"

    m = re.fullmatch(r"find (?:me )?(?:the |a |my )?(pdf|image|picture|photo|video|document|doc|spreadsheet|song|audio|file|3d model|model|presentation)s?(?: file)? (?:about|on|called|named|with|containing|for|regarding) (.+)", t)

    if m and not m.group(2).startswith(("my ", "me ")):
        kind = {"picture": "image", "photo": "image", "doc": "document", "song": "audio", "3d model": "model", "file": "", "presentation": "document"}.get(m.group(1), m.group(1))

        return "find files", "__find__", {"kind": kind, "words": m.group(2).strip()}, ""

    return None


def _image_words(t: str):
    """'make this picture brighter and crop it to a square': several steps in one sentence, so it skips the one-request rule."""

    if not re.search(r"\b(?:this|that|the|my latest|the latest|the last) (?:picture|image|photo|pic|screenshot)\b", t):
        return None

    if re.match(r"(?:what|describe|tell|look|read|how|find|show|send|print|open|play|delete)", t):
        return None

    if not re.match(r"(?:make|crop|rotate|flip|mirror|resize|blur|sharpen|brighten|darken|convert|turn|compress|shrink|scale|save|lighten|add|put|write|stamp|change)", t):
        return None

    return t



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


# ----------------------------------------------------------------------------------- the phone (Android)


def _phone_say(tool: str, args: dict | None = None):
    return lambda run: run(tool, args or {}).get("message") or "Done."


def _phone_open(target: str):
    def go(run):
        if re.search(r"\.[a-z]{2,}(?:/|$)", target) or target.startswith("http"):
            return run("phone.open_url", {"url": target})["message"]

        return run("phone.open_app", {"name": target})["message"]

    return go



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

    # the phone: only when "phone" is said, so "what's my battery" still means this computer
    if re.search(r"\bphone\b|\bmobile\b", t):
        P = r"(?:my |the )?(?:android |mobile )?(?:phone|mobile)"

        if re.fullmatch(rf"(?:ring|find|buzz|locate|call to find) {P}|where(?:'s| is) {P}|i (?:lost|can't find|cannot find) {P}", t):
            return intent("phone ring", _phone_say("phone.ring"), True)

        if re.fullmatch(rf"(?:what(?:'s| is)|how much is|check|show|tell me) (?:the )?{P}(?:'s)? (?:battery|charge)(?: level| left| percentage)?|(?:what(?:'s| is)|how much) (?:battery|charge)(?: is)?(?: left)?(?: does| do)? (?:in |on )?{P}(?: have)?(?: left)?|{P} battery", t):
            return intent("phone battery", _phone_say("phone.battery"))

        if re.fullmatch(rf"(?:what|which|show|read|list|check)(?: are| is)?(?: me)?(?: the| my)? ?(?:notifications|alerts)(?: do i have)?(?: on| from| in)? {P}|{P} notifications|(?:what(?:'s| is)|any) (?:new )?(?:on|in) {P}", t):
            return intent("phone notifications", _phone_say("phone.notifications"))

        m = re.fullmatch(rf"open (.+?) on {P}", t)

        if m:
            return intent("phone open app", _phone_open(m.group(1).strip()), True)

        if re.fullmatch(rf"(?:take |grab |get )?(?:a )?(?:screenshot|screen shot|picture|photo) of {P}(?: screen)?|screenshot {P}|{P} screenshot", t):
            return intent("phone screenshot", _phone_say("phone.screenshot"), True)

        m = re.fullmatch(rf"(play|pause|resume|stop|next|skip|previous|go back)(?: the)?(?: music| song| track| video| playing| audio)?(?: on| in)? {P}", t)

        if m:
            action = {"play": "play", "resume": "play", "pause": "pause", "stop": "stop", "next": "next", "skip": "next", "previous": "previous", "go back": "previous"}[m.group(1)]

            return intent("phone media", _phone_say("phone.media", {"action": action}), True)

        m = re.fullmatch(rf"(?:turn |make )?(?:the )?{P} (?:volume )?(up|down|louder|quieter|mute)|(?:turn |make )?(?:the )?(?:volume|sound) (up|down) on {P}|(mute|unmute) {P}", t)

        if m:
            word = next(g for g in m.groups() if g)

            return intent("phone volume", _phone_say("phone.volume", {"action": {"louder": "up", "quieter": "down"}.get(word, word)}), True)

        if re.fullmatch(rf"(?:connect|reconnect|link)(?: to| with)? {P}(?: again)?", t):
            return intent("phone connect", _phone_say("phone.connect"), True)

        if re.fullmatch(rf"is {P} connected|{P} (?:is )?connected\??", t):
            return intent("phone status", _phone_say("phone.status"))

        if re.fullmatch(rf"(?:is |what(?:'s| is) the status of |status of )?{P}(?: status)?(?: connected| ok| okay)?\??", t):
            return intent("phone status", _phone_say("phone.status"))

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

    if re.fullmatch(r"(?:what(?:'s| is) |how much is )?(?:the )?(?:battery|charge)(?: level| left)? (?:of |in |on )?(?:my )?(?:earbuds|buds|headphones|headset|bluetooth(?: devices?)?)|(?:earbuds|buds|headphones|headset|bluetooth) battery(?: level)?", t):
        return intent("bluetooth battery", _bluetooth_battery)

    # information
    if re.search(r"\bbattery\b", t) and re.match(r"(?:what|how|check|show|tell|battery|is|do)", t) and not re.search(r"earbuds?|buds|headphones?|headset|bluetooth|airpods|phone|watch", t):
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

    # the screen and windows: read it, click, type, scroll, switch
    raw = re.sub(r"^(?:(?:hey|hi|ok|okay|please|could you|can you|would you|will you|riya|ria|rhea)[ ,]+)+", "", text.strip(), flags=re.I).strip(" .")

    if re.fullmatch(r"(?:what(?:'s| is| do you see| can you see)?(?: that is)? (?:on|in) (?:my |the |this )?(?:screen|window|page)(?: right now| now)?"
                    r"|what do you see(?: on (?:my |the )?screen)?|what can you see(?: on (?:my |the )?screen)?|what(?:'s| is) on"
                    r"|read (?:me )?(?:my |the |this )?(?:screen|page|window|text)(?: to me| out| aloud| out loud)?|read out (?:my |the |this )?(?:screen|page|window))", t):
        return intent("read screen", _read_screen)

    m = re.fullmatch(r"(?:type) (?:in )?(?P<text>.+?)(?: (?:into|in to|in|on) (?:the |my |a )?(?P<into>[\w -]+?))?", raw, re.I)

    if m and not re.match(r"(?:a |an |the |me |my )?(?:email|mail|message|note|letter|code|story|poem)\b", m.group("text"), re.I):
        typed = m.group("text").strip().strip("\"'")

        if typed:
            return intent("type", _type(typed, (m.group("into") or "").strip()), True)

    m = re.fullmatch(r"(?:scroll|page) (down|up)(?: (?:a )?(?:bit|little|lot|page|pages))?", t)

    if m:
        return intent("scroll", _scroll(m.group(1), 3), True)

    m = re.fullmatch(r"(?:scroll |go |jump )?(?:to )?(?:the )?(top|bottom)(?: of (?:the |this )?(?:page|window|document))?", t)

    if m and t not in ("top", "bottom"):
        return intent("scroll", _scroll(m.group(1)), True)

    m = re.fullmatch(r"(close|minimi[sz]e|maximi[sz]e|restore) (?:this|the|that|current|my|it)(?: window)?|(close|minimi[sz]e|maximi[sz]e|restore) (?:the |my )?(.+?) window", t)

    if m and (m.group(1) or m.group(2)):
        op = (m.group(1) or m.group(2))
        op = {"minimize": "minimise", "minimise": "minimise", "maximize": "maximise", "maximise": "maximise"}.get(op, op)
        title = (m.group(3) or "").strip()

        if title not in ("this", "that", "current") and (m.group(3) or t.endswith("window") or t in (f"{op} this", f"{op} it", f"{op} that")):
            return intent("window " + op, _window(op, title), True)

    m = re.fullmatch(r"(?:switch|go|jump|change) (?:over )?(?:back )?to (?:the |my )?(.+?)(?: window| app)?|(?:focus|bring up|show me|bring) (?:on |up )?(?:the |my )?(.+?)(?: window| app)?(?: to the front)?", t)

    if m:
        target = (m.group(1) or m.group(2) or "").strip()

        if target and re.fullmatch(r"(?:headphones?|speakers?|buds|earbuds|bluetooth(?: \w+)?|the buds)", target):
            return intent("sound output", _sound_switch("output", target), True)

        if target and len(target.split()) <= 4 and not target.startswith(("this ", "that ")) and target not in ("sleep", "light mode", "dark mode") and not re.search(r"\b(?:youtube|google|gmail|website|site|\.com|\.in)\b", target):
            if not (t.startswith("go ") and target.split()[0] in ("to", "back", "home")):
                return intent("window focus", _window("focus", target), True)

    m = re.fullmatch(r"(?:click|tap|press|click on|tap on|press on)(?: on)? (?:the |on |a )*(.+?)(?: button| link| icon| tab| option| checkbox)?", t)

    if m and m.group(1) not in ("play", "pause", "it", "that", "this", "something", "here"):
        key = {"enter": "enter", "escape": "Escape", "tab": "Tab", "space": "space", "backspace": "BackSpace", "delete": "Delete", "up": "Up", "down": "Down"}.get(m.group(1))

        if key and t.startswith("press"):
            return intent("key", lambda run, k=key: _said_change(run("screen.key", {"combo": k}), f"Pressed {k}."), True)

        return intent("click", _click(m.group(1)), True)


    # connectivity: Wi-Fi, Bluetooth, network, casting, sharing, printing
    m = (re.fullmatch(r"(?:connect|join|switch|log in|get on)(?: me)?(?: to| on| onto)? (?:the )?(?:wifi|wireless|network)(?: network)?(?: called| named)? (.+)", t)
         or re.fullmatch(r"(?:connect|join|switch|get on)(?: me)?(?: to| onto)? (?:the )?(.+?) (?:wifi|network|wireless)", t))

    if m and not re.search(r"bluetooth|earbuds?|buds|headphones?|speaker|headset|phone|printer|tv|vpn", m.group(1)):
        return intent("wifi connect", _wifi_connect(m.group(1).strip()), True)

    if re.fullmatch(r"(?:list|show|scan|find|what)(?: me)?(?: the| for| are the)?(?: nearby| available| all)? wifi(?: networks)?(?: nearby| around me| near me)?|what wifi (?:networks )?(?:is|are) (?:available|nearby|around(?: me)?)|scan (?:for )?wifi", t):
        return intent("wifi list", _wifi_list)

    if re.fullmatch(r"(?:which|what) wifi(?: network)? (?:am i|are we|is this computer)(?: connected to| on| using)?|(?:what(?:'s| is) )?(?:my )?(?:wifi )?(?:signal|signal strength)(?: strength)?(?: of (?:my )?wifi)?|how(?:'s| is) (?:my )?wifi(?: signal)?|(?:am i|are we) (?:online|connected)(?: to (?:the )?(?:internet|wifi))?|(?:what(?:'s| is) )?my (?:network|internet|connection) status|network status", t):
        return intent("wifi status", _wifi_status)

    if re.fullmatch(r"(?:run |do |start )?(?:a |an )?(?:wifi |internet |network |broadband )?speed ?test|how fast is my (?:wifi|internet|network|connection)|(?:check|test|measure) (?:my )?(?:wifi|internet|network)(?: speed)?|what(?:'s| is) my (?:internet|wifi|download) speed", t):
        return intent("speed test", _say("wifi.speed_test"))

    m = re.fullmatch(r"(?:turn|switch|put) (on|off) (?:the |my )?(?:wifi )?hotspot|(enable|disable|start|stop) (?:the |my )?(?:wifi )?hotspot|(?:start|stop) (?:a |the |my )?(?:wifi )?hotspot", t)

    if m:
        on = (m.group(1) == "on") or (m.group(2) in ("enable", "start")) or (not m.group(1) and not m.group(2) and t.startswith("start"))

        return intent("hotspot", _hotspot(on), True)

    m = re.fullmatch(r"(connect|disconnect)(?: to| with)? (?:my |the )?(earbuds|buds|headphones?|headset|airpods|bluetooth (?:speaker|headphones?|earbuds)|bluetooth)", t)

    if m:
        return intent("bluetooth", _bluetooth_do("bluetooth.audio" if m.group(1) == "connect" else "bluetooth.disconnect", m.group(2).replace("bluetooth ", "") if m.group(2) != "bluetooth" else "buds"), True)

    m = re.fullmatch(r"(?:connect|pair)(?: to| with)? (?:my |the )?(.+?)(?: (?:bluetooth|earbuds|buds|speaker|headphones))?", t)

    if m and re.search(r"bluetooth|buds|earbuds|speaker|headphones|airpods|nord|oneplus|boat|kreo|sony", t) and "wifi" not in t:
        return intent("bluetooth", _bluetooth_do("bluetooth.audio" if t.startswith("connect") else "bluetooth.pair", m.group(1)), True)

    if re.fullmatch(r"(?:who(?:'s| is)|what(?:'s| is)|which devices are) (?:else )?(?:on|connected to|using) (?:my |the |our )?(?:wifi|network|lan|internet|router)(?: right now| now)?|(?:who(?:'s| is) )?(?:on|connected to) my (?:wifi|network)|(?:list|show|scan) (?:the )?(?:devices )?(?:on )?(?:my )?(?:wifi|network|lan)(?: devices)?|who is here", t):
        return intent("network devices", _say("net.who", key="summary"))

    if re.fullmatch(r"open ports|(?:what|which)(?: ports)?(?: are| is)? open(?: ports)?(?: on (?:this|my) (?:computer|laptop|machine|pc))?|(?:list|show|check) (?:my |the )?open ports|(?:what(?:'s| is) )?listening on (?:this|my) (?:computer|laptop|machine|pc)", t):
        return intent("open ports", _say("net.ports", key="summary"))

    if re.fullmatch(r"(?:what(?:'s| is)|show|tell me) my (?:ip|ip address|local ip|address)(?: address)?|what(?:'s| is) (?:the |this computer's |this laptop's )?ip(?: address)?", t):
        return intent("local ip", _local_ip)

    if re.fullmatch(r"(?:list|show|which|what) (?:my |the )?(?:screens|displays|monitors)(?: do i have| are connected| are there)?|how many (?:screens|displays|monitors)(?: do i have| are connected)?", t):
        return intent("displays", _say("display.list", key="summary"))

    if re.fullmatch(r"(?:list|show|which|what) (?:my |the )?printers(?: do i have| are there)?", t):
        return intent("printers", _say("print.list", key="summary"))

    m = re.fullmatch(r"(?:cast|play|stream|put|show) (.+?) (?:to|on) (?:the |my )?(tv|television|chromecast|living room tv|[\w ]*tv|[\w ]+ speaker)", t)

    if m and not re.fullmatch(r"(?:it|this|that)", m.group(1)):
        return intent("cast", _cast(m.group(1).strip(), m.group(2).strip()), True)

    m = re.fullmatch(r"cast (.+)", t)

    if m and not m.group(1).startswith(("a ", "the spell")) and re.match(r"https?://|youtube|video", m.group(1)):
        return intent("cast", _cast(m.group(1).strip(), ""), True)

    m = re.fullmatch(r"(?:send|share|push|beam|text) (?:this|it|that|the clipboard|my clipboard|what(?:'s| is) on my clipboard|the link|this link|this text)(?: over)? to my phone|(?:send|share) (?:my )?clipboard to (?:my )?phone", t)

    if m:
        return intent("send to phone", _send_phone("clipboard"), True)

    m = re.fullmatch(r"print (?:this|it|that|the clipboard|this file|the file)", t)

    if m:
        return intent("print", _print_clipboard, True)

    m = re.fullmatch(r"print (?:the )?(?:file )?(\S+\.(?:pdf|txt|docx?|png|jpe?g|odt|xlsx?|pptx?|md))", t)

    if m:
        return intent("print", _print_file(m.group(1)), True)

    # sound and what is plugged in
    if re.fullmatch(r"(?:what(?:'s| is| are) )?(?:currently )?(?:plugged in|connected(?: to (?:my |the )?(?:computer|laptop|pc))?)(?: right now| now)?"
                    r"|what (?:devices|things|usb devices) are (?:plugged in|connected)(?: to (?:my |the )?(?:computer|laptop|pc))?(?: right now| now)?"
                    r"|(?:list|show|check) (?:my |the |all )?(?:usb |connected |plugged in )?devices|any usb devices|what usb devices do i have", t):
        return intent("plugged in", _plugged)

    if re.fullmatch(r"(?:list|show|what are|which are) (?:my |the |all )?(?:audio |sound )?(?:outputs?|speakers|output devices|audio devices|sound devices|microphones|mics)"
                    r"|what (?:speakers|audio outputs?|audio devices|microphones|mics|sound devices) do i have|where is (?:the )?sound (?:going|playing|coming out)"
                    r"|which (?:speaker|speakers|output|microphone|mic) (?:is|am i) (?:in use|using|selected)", t):
        return intent("sound devices", _sound_list)

    m = (re.fullmatch(r"(?:switch|change|set|move|send|route) (?:the )?(?:sound|audio|output|speakers?)(?: output)? (?:to|over to|through) (?:the |my )?(.+)", t)
         or re.fullmatch(r"(?:use|play (?:sound |audio )?(?:on|through)|output (?:to|on)) (?:the |my )?(headphones?|speakers?|buds|earbuds|bluetooth.*|headset|laptop speakers?)", t))

    if m:
        return intent("sound output", _sound_switch("output", m.group(1).strip()), True)

    m = re.fullmatch(r"(?:switch|change|set|use) (?:the )?(?:mic|microphone|input)(?: input)? (?:to|over to) (?:the |my )?(.+)|use (?:the |my )?(.+?) (?:mic|microphone) (?:instead|now)", t)

    if m:
        return intent("sound input", _sound_switch("input", (m.group(1) or m.group(2)).strip()), True)

    if re.fullmatch(r"(?:mute|turn off|silence|disable) (?:the |my )?(?:mic|microphone)", t):
        return intent("mic off", _mic(True), True)

    if re.fullmatch(r"unmute (?:the |my )?(?:mic|microphone)|(?:turn on|enable|unsilence) (?:the |my )?(?:mic|microphone)", t):
        return intent("mic on", _mic(False), True)

    m = re.fullmatch(r"record (?:for )?([\w-]+) seconds?(?: of (?:audio|sound))?(?: (?:from|on|with) (?:the |my )?(?:mic|microphone))?", t)

    if m and (n := to_number(m.group(1))) is not None and 0 < n <= 120:
        return intent("record", _record(float(n)), True)

    # files and media: "this" is the file just talked about, else the newest download
    words = _image_words(t)

    if words:
        return Intent("edit picture", _files_say("image.edit_words", {"path": "this", "instruction": words}), True, heard)

    found = _media_match(t)

    if found:
        name, tool, args, key = found
        changes = tool in {"image.remove_background", "media.convert", "media.compress", "media.extract_audio", "media.mute", "media.gif", "media.subtitles", "mesh.convert", "files.unzip", "files.zip"}

        if tool == "__find__":
            return intent(name, _find_files(args["kind"], args["words"]))

        return intent(name, _files_say(tool, args, key), changes)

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

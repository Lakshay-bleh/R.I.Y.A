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


def _sys_say(tool: str, args: dict | None = None):
    return lambda run: run(tool, args or {}).get("summary") or "Done."


def _top(kind: str):
    return lambda run: run("system.processes", {"sort": kind, "limit": 5})["summary"]


def _update_laptop(run) -> str:
    return run("system.pkg_upgrade_all", {"manager": "all"})["message"]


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


def _watch_screen(seconds: int):
    def go(run) -> str:
        return run("screen.watch", {"seconds": seconds}).get("summary") or "I could not watch the screen."

    return go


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

    if opener is None and sys.platform.startswith("linux"):
        command = _chromium_for(url)

        if command:
            from riya.wake.apps import spawn_detached

            spawn_detached(command)

            return True

    return bool((opener or webbrowser.open)(url))


def _chromium_for(url: str):
    """The default browser's command when it is Chromium-family: it is started with page accessibility on, so the pages
    RIYA opens can be read from the accessibility tree (exact positions) without a picture."""

    try:
        from riya.wake.apps import chromium_command

        done = subprocess.run(["xdg-settings", "get", "default-web-browser"], capture_output=True, text=True, timeout=3)

        return chromium_command(done.stdout.strip(), [url]) if done.returncode == 0 else None

    except Exception:
        return None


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
WEB_ONLY = {"google", "maps", "gmail", "youtube", "browser", "the browser"}  # web destinations, not an app, even if one fuzzy-matches
SITES = {"youtube": "https://www.youtube.com", "youtube music": "https://music.youtube.com", "yt music": "https://music.youtube.com", "gmail": "https://mail.google.com", "google": "https://www.google.com",
         "github": "https://github.com", "maps": "https://maps.google.com", "wikipedia": "https://www.wikipedia.org",
         "browser": "https://www.google.com", "the browser": "https://www.google.com", "netflix": "https://www.netflix.com",
         "spotify": "https://open.spotify.com", "whatsapp": "https://web.whatsapp.com", "chatgpt": "https://chatgpt.com"}


def _open_thing(name: str, system: str | None = None, popen=subprocess.Popen, which=shutil.which, opener=None):
    name = name.strip().strip(".")
    system = system or sys.platform
    table = APPS["linux" if system.startswith("linux") else system] if (system.startswith("linux") or system in APPS) else {}

    def go(run):
        from riya.wake.apps import find_app, installed_apps, launch

        # An installed app wins over its website ("open WhatsApp" -> the WhatsApp app, not web.whatsapp.com in the browser),
        # except for pure-web names (google/youtube/gmail/maps) and the browser itself.
        app = find_app(name, installed_apps(system)) if name not in WEB_ONLY else None

        if app is not None:
            launch(app, system)

            return f"Opening {app.name}."

        if name in SITES:
            open_url(SITES[name], opener)

            return f"Opening {name}."

        if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+(/\S*)?", name):
            open_url("https://" + name, opener)

            return f"Opening {name}."

        command = table.get(name)

        if command is not None and which(command[0]):
            from riya.wake.apps import spawn_detached

            spawn_detached(command, system, popen, which)

            return f"Opening {name}."

        raise LookupError(f"I could not find an app called {name} on this computer")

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


def _reach(tool: str, args: dict | None = None, key: str = "message"):
    """Mail, calendar, home and boards: a refusal (no account yet, no board) is spoken as the plain sentence it is."""

    def go(run):
        try:
            return run(tool, args or {}).get(key) or "Done."

        except Exception as error:
            return plain_error(error)

    return go


def _site(n: int) -> str:
    return rf"(?P<site{n}>[a-z0-9][a-z0-9.\- ]{{0,40}}?)"


def _first_site(m) -> str:
    site = next((v for k, v in m.groupdict().items() if k.startswith("site") and v), "").strip()
    return re.sub(r"\s+(?:for me|for us|please|now|thanks|thank you|right now)$", "", site).strip()

LOGIN_WORD = r"(?:log ?in|logins?|password|credentials|account)"


def _login_fill(site: str):
    def go(run):
        try:
            return run("logins.fill", {"site": site}).get("message") or "Done."

        except Exception as error:
            text = str(error)

            if "don't have a login" in text:
                return plain_error(text)

            # no form has the keyboard: hand the password over on the clipboard instead
            try:
                return run("logins.get", {"site": site}).get("message") or "Done."

            except Exception as again:
                return plain_error(again)

    return go


def _login_intent(t: str, intent):
    """Voice requests about saved logins. Passwords are typed or copied, never said."""

    if re.fullmatch(r"(?:import|load|bring in|move|transfer) (?:all )?(?:of )?my (?:chrome |browser |saved |google )?passwords?(?: into (?:riya|the vault))?(?: to (?:riya|the vault))?", t):
        return intent("logins import", lambda run: "One step: in Chrome open Settings, Passwords, Export passwords, save the file, then run in a terminal: riya vault import-passwords followed by that file. I load them and delete the file.")

    m = re.fullmatch(rf"(?:log|sign) me (?:in|into|in to|on to|onto|on) (?:to )?(?:my |the )?{_site(1)}(?: account)?|(?:log ?in|sign in|log|sign) (?:to|into|on) (?:my |the )?{_site(2)}(?: account)?"
                     rf"|(?:fill|type|enter)(?: in)? (?:my |the )?{_site(3)} {LOGIN_WORD}(?: in)?(?: for me)?", t)

    if m:
        site = _first_site(m)

        if site and site not in ("it", "this", "that", "here", "there", "now") and len(site.split()) <= 3:
            return intent("logins fill", _login_fill(site), True)

    if re.fullmatch(r"(?:what|which) (?:logins|passwords|accounts|sites) (?:do you|have you got|do i have|are saved|have i got)(?: have| saved| for me| saved for me)?(?: for me)?|(?:list|show|tell me) (?:me )?(?:all )?my (?:saved )?(?:logins|passwords|accounts)"
                    r"|how many (?:logins|passwords) (?:do you have|are saved|do i have)(?: saved)?|what(?:'s| is) saved in (?:the |my )?(?:password )?vault", t):
        return intent("logins list", _reach("logins.list"))

    m = re.fullmatch(rf"(?:do you|have you|did you) (?:have|got|save|saved|store|stored)(?: a| an| the)?(?: saved)? (?:my )?{_site(4)} {LOGIN_WORD}(?: saved)?"
                     rf"|do i have (?:a |an |the )?(?:saved )?{_site(5)} {LOGIN_WORD}(?: saved)?"
                     rf"|do you (?:have|know) my {_site(6)} {LOGIN_WORD}"
                     rf"|do you have (?:a )?{LOGIN_WORD} for (?:my )?{_site(7)}"
                     rf"|what(?:'s| is) my {_site(8)} (?:username|user name|login name|email)", t)

    if m:
        return intent("logins find", _reach("logins.find", {"query": _first_site(m)}))

    return None


def plain_error(error) -> str:
    """A raw exception turned into one plain spoken sentence: no class name, no module path, no "failed (1)" noise.
    "OSControlError: playerctl failed (1): No players found" -> "No players found." """

    text = str(error).strip()

    for _ in range(4):  # peel one prefix at a time: "Failed:", "xxx failed (1):", "SomethingError:"
        stripped = re.sub(r"^(?:Failed|Error)\s*:\s*", "", text)
        stripped = re.sub(r"^[\w.]+\s+(?:failed|error)(?:\s*\(\d+\))?\s*:\s*", "", stripped)
        stripped = re.sub(r"^[\w.]*Error\s*:\s*", "", stripped).strip()

        if stripped == text:
            break

        text = stripped

    text = re.sub(r"\s*\(exit code \d+\)\s*$", "", text).strip()

    if not text:
        return "I could not do that."

    return text[0].upper() + text[1:] + ("" if text.endswith((".", "!", "?")) else ".")


def _lan_devices(run) -> str:
    try:
        return run("lan.discover", {})["message"]

    except Exception:
        return run("net.who", {})["summary"]


HOME_THINGS = r"(?:lights?|lamps?|bulbs?|fans?|plugs?|switch(?:es)?|ac|air conditioner|heater|geyser|strip|lamp light|night lamp|tube ?light)"


def _phone_open(target: str):
    def go(run):
        if re.search(r"\.[a-z]{2,}(?:/|$)", target) or target.startswith("http"):
            return run("phone.open_url", {"url": target})["message"]

        return run("phone.open_app", {"name": target})["message"]

    return go



# ------------------------------------------------------------------------------------------ matching



# ----------------------------------------------------------------------------------- fixed shortcuts
# Everyday browser and settings actions are the same keys and commands every time: they never need the model.

BROWSERS = r"(?:google )?chrome|chromium|firefox|brave|edge|microsoft edge|opera|vivaldi|the browser|browser"
BROWSER_KEYS = [  # (what is said, keys, what is answered)
    (r"(?:open|new|add|create) (?:a |another )?(?:new )?tab|new tab", "ctrl+t", "Opened a new tab."),
    (r"(?:close|shut|remove) (?:this |the |that |current |the current )?tab", "ctrl+w", "Closed the tab."),
    (r"(?:reopen|restore|bring back|undo close|open again) (?:the |my )?(?:last |closed |last closed )?tab|open (?:the |my )?(?:last )?closed tab", "ctrl+shift+t", "Reopened the last closed tab."),
    (r"(?:go to |switch to |open )?(?:the )?next tab", "ctrl+Tab", "Next tab."),
    (r"(?:go to |switch to |open )?(?:the )?(?:previous|last|prior) tab", "ctrl+shift+Tab", "Previous tab."),
    (r"(?:open |new )(?:a )?(?:new )?(?:incognito|private)(?: window| tab)?", "ctrl+shift+n", "Opened a private window."),
    (r"(?:open |new )(?:a )?new (?:browser )?window", "ctrl+n", "Opened a new window."),
    (r"(?:refresh|reload)(?: the| this)?(?: page| tab)?", "F5", "Reloaded the page."),
    (r"go back(?: a page)?|back(?: a)? page|previous page", "alt+Left", "Went back."),
    (r"go forward(?: a page)?|next page|forward a page", "alt+Right", "Went forward."),
    (r"zoom in", "ctrl+plus", "Zoomed in."),
    (r"zoom out", "ctrl+minus", "Zoomed out."),
    (r"(?:reset|normal) zoom|zoom (?:to )?(?:normal|100|reset)", "ctrl+0", "Zoom is back to normal."),
    (r"bookmark (?:this|the)(?: page| tab)?", "ctrl+d", "Bookmarking this page."),
    (r"(?:open |show )(?:my |the )?(?:browser )?history", "ctrl+h", "Opened your history."),
    (r"(?:open |show )(?:my |the )?(?:browser )?downloads(?: page)?", "ctrl+j", "Opened your downloads."),
    (r"(?:go |make it |make this )?full ?screen|(?:exit|leave) full ?screen", "F11", "Toggled full screen."),
    (r"(?:find|search) (?:on|in) (?:this|the) page", "ctrl+f", "Find is open: say what to type."),
    (r"(?:print) (?:this|the) page", "ctrl+p", "Opened print."),
]

SETTINGS_PAGES = {  # what is said -> (GNOME panel, Windows ms-settings page, macOS pane)
    "wifi": ("wifi", "network-wifi", "com.apple.wifi-settings-extension"),
    "network": ("network", "network", "com.apple.Network-Settings.extension"),
    "bluetooth": ("bluetooth", "bluetooth", "com.apple.BluetoothSettings"),
    "sound": ("sound", "sound", "com.apple.Sound-Settings.extension"),
    "audio": ("sound", "sound", "com.apple.Sound-Settings.extension"),
    "display": ("display", "display", "com.apple.Displays-Settings.extension"),
    "screen": ("display", "display", "com.apple.Displays-Settings.extension"),
    "power": ("power", "powersleep", "com.apple.Battery-Settings.extension"),
    "battery": ("power", "batterysaver", "com.apple.Battery-Settings.extension"),
    "background": ("background", "personalization-background", "com.apple.Wallpaper-Settings.extension"),
    "wallpaper": ("background", "personalization-background", "com.apple.Wallpaper-Settings.extension"),
    "appearance": ("ubuntu", "colors", "com.apple.Appearance-Settings.extension"),
    "notifications": ("notifications", "notifications", "com.apple.Notifications-Settings.extension"),
    "privacy": ("privacy", "privacy", "com.apple.settings.PrivacySecurity.extension"),
    "keyboard": ("keyboard", "typing", "com.apple.Keyboard-Settings.extension"),
    "mouse": ("mouse", "mousetouchpad", "com.apple.Mouse-Settings.extension"),
    "touchpad": ("mouse", "devices-touchpad", "com.apple.Trackpad-Settings.extension"),
    "printer": ("printers", "printers", "com.apple.Print-Scan-Settings.extension"),
    "printers": ("printers", "printers", "com.apple.Print-Scan-Settings.extension"),
    "date and time": ("datetime", "dateandtime", "com.apple.Date-Time-Settings.extension"),
    "time": ("datetime", "dateandtime", "com.apple.Date-Time-Settings.extension"),
    "users": ("users", "otherusers", "com.apple.Users-Groups-Settings.extension"),
    "accounts": ("online-accounts", "emailandaccounts", "com.apple.Internet-Accounts-Settings.extension"),
    "about": ("info-overview", "about", "com.apple.SystemProfiler.AboutExtension"),
    "system": ("info-overview", "about", "com.apple.SystemProfiler.AboutExtension"),
    "apps": ("applications", "appsfeatures", "com.apple.LoginItems-Settings.extension"),
    "default apps": ("default-apps", "defaultapps", "com.apple.Desktop-Settings.extension"),
    "accessibility": ("universal-access", "easeofaccess", "com.apple.Accessibility-Settings.extension"),
    "language": ("region", "regionlanguage", "com.apple.Localization-Settings.extension"),
    "region": ("region", "regionlanguage", "com.apple.Localization-Settings.extension"),
    "sharing": ("sharing", "nearbysharing", "com.apple.Sharing-Settings.extension"),
    "vpn": ("network", "network-vpn", "com.apple.NetworkExtensionSettingsUI.NESettingsUIExtension"),
    "storage": ("info-overview", "storagesense", "com.apple.settings.Storage"),
    "updates": ("info-overview", "windowsupdate", "com.apple.Software-Update-Settings.extension"),
    "multitasking": ("multitasking", "multitasking", "com.apple.Desktop-Settings.extension"),
    "camera": ("privacy", "privacy-webcam", "com.apple.settings.PrivacySecurity.extension"),
    "microphone": ("privacy", "privacy-microphone", "com.apple.settings.PrivacySecurity.extension"),
}


def settings_command(page: str, system: str | None = None) -> list[str]:
    system = system or sys.platform
    gnome, windows, mac = SETTINGS_PAGES[page]

    if system == "win32":
        return ["cmd", "/c", "start", f"ms-settings:{windows}"]

    if system == "darwin":
        return ["open", f"x-apple.systempreferences:{mac}"]

    return ["gnome-control-center", gnome]


def _settings(page: str, system: str | None = None, popen=subprocess.Popen):
    def go(run):
        from riya.wake.apps import spawn_detached

        spawn_detached(settings_command(page, system), system, popen)

        return f"Opening {page} settings."

    return go


def theme_command(dark: bool, system: str | None = None) -> list[str]:
    system = system or sys.platform

    if system == "win32":
        value = "0" if dark else "1"
        return ["reg", "add", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "/v", "AppsUseLightTheme", "/t", "REG_DWORD", "/d", value, "/f"]

    if system == "darwin":
        return ["osascript", "-e", f'tell application "System Events" to tell appearance preferences to set dark mode to {"true" if dark else "false"}']

    return ["gsettings", "set", "org.gnome.desktop.interface", "color-scheme", "prefer-dark" if dark else "default"]


def _theme(dark: bool, system: str | None = None, call=subprocess.run):
    def go(run):
        call(theme_command(dark, system), capture_output=True, timeout=10)

        return "Dark mode is on." if dark else "Light mode is on."

    return go


def _browser_window(run, named: str = "") -> str:
    """The title of the browser window to send keys to: the one named, else the browser in front, else any browser."""

    want = re.compile(named.replace("google ", "") if named and "browser" not in named else r"chrome|chromium|firefox|brave|edge|opera|vivaldi", re.I)
    windows = [w for w in (run("window.list", {}).get("windows") or []) if want.search(f"{w.get('app', '')} {w.get('title', '')}")]

    if not windows:
        raise RuntimeError(f"I don't see {named or 'a browser'} open.")

    return sorted(windows, key=lambda w: not w.get("active"))[0]["title"]


def _browser_key(combo: str, said: str, named: str = ""):
    def go(run):
        title = _browser_window(run, named)

        return _said_change(run("screen.key", {"combo": combo, "window": title}), said)

    return go


def _close_app(name: str):
    """'close chrome', 'quit spotify': every window of that app, each by its exact title."""

    def go(run):
        want = re.compile(re.escape(re.sub(r"^(?:google|the|my) ", "", name)), re.I)
        windows = [w for w in (run("window.list", {}).get("windows") or []) if want.search(f"{w.get('app', '')} {w.get('title', '')}")]

        if not windows:
            return f"I don't see {name} open."

        closed = 0

        for window in windows[:10]:
            try:
                run("window.close", {"title": window["title"]})
                closed += 1
            except Exception:
                pass

        return f"Closed {name}." if closed == len(windows) else f"Closed {closed} of {len(windows)} {name} windows."

    return go


def fixed_shortcut(t: str, system: str | None = None):
    """(name, run, changes) for a browser key, a settings page or closing an app, else None."""

    m = re.fullmatch(rf"(.+?)(?: (?:in|on) (?:the |my )?({BROWSERS}))?", t)
    words, named = (m.group(1), m.group(2) or "") if m else (t, "")

    for pattern, combo, said in BROWSER_KEYS:
        if re.fullmatch(pattern, words):
            return "browser key", _browser_key(combo, said, named), True

    m = re.fullmatch(r"(?:open|show|go to|take me to|launch)(?: me)?(?: the| my)? (.+?) (?:settings|setting|preferences|options)(?: page| panel)?|(?:open |show )?(?:the )?settings (?:for|of) (.+)", t)

    if m:
        page = (m.group(1) or m.group(2) or "").replace("wi-fi", "wifi").strip()
        page = {"sound and volume": "sound", "volume": "sound", "displays": "display", "wireless": "wifi", "date": "date and time",
                "dark mode": "appearance", "theme": "appearance", "printing": "printer", "user": "users", "update": "updates"}.get(page, page)

        if page in SETTINGS_PAGES:
            return "settings page", _settings(page, system), False

    m = re.fullmatch(r"(?:turn on|switch on|enable|switch to|use|go|make it|set) (?:the )?(dark|light)(?: mode| theme)?(?: on)?|(?:turn|switch) (?:off|on) (?:the )?(dark) (?:mode|theme)", t)

    if m:
        dark = (m.group(1) or m.group(2)) == "dark" and not re.search(r"\b(?:off|disable)\b", t)

        return "theme", _theme(dark, system), True

    if re.fullmatch(r"(?:turn|switch) off (?:the )?dark (?:mode|theme)|disable dark (?:mode|theme)", t):
        return "theme", _theme(False, system), True

    m = re.fullmatch(r"(?:close|quit|exit|kill|shut down|shut) (?:all (?:of )?)?(?:the |my )?(?:open )?(.+?)(?: app| application| windows?| completely)?", t)

    if m:
        name = m.group(1).strip()

        if re.fullmatch(r"(?:all )?(?:the )?(?:open )?tabs", name):
            name = "browser"

        if re.fullmatch(BROWSERS, name):
            return "close app", _close_app("chrome" if name in ("browser", "the browser") else name), True

        if name not in ("it", "this", "that", "riya", "popup", "the popup", "tab", "window", "everything", "all", "the window") and len(name.split()) <= 3 \
                and not re.search(r"\b(?:tab|wifi|bluetooth|door|eyes|file|folder|page|this|that|computer|laptop|pc|system|mic|microphone|camera)\b", name):
            return "close app", _close_app(name), True

    return None


def split_steps(text: str) -> list[str]:
    """'close chrome and open youtube, then turn the volume to 30' -> the three requests, in order."""

    parts = []

    for piece in re.split(r"[,;]|(?<=[a-z])\.\s", text):  # commas go when the words are tidied, so split on them first
        t = normalise(piece)
        parts += re.split(r"\s+(?:and then|and also|and after that|after that|then|and|also|plus)\s+|^(?:and then|and|then|also) ", t)

    return [p.strip(" .") for p in parts if p and p.strip(" .")]


def match_steps(text: str, system: str | None = None, single=None) -> Intent | None:
    """Several requests in one sentence, each a known one: done in order, every answer said.
    None when it is one request, or when any part is not a known request (the agent plans those)."""

    single = single or (lambda part: match(part, system=system))
    parts = split_steps(text)

    if len(parts) < 2 or len(parts) > 8:
        return None

    found = []

    for part in parts:
        intent = single(part)

        if intent is None:
            return None

        found.append(intent)

    def go(run):
        said = []

        for index, intent in enumerate(found):
            try:
                said.append(str(intent.run(run)))
            except Exception as error:
                said.append(f"Step {index + 1} ({intent.heard or intent.name}) did not work: {error}")

                break

            if index < len(found) - 1 and intent.changes:
                import time

                time.sleep(0.6)  # let the window or page settle before the next step

        return " ".join(said)

    return Intent("steps", go, any(i.changes for i in found), " then ".join(i.heard or i.name for i in found))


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

    # fixed shortcuts (browser keys, settings pages, closing an app): the same every time, no model
    shortcut = fixed_shortcut(t, system) if not re.search(r"\b(?:phone|mobile)\b", t) and (not re.search(r"\bwindow\b", t) or re.search(r"new (?:browser )?window|private|incognito", t)) else None

    if shortcut:
        return intent(*shortcut)

    # the owner's own logins (vault): said by name, answered with the username, never the password
    found = _login_intent(t, intent)

    if found is not None:
        return found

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

    if re.fullmatch(r"mute(?: (?:the )?(?:volume|sound|audio|speakers?|computer|laptop))?|silence(?: (?:the )?(?:volume|sound|audio|speakers?))?", t):
        return intent("mute", _mute(True), True)

    if re.fullmatch(r"unmute(?: (?:the )?(?:volume|sound|audio|speakers?|computer|laptop))?|turn (?:the )?(?:sound|volume|audio) back on|(?:turn|switch) (?:the )?(?:sound|audio|volume) on", t):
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

    # system health: temperatures, what is busy, failures, disk space, updates
    if re.fullmatch(r"how (?:hot|warm) is (?:my |the )?(?:laptop|computer|pc|cpu|gpu|machine)(?: right now| now)?|(?:what(?:'s| is) )?(?:my |the )?(?:laptop |computer |cpu |gpu )?temperatures?(?: now| right now)?|is (?:my |the )?(?:laptop|computer|pc) (?:hot|overheating)", t):
        return intent("temperature", _sys_say("system.temperatures"))

    m = re.fullmatch(r"what(?:'s| is) (?:using|eating|hogging|taking) (?:up )?(?:all )?(?:my |the )?(cpu|processor|ram|memory|gpu)(?: right now)?|(?:show |list )?(?:the )?top processes", t)

    if m:
        what = (m.group(1) or "cpu")
        return intent("top processes", _top({"ram": "ram", "memory": "ram", "gpu": "gpu"}.get(what, "cpu")))

    if re.fullmatch(r"is (?:anything|something) (?:failing|failed|broken|wrong)(?: on (?:my |the )?(?:laptop|computer|pc))?|(?:what(?:'s| is) failing|any (?:failed|failing) (?:services|units))", t):
        return intent("failed services", _sys_say("system.failed_units"))

    if re.fullmatch(r"(?:any|are there any|show (?:me )?(?:the )?) ?kernel (?:errors|problems|warnings)(?: today)?|(?:check |show )(?:the )?kernel (?:log|errors)", t):
        return intent("kernel errors", lambda run: run("system.dmesg", {"level": "err,crit,alert,emerg", "lines": 10})["summary"])

    if re.fullmatch(r"how much (?:disk|storage|space|disk space|drive space) (?:is |do i have )?(?:left|free|remaining|available)(?: on (?:my )?(?:laptop|computer|disk|drive|pc))?|(?:disk|storage) (?:space|left|usage)", t):
        return intent("disk space", _sys_say("system.disk_usage"))

    if re.fullmatch(r"(?:update|upgrade) (?:my |the )?(?:laptop|computer|pc|system|machine|software|packages)(?: please)?", t):
        return intent("update laptop", _update_laptop, True)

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

    m = re.fullmatch(r"(pause|stop|resume|play|skip|next|previous)(?: the| this)? (?:music|song|track|video|audio|playback)", t)
    key = media.get(t) or (m and {"stop": "pause", "resume": "play", "skip": "next"}.get(m.group(1), m.group(1)))

    if key:
        return intent("media " + key, _media(key))

    # the screen and windows: read it, click, type, scroll, switch
    raw = re.sub(r"^(?:(?:hey|hi|ok|okay|please|could you|can you|would you|will you|riya|ria|rhea)[ ,]+)+", "", text.strip(), flags=re.I).strip(" .")

    if re.fullmatch(r"(?:what(?:'s| is| do you see| can you see)?(?: that is)? (?:on|in) (?:my |the |this )?(?:screen|window|page)(?: right now| now)?"
                    r"|what do you see(?: on (?:my |the )?screen)?|what can you see(?: on (?:my |the )?screen)?|what(?:'s| is) on"
                    r"|read (?:me )?(?:my |the |this )?(?:screen|page|window|text)(?: to me| out| aloud| out loud)?|read out (?:my |the |this )?(?:screen|page|window))", t):
        return intent("read screen", _read_screen)

    m = re.fullmatch(r"(?:watch|follow|keep an eye on|keep watching|monitor) (?:my |the |this )?(?:screen|page|window)(?: for (\d{1,2}) seconds?)?", t)

    if m:
        return intent("watch screen", _watch_screen(int(m.group(1) or 10)))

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

    if re.fullmatch(r"(?:who(?:'s| is)|what(?:'s| is)|which devices are) (?:else )?(?:on|connected to|using) (?:my |the |our )?(?:wifi|network|lan|internet|router)(?: right now| now)?|(?:who(?:'s| is) )?(?:on|connected to) my (?:wifi|network)|(?:list|show|scan) (?:the )?(?:devices )?(?:on )?(?:my )?(?:wifi|network|lan)(?: devices)?|who is here|what(?:'s| is| are) (?:the )?devices (?:on|connected to) (?:my |the )?(?:wifi|network|lan|router)|what devices (?:are|do i have) (?:on|connected to|using) (?:my |the |our )?(?:wifi|network|lan|home network)|what(?:'s| is) on my (?:network|lan)|discover (?:the )?(?:devices|things)(?: on (?:my |the )?(?:network|lan|wifi))?", t):
        return intent("network devices", _lan_devices)

    # email (reading only: sending and deleting always go through the agent, which asks first)
    if re.fullmatch(r"(?:do i have |have i got |are there |is there |did i get |did i receive )?(?:any |some )?(?:new |unread )(?:e-?mails?|mail|messages? in my inbox)(?: today| now| right now)?(?: do i have)?"
                    r"|(?:do i have |have i got |did i get )(?:any )?(?:e-?mails?|mail)(?: today| now)?|(?:check|open|show|look at) (?:my )?(?:e-?mails?|inbox|mail)|how many (?:unread |new )?(?:e-?mails?|mails?) do i have"
                    r"|how many unread (?:e-?mails?|mails?)|what(?:'s| is) in my inbox|any (?:e-?mails?|mail)(?: for me)?", t):
        return intent("mail unread", _reach("mail.list_unread"))

    if re.fullmatch(r"(?:read|open|show|tell me)(?: me)?(?: my| the)? (?:latest|last|newest|most recent|new) (?:e-?mail|mail)(?: message)?(?: out loud| aloud)?", t):
        return intent("mail latest", _reach("mail.latest"))

    if re.fullmatch(r"(?:summari[sz]e|sum up|give me a summary of)(?: me)?(?: my| the)? (?:unread |new )?(?:e-?mails?|inbox|mail)|(?:what(?:'s| is) |give me )?(?:a )?(?:summary of )?my inbox(?: summary)?", t):
        return intent("mail summary", _reach("mail.summarise_inbox"))

    # calendar (reading only: adding, moving and deleting go through the agent, which asks first)
    m = re.fullmatch(r"(?:what(?:'s| is| do i have| have i got)|what do i have|tell me|show me|check|read)(?: me)? (?:what(?:'s| is) )?(?:on |in )?(?:my |the )?(?:calendar|agenda|schedule)(?: for)?(?: (today|tomorrow|tonight|monday|tuesday|wednesday|thursday|friday|saturday|sunday|this week|next week))?(?: today)?"
                     r"|(?:what(?:'s| is)|what do i have|do i have anything|am i free|what meetings do i have)(?: on)?(?: (today|tomorrow|tonight|monday|tuesday|wednesday|thursday|friday|saturday|sunday|this week))?(?: on my calendar| in my calendar)?"
                     r"|(?:what(?:'s| is)|show me|tell me) (?:on )?(?:my )?(?:calendar|schedule|agenda) (today|tomorrow|tonight|monday|tuesday|wednesday|thursday|friday|saturday|sunday|this week)"
                     r"|what(?:'s| is) on my calendar(?: (today|tomorrow|tonight|monday|tuesday|wednesday|thursday|friday|saturday|sunday|this week))?", t)

    if m and re.search(r"calendar|agenda|schedule|meetings? do i have|anything (?:on|today|tomorrow)", t):
        day = next((g for g in m.groups() if g), "today")

        return intent("calendar", _reach("calendar.week") if "week" in day else _reach("calendar.today", {"when": "today" if day == "tonight" else day}))

    if re.fullmatch(r"(?:what(?:'s| is)|when(?:'s| is)) (?:my )?(?:next|upcoming) (?:meeting|event|appointment|calendar event)s?|what(?:'s| is) (?:coming up|next) on my calendar|what(?:'s| is) next on my (?:calendar|schedule)|my next (?:meeting|event|appointment)", t):
        return intent("calendar next", _reach("calendar.next"))

    # smart home (Home Assistant): lights and plugs are low risk, so these answer at once
    m = re.fullmatch(rf"(?:turn|switch) (on|off) (?:the |my )?(.+? {HOME_THINGS}|{HOME_THINGS})", t) or re.fullmatch(rf"(?:turn|switch) (?:the |my )?(.+? {HOME_THINGS}|{HOME_THINGS}) (on|off)", t)

    if m and not re.search(r"wifi|bluetooth|hotspot|screen|keyboard|backlight|flash ?light|torch|mic|vpn|display|monitor|laptop|computer|phone", m.group(0)):
        word = next(g for g in m.groups() if g in ("on", "off"))
        thing = next(g for g in m.groups() if g not in ("on", "off"))

        return intent("home power", _reach("ha.turn_on" if word == "on" else "ha.turn_off", {"name": thing}), True)

    m = re.fullmatch(rf"(?:set|dim|make|change) (?:the |my )?(.+? {HOME_THINGS}|{HOME_THINGS}) (?:brightness )?(?:to|at) ([\w -]+?)(?: percent| ?%)", t)

    if m and (n := to_number(m.group(2))) is not None and not re.search(r"screen|laptop|display|monitor", m.group(1)):
        return intent("home brightness", _reach("ha.brightness", {"name": m.group(1), "percent": clamp(n)}), True)

    m = re.fullmatch(rf"(?:set|make|change|turn) (?:the |my )?(.+? {HOME_THINGS}|{HOME_THINGS}) (?:to |colou?r to )?(red|green|blue|yellow|orange|purple|pink|white|cyan|magenta|warm white|cool white)", t)

    if m and not re.search(r"screen|laptop|display|monitor", m.group(1)):
        return intent("home colour", _reach("ha.colour", {"name": m.group(1), "colour": m.group(2)}), True)

    # boards plugged in by USB
    if re.fullmatch(r"(?:what|which) (?:boards?|esp32s?|arduinos?|microcontrollers?) (?:is|are) (?:plugged in|connected)(?: to (?:my |the )?(?:computer|laptop|pc|usb))?|(?:is|are) (?:there )?(?:a|an|any) (?:board|esp32|arduino|esp8266|pico|microcontroller)s?(?: plugged in| connected)?"
                    r"|(?:detect|find|check for|look for|scan for) (?:my |the |any )?(?:boards?|esp32s?|arduinos?|microcontrollers?)(?: plugged in)?", t):
        return intent("boards", _reach("board.detect"))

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

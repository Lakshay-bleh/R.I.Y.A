"""Choosing which tools to show the model.

Small local models degrade when shown dozens of tools: the prompt eats the
context window and they pick the wrong one. So each request sees a core set
plus the groups its wording suggests; anything else is one `tools.find` away.
"""

from __future__ import annotations

import re

CORE = {
    "time.now", "system.status", "shell.run", "filesystem.read", "filesystem.list",
    "web.search", "web.fetch", "memory.remember", "memory.recall",
    "schedule.add", "voice.say", "app.open",
}

# tool-name prefix -> words in a request that suggest it
GROUP_WORDS = {
    "home": "light lights lamp lamps thermostat heating heater cooling fan blinds curtain curtains shutter "
            "tv television speaker scene door lock unlock garage alarm switch plug bedroom kitchen living "
            "bathroom hallway house home temperature warmer cooler brighter dim dimmer",
    "screen": "screen screenshot see look click window button desktop visible display shows showing ocr label",
    "input": "click type typing press key keyboard mouse scroll button fill enter",
    "window": "window windows focus switch tab",
    "clipboard": "clipboard copy paste copied",
    "audio": "volume mute unmute louder quieter sound output headphones speakers",
    "display": "brightness dim brighter screen",
    "media": "play pause skip next previous song music track playing",
    "notify": "notify notification alert remind",
    "power": "shutdown shut restart reboot sleep lock suspend power",
    "hardware": "wake serial arduino esp32 usb device wol",
    "process": "process processes running cpu memory ram slow kill quit",
    "app": "open launch start close quit application app program",
    "filesystem": "file files folder directory write save delete create read edit rename move copy",
    "schedule": "remind reminder schedule later tomorrow every daily minutes hours alarm timer",
    "network": "network internet connection wifi ip ping",
    "browser": "chrome browser website webpage web page tab tabs google search site url link login gmail "
               "open visit navigate click fill form",
    "youtube": "youtube video watch play song music playlist channel",
    "video": "video videos pause resume play volume mute fullscreen subtitles captions skip speed seek netflix "
             "twitch forward rewind playing youtube song music louder quieter",
    "cast": "chromecast cast tv television google",
    "tv": "tv television roku hdmi remote channel app",
    "bluetooth": "bluetooth headphones earbuds earphones speaker pair connect airpods",
    "wifi": "wifi wi-fi wireless router internet",
    "adb": "android phone tablet fire stick",
    "net": "network devices scan router ip ping online reachable discover",
    "ssh": "ssh server raspberry pi remote machine",
    "mqtt": "mqtt esp32 tasmota zigbee sensor topic",
    "device": "gadget shelly wled tasmota hue bridge printer router",
    "print": "print printer printing paper",
    "peripherals": "usb monitor monitors hardware peripherals plugged connected",
    "camera": "camera webcam room see picture photo who looking",
    "files": "find search file files document documents downloads folder download recent pdf",
    "watch": "when whenever notify alert watch monitor keep an eye let me know automatically",
    "ai": "model models switch settings yourself ai llm upgrade smarter faster brain ollama",
    "docs": "document documents pdf word docx excel xlsx spreadsheet paper report contract invoice summarize "
            "summary article notes manual resume essay thesis",
    "mail": "email emails mail inbox unread message messages send reply gmail sender subject",
    "calendar": "calendar meeting meetings schedule appointment event events agenda busy free week tomorrow today",
    "todo": "todo todos task tasks list checklist chore chores errand",
    "skills": "skill learn teach yourself new ability create tool automate",
}


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def group_of(tool_name: str) -> str:
    return tool_name.split(".")[0]


def select_tools(goal: str, tools: list, enabled: set[str], limit: int | None) -> list:
    """Pick the tools to offer. `enabled` holds tools already used or found."""

    if limit is None or len(tools) <= limit:
        return list(tools)

    words = _words(goal)
    hits: dict[str, int] = {}

    for group, vocabulary in GROUP_WORDS.items():
        count = len(words & set(vocabulary.split()))

        if count:
            hits[group] = count

    def priority(tool) -> tuple:
        if tool.name in enabled:
            return (0, 0)

        if tool.name in CORE:
            return (1, 0)

        count = hits.get(group_of(tool.name), 0)

        return (2, -count) if count else (9, 0)

    ranked = sorted(tools, key=priority)
    chosen = [t for t in ranked if priority(t)[0] < 9]

    # Never drop already-used tools or the core, even over the limit.
    keep = [t for t in chosen if priority(t)[0] <= 1]
    extra = [t for t in chosen if priority(t)[0] == 2]

    return keep + extra[: max(0, limit - len(keep))]


def find_tools(query: str, tools: list, limit: int = 6) -> list:
    """Rank all tools against a free-text description."""

    words = _words(query)

    def score(tool) -> int:
        text = _words(f"{tool.name.replace('.', ' ').replace('_', ' ')} {tool.description}")
        vocabulary = set(GROUP_WORDS.get(group_of(tool.name), "").split())
        return len(words & text) * 2 + len(words & vocabulary)

    ranked = sorted(tools, key=score, reverse=True)

    return [t for t in ranked if score(t) > 0][:limit]

"""Fast voice commands for writing to someone: "send hello to Shikhar on WhatsApp", "message Shikhar I am late".

Matched on the words as said (not lower-cased), because the message is sent exactly as spoken."""

from __future__ import annotations

import re

from riya.messaging import SERVICE_WORDS, SERVICES
from riya.wake.intents import FILLER, Intent

SVC = r"whats ?app|watsapp|whatsap|telegram|slack"
SAYING = r"(?:saying|that says|that say|which says|with the message|with message|that|:)"
VERBS = r"(?:message|msg|text|ping|dm|whats ?app|telegram|slack)"
NOT_NAMES = {"me", "my", "myself", "the", "a", "an", "from", "about", "history", "box", "app", "number", "back", "us", "him", "her", "them", "all"}
THIS = {"this", "that", "it", "the above", "that above", "this one", "that one"}

PATTERNS = [
    # send a WhatsApp message to Shikhar (on whatsapp) saying hello there
    re.compile(rf"^(?:send|write|drop|shoot)(?: an?)?(?: (?P<s0>{SVC}))?(?: message| text| msg)? to (?P<name>.+?)(?: (?:on|in|via|over|using) (?P<s1>{SVC}))? {SAYING}\s*(?P<text>.+)$", re.I),
    # send hello there to Shikhar on WhatsApp
    re.compile(rf"^(?:send|write|drop|shoot)(?: an?)?(?: (?:message|text|msg))? (?P<text>.+?) to (?P<name>.+?) (?:on|in|via|over|using) (?P<s1>{SVC})$", re.I),
    # send Shikhar a message saying hello
    re.compile(rf"^(?:send|write|drop|shoot) (?P<name>\S+(?: \S+)?) an? (?:(?P<s0>{SVC}) )?(?:message|text|msg)(?: on (?P<s1>{SVC}))? {SAYING}\s*(?P<text>.+)$", re.I),
    # message Shikhar on WhatsApp saying hello | tell Shikhar that I am late | WhatsApp Shikhar saying hi
    re.compile(rf"^(?P<verb>{VERBS}|tell)(?: (?P<s0>{SVC}))? (?P<name>\S+(?: \S+)?)(?: (?:on|in|via|over|using) (?P<s1>{SVC}))? {SAYING}\s*(?P<text>.+)$", re.I),
    # message Shikhar on WhatsApp I will be late
    re.compile(rf"^(?P<verb>{VERBS}|tell) (?P<name>\S+) (?:on|in|via|over|using) (?P<s1>{SVC}) (?P<text>.+)$", re.I),
    # message Shikhar I will be late (no joining word: the first word is the name)
    re.compile(rf"^(?P<verb>{VERBS}) (?P<name>\S+) (?P<text>.+)$", re.I),
]


def service_of(*words) -> str:
    for word in words:
        if word:
            return SERVICE_WORDS.get(re.sub(r"\s+", " ", word.lower().strip()), "")

    return ""


def parse(goal: str) -> dict | None:
    """{"service", "contact", "text"} or None when this is not a request to message someone."""

    t = goal.strip().strip(".!? ")
    t = FILLER.sub("", t.lower() + " ").strip()  # only to find how many filler words lead the sentence
    cut = len(goal.strip().strip(".!? ")) - len(t)
    t = goal.strip().strip(".!? ")[max(cut, 0):].strip() if cut > 0 else goal.strip().strip(".!? ")

    for pattern in PATTERNS:
        m = pattern.match(t)

        if not m:
            continue

        found = m.groupdict()
        name = (found.get("name") or "").strip(" ,")
        text = (found.get("text") or "").strip().strip('"“”').strip()
        verb = (found.get("verb") or "").lower()

        if not name or not text or name.lower() in NOT_NAMES or name.lower().split()[0] in NOT_NAMES:
            continue

        if verb in ("text", "tell") and not found.get("s0") and not found.get("s1") and pattern is PATTERNS[5]:
            continue  # "text ..." alone is too vague to act on without a joining word

        service = service_of(found.get("s0"), found.get("s1"), verb) or "whatsapp"

        return {"service": service, "contact": name, "text": text}

    return None


def message_intent(goal: str) -> Intent | None:
    request = parse(goal)

    if request is None:
        return None

    service = SERVICES[request["service"]]
    contact, text = request["contact"], request["text"]

    if text.lower() in THIS:
        return Intent("message", lambda _run: f"What should I send to {contact}? Say it like this: send hello to {contact} on {service.name}.", False, goal)

    def go(run):
        prep = run("message.prepare", {"service": service.key, "contact": contact, "text": text})
        args = {"service": service.key, "chat": prep["chat"], "text": prep["text"], "exact": bool(prep.get("exact"))}

        try:
            sent = run("message.send", args)

        except RuntimeError as error:
            if "did not approve" in str(error):
                run("message.discard", {"service": service.key, "chat": prep["chat"], "text": prep["text"]})

                return f"Okay, I did not send it to {prep['chat']}."

            raise

        if sent.get("confirmed"):
            return f"Sent to {sent['chat']} on {service.name}."

        return f"I pressed send in the chat with {sent['chat']}, but I could not see the message appear yet. Please look."

    return Intent("message", go, True, goal)

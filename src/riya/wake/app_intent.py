"""Fast voice commands for programs: "what can you do in git", "in docker show running containers", "git status".

Only a request that clearly names a program RIYA has tools for, and clearly matches one safe tool that needs nothing more
from you, runs here. Anything else goes on to the planner, which has the whole pack to choose from."""

from __future__ import annotations

import re

from riya.apptools import registry
from riya.wake.intents import Intent, normalise

HELP_PATTERNS = [
    re.compile(r"^(?:what|which) (?:all )?(?:can|could) (?:you|riya) do (?:for me )?(?:in|with|for|on|inside) (?P<app>.+)$"),
    re.compile(r"^what (?:can|could) (?:i|we) do (?:in|with|on|inside) (?P<app>.+) (?:with you|using you|through you)$"),
    re.compile(r"^what (?:tools|abilities|skills|commands|actions) (?:do you have|can you do|do you know) (?:for|in|with) (?P<app>.+)$"),
    re.compile(r"^(?:help|what can i say) (?:with|in|for) (?P<app>.+)$"),
    re.compile(r"^what (?:can|does) (?P<app>[a-z0-9 .+-]+?) do$"),
    re.compile(r"^(?:teach me|show me|tell me|list) (?:what you can do|your tools|your abilities) (?:in|with|for) (?P<app>.+)$"),
]
ACTION_PATTERNS = [
    re.compile(r"^(?:in|with|using|inside|on) (?:the )?(?P<app>[a-z0-9 .+-]+?)[, ]+(?P<action>.+)$"),
    re.compile(r"^(?P<action>.+?) (?:in|using|with|inside|from) (?:the )?(?P<app>[a-z0-9 .+-]+)$"),
    re.compile(r"^(?P<app>git|docker|gh|npm|ollama)[, ]+(?P<action>.+)$"),
]
STOP = {"the", "a", "an", "my", "me", "show", "tell", "what", "is", "are", "of", "please", "all", "to", "for", "give", "get", "do", "i", "have", "can", "you", "list"}


def tokens(text: str) -> set:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP and len(t) > 1}


def choose(app: str, action: str) -> dict | None:
    """The one safe tool of a pack that clearly matches what was asked, when it needs nothing else; else None."""

    wanted = tokens(action)

    if not wanted:
        return None

    scored = []

    for tool in registry.tools_in(app):
        name = tokens(tool["tool"].split(".", 1)[1].replace("_", " "))
        scored.append((3 * len(wanted & name) + 2 * len(wanted & tokens(tool["words"])) + len(wanted & tokens(tool["description"])), tool))

    scored.sort(key=lambda s: -s[0])

    if not scored or scored[0][0] < 2 or (len(scored) > 1 and scored[0][0] == scored[1][0]):
        return None

    best = scored[0][1]

    return best if best["risk"] in ("safe", "low") and not best["needs"] else None


def say_result(tool: str, result: dict) -> str:
    app = tool.split(".")[0]
    text = str(result.get("output", "") if "output" in result else result)
    lines = [l.strip() for l in text.splitlines() if l.strip()]

    if not result.get("ok", True):
        return f"{app} said: {lines[0][:200] if lines else 'it did not work'}"

    if not lines:
        return f"{app} answered with nothing, which usually means nothing to show."

    for key in ("bookmarks", "history", "downloads", "profiles"):
        if key in result:
            items = result[key]
            names = [(i.get("title") or i.get("url") or i.get("name") or str(i)) if isinstance(i, dict) else str(i) for i in items]

            return f"{len(items)} found: " + "; ".join(str(n)[:60] for n in names[:6]) if items else f"Nothing in {app}'s {key}."

    shown = "; ".join(lines[:7])

    return (shown[:420] + "...") if len(shown) > 420 else shown + (f" (and {len(lines) - 7} more lines)" if len(lines) > 7 else "")


def app_intent(goal: str) -> Intent | None:
    t = normalise(goal)

    if not t or len(t.split()) > 16:
        return None

    for pattern in HELP_PATTERNS:
        m = pattern.match(t)

        if m:
            said = m.group("app").strip()
            info = registry.help_for(said)

            if info["kind"] == "unknown":
                return None  # "what can you do for me in my free time" is a question, not about a program

            return Intent("app help", lambda run, said=said: run("app.help", {"app": said})["say"], False, goal)

    for pattern in ACTION_PATTERNS:
        m = pattern.match(t)

        if not m:
            continue

        app = registry.pack_of(m.group("app"))

        if app is None or not registry.pack_present(app):
            continue

        tool = choose(app, m.group("action"))

        if tool is None:
            continue

        name = tool["tool"]

        return Intent(f"app {name}", lambda run, name=name: say_result(name, run(name, {})), False, goal)

    return None

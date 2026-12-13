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
    re.compile(r"^(?P<app>[a-z0-9][a-z0-9._+-]*)[, ]+(?P<action>.+)$"),  # "git status", "riyademo list" (only when the first word is a program RIYA has tools for)
]
STOP = {"the", "a", "an", "my", "me", "show", "tell", "what", "is", "are", "of", "please", "all", "to", "for", "give", "get", "do", "i", "have", "can", "you", "list"}


def tokens(text: str, keep: bool = False) -> set:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if (keep or t not in STOP) and len(t) > 1}


def choose(app: str, action: str) -> dict | None:
    """The one safe tool of a pack that clearly matches what was asked, when it needs nothing else; else None."""

    wanted = tokens(action) or tokens(action, keep=True)  # "list" alone is still a request

    if not wanted:
        return None

    scored = []

    for tool in registry.tools_in(app):
        name = tokens(tool["tool"].split(".", 1)[1].replace("_", " "), keep=True)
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

    if tool == "git.status":
        branch = lines[0].lstrip("# ").split("...")[0] if lines[0].startswith("##") else "?"
        changes = [l for l in lines if not l.startswith("##")]
        untracked = sum(1 for l in changes if l.startswith("??"))

        return f"On {branch}: " + (f"{len(changes) - untracked} changed and {untracked} new files." if changes else "nothing has changed.") + (f" In {result['folder']}." if result.get("folder") else "")

    lines = [re.sub(r"\s{2,}", "  ", l) for l in lines]
    shown = "; ".join(lines[:7])

    return (shown[:420] + "...") if len(shown) > 420 else shown + (f" (and {len(lines) - 7} more lines)" if len(lines) > 7 else "")


LEARN_NEW = re.compile(r"^(?:learn|study|scan|look for|check for|find)(?: my| the| all| any)?(?: new| newly installed)? (?:apps|software|programs|installs|installed apps|installed software|installed programs)$"
                       r"|^(?:what|anything) (?:new )?(?:did i install|have i installed)(?: lately| recently)?$")
LEARN_ALL = re.compile(r"^(?:learn|study|build tools for|make tools for) (?:all|every|everything)(?: of)?(?: my| the)?(?: apps| software| programs| installed apps| installed software| installed programs)?$")
LEARN_ONE = re.compile(r"^(?:learn|study|build tools for|make tools for|get tools for|teach yourself) (?:the )?(?P<app>[a-z0-9][a-z0-9 .+-]{1,40})$")


def known_program(name: str) -> bool:
    """A program or app that is really here (so "learn spanish" is left to the planner)."""

    import shutil

    from riya.wake.apps import find_app, installed_apps

    key = name.strip().replace(" ", "-")

    return bool(shutil.which(key) or shutil.which(key.replace("-", "")) or find_app(name, installed_apps()))


def app_intent(goal: str) -> Intent | None:
    t = normalise(goal)

    if not t or len(t.split()) > 16:
        return None

    if LEARN_NEW.match(t):
        return Intent("learn apps", lambda run: run("app.learn", {"app": "new"})["say"], True, goal)

    if LEARN_ALL.match(t):
        return Intent("learn all apps", lambda run: run("app.learn", {"app": "all"})["say"], True, goal)

    m = LEARN_ONE.match(t)

    if m and known_program(m.group("app")):
        said = m.group("app").strip()

        return Intent("learn app", lambda run, said=said: run("app.learn", {"app": said})["say"], True, goal)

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

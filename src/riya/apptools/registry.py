"""Which programs are here, what RIYA can do in each, and the generic fallbacks for programs without a hand-made pack."""

from __future__ import annotations

import os
import re
import shlex
import shutil
from pathlib import Path

from riya.apptools import base, packs
from riya.apptools.base import AppError, Spec, clip

READ_VERBS = {"--help", "-h", "help", "--version", "-v", "-V", "version", "list", "ls", "status", "show", "info", "get", "describe", "search", "find", "inspect",
              "doctor", "which", "env", "whoami", "ps", "top", "stats", "logs", "log", "view", "print"}
WRITE_SET = {"rm", "del", "delete", "remove", "uninstall", "purge", "kill", "reset", "format", "wipe", "push", "publish", "install", "upgrade", "update", "apply", "destroy", "drop",
             "prune", "clean", "write", "set", "add", "create", "edit", "move", "mv", "cp", "rename", "start", "stop", "restart", "enable", "disable", "login", "logout", "force", "yes", "f", "y",
             "output", "out", "exec", "delete-branch"}
SHELL_BITS = re.compile(r"[;&|`$<>\\\n]")


def present(program: str) -> bool:
    return base.which(program) is not None


# what has to be on the computer for a pack to be offered: the app name -> programs (any of them)
PACK_PROGRAMS = {"git": ("git",), "docker": ("docker",), "gh": ("gh",), "code": ("code",), "ollama": ("ollama",), "libreoffice": ("soffice", "libreoffice"),
                 "npm": ("npm",), "node": ("node",), "pkg": ("apt", "snap", "flatpak", "pip", "npm"), "chrome": ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "brave-browser", "microsoft-edge"),
                 "player": ("mpv", "vlc")}


def learned_pack(app: str) -> dict | None:
    """The pack RIYA generated for software installed later (see learn.py), or None."""

    from riya.apptools import learn

    return learn.load_learned().get(app)


def pack_present(app: str) -> bool:
    learned = learned_pack(app)

    if learned is not None:
        return bool(learned.get("desktop")) if learned.get("kind") == "gui" else os.path.exists(learned.get("binary", ""))

    if app == "chrome":
        return any(present(p) for p in PACK_PROGRAMS["chrome"]) or bool(packs.browser_dirs())

    return any(present(p) for p in PACK_PROGRAMS.get(app, ()))


def all_specs() -> list[Spec]:
    return list(packs.SPECS)


def pack_names() -> list[str]:
    seen = []

    from riya.apptools import learn

    for app in [s.app for s in packs.SPECS] + [n[0] for n in packs.NATIVE] + list(learn.load_learned()):
        if app not in seen:
            seen.append(app)

    return seen


def pack_of(said: str) -> str | None:
    """"vs code" / "chrome" / "github" -> the pack name, or None."""

    word = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", said.lower())).strip()
    word = re.sub(r"^(?:the|my) ", "", word)
    word = packs.APP_ALIASES.get(word, word)
    word = word if word in pack_names() else re.sub(r" ", "_", word)

    return word if word in pack_names() else None


def tools_in(app: str) -> list[dict]:
    """[{"tool", "description", "risk", "needs": [..]}] of one pack."""

    learned = learned_pack(app)

    if learned is not None:
        return [{"tool": f"{app}.{t['name']}", "description": t["description"], "risk": t["risk"], "words": t["name"].replace("_", " "),
                 "needs": []} for t in learned["tools"]]

    out = [{"tool": s.tool_name, "description": s.description, "risk": s.risk, "words": s.words,
            "needs": [k for k, (_t, _d, default) in s.params.items() if default is base.REQUIRED]} for s in packs.SPECS if s.app == app]
    out += [{"tool": f"{a}.{n}", "description": d, "risk": risk, "words": w, "needs": [k for k, (_t, _d, default) in params.items() if default is base.REQUIRED]}
            for a, n, d, _h, params, risk, w, _b in packs.NATIVE if a == app]

    return out


def help_for(said: str) -> dict:
    """What RIYA can do in an app: its hand-made tools, else what its command line offers, else how to use it on screen."""

    app = pack_of(said)

    if app:
        found = tools_in(app)

        return {"app": app, "kind": "pack", "installed": pack_present(app), "tools": found,
                "say": f"In {app} I can " + ", ".join(t["tool"].split(".", 1)[1].replace("_", " ") for t in found[:10]) + (f" and {len(found) - 10} more" if len(found) > 10 else "") + "."}

    name = said.strip().lower()
    binary = shutil.which(name.replace(" ", "-")) or shutil.which(name.replace(" ", ""))

    if binary:
        parsed = parse_help(base.runner([binary, "--help"], timeout=10)["output"])

        return {"app": name, "kind": "cli", "installed": True, "binary": binary, "commands": parsed,
                "say": f"{name} is a command-line program" + (f" with commands like {', '.join(parsed[:8])}." if parsed else ".") + " I can read its help and run it with app.cli_read, and run changes after you approve."}

    from riya.wake.apps import find_app, installed_apps

    app_entry = find_app(said, installed_apps())

    if app_entry is not None:
        return {"app": app_entry.name, "kind": "gui", "installed": True,
                "say": f"{app_entry.name} is a window app. I can open it and then read and click through its screen (app.gui, then the screen tools)."}

    return {"app": said, "kind": "unknown", "installed": False, "say": f"I do not see {said} on this computer."}


def parse_help(text: str) -> list[str]:
    """The sub-commands a --help lists ("Commands:" / "Available Commands:" / "Management Commands:" sections)."""

    found, inside = [], False

    for line in text.splitlines():
        if re.match(r"^\s*(?:[A-Za-z ]*commands|subcommands|usage:? .*\[command\])\b.*:?\s*$", line, re.I) and line.rstrip().endswith(":"):
            inside = True

            continue

        if inside:
            m = re.match(r"^\s{1,8}([a-z][a-z0-9_-]{1,24})\b(?:\s{2,}|\s*$|,)", line)

            if m:
                found.append(m.group(1))

            elif line.strip() == "" and found:
                inside = False

            elif not line.startswith(" ") and line.strip():
                inside = False

    return list(dict.fromkeys(found))


def split_command(args: str | list) -> list[str]:
    if isinstance(args, list):
        return [str(a) for a in args]

    if SHELL_BITS.search(args or ""):
        raise AppError("Commands run without a shell, so ; & | > < $ and backticks are not allowed")

    return shlex.split(args or "")


def program_path(app: str) -> str:
    import os

    if os.path.isabs(app or "") and os.path.isfile(app) and os.access(app, os.X_OK):
        return app  # a learned pack points at the program's full path

    if not re.fullmatch(r"[A-Za-z0-9._+-]+", app or ""):
        raise AppError(f"{app!r} is not a program name")

    path = shutil.which(app)

    if path is None:
        raise AppError(f"{app} is not installed on this computer")

    return path


def cli_read(app: str, args: str = "--help") -> dict:
    """Run a program with arguments that only look at things (help, version, list, status, ...). Anything that could change something is refused here."""

    path = program_path(app)
    words = split_command(args)
    first = words[0] if words else "--help"

    if first not in READ_VERBS or {w.lstrip("-").split("=")[0].lower() for w in words[1:]} & WRITE_SET:
        raise AppError(f"That is not a read-only request for {app}. Use app.cli_run, which asks you first")

    return {**base.runner([path, *words], timeout=30), "ran": f"{app} {' '.join(words)}"}


def cli_run(app: str, args: str = "", folder: str = "") -> dict:
    path = program_path(app)
    words = split_command(args)
    cwd = str(Path(folder).expanduser()) if folder else None

    if cwd and not Path(cwd).is_dir():
        raise AppError(f"There is no folder {cwd}")

    return {**base.runner([path, *words], cwd=cwd, timeout=120), "ran": f"{app} {' '.join(words)}"}


def gui(app: str, wait: float = 15.0, sleep=None, eyes=None) -> dict:
    """Open a window app and read what it shows, ready for the screen tools to go on from there."""

    import time

    from riya.eyes import Eyes
    from riya.wake.apps import find_app, installed_apps, launch

    sleep = sleep or time.sleep
    found = find_app(app, installed_apps())

    if found is None:
        raise AppError(f"I could not find an app called {app}")

    eyes = eyes or Eyes()
    launch(found)
    key = found.name.lower().split()[0]
    end = time.monotonic() + wait
    title = ""

    while time.monotonic() < end:
        sleep(1.0)
        title = next((w["title"] for w in eyes.windows() if key in (w["title"] + " " + w["app"]).lower()), "")

        if title:
            break

    if not title:
        return {"ok": True, "opened": found.name, "window": "", "note": "It was started but no window showed yet. Use screen.read in a moment."}

    view = eyes.read(window=title)

    return {"ok": True, "opened": found.name, "window": title, "summary": clip(view.get("summary", ""), 1500)}


def read_window(name: str, eyes=None) -> dict:
    """What an already-open window app shows (no launching): for the `read` tool of a learned window-app pack."""

    from riya.eyes import Eyes

    eyes = eyes or Eyes()
    key = name.lower().split()[0]
    title = next((w["title"] for w in eyes.windows() if key in (w["title"] + " " + w["app"]).lower()), "")

    if not title:
        raise AppError(f"{name} is not open. Open it first")

    return {"ok": True, "window": title, "summary": clip(eyes.read(window=title).get("summary", ""), 1500)}

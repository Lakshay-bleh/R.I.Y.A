"""Learning new software: notice what was installed, and build a tool pack for it in the same style as the hand-made ones.

What counts as "new software" is what a person installed on purpose, not every library a package pulled in:
  * packages installed by hand (apt-mark showmanual), snaps and flatpak apps;
  * programs that appeared in the user's own bin folders (pip --user, npm -g, cargo, go, ~/.local/bin, /usr/local/bin);
  * new entries in the app menu (AppImages, browser app shortcuts, anything with a launcher).

A pack for a known program is the hand-made one (git, docker, ...). Any other command-line program gets a generated one from its
own --help: one tool per command it lists, `help`, `version`, `read` (only looking commands) and `run` (anything: asks first).
A window-only app gets `open` and `read`. Commands that are not plainly read-only are marked dangerous, so they always ask.

Nothing here runs a program except `--help`/`--version` on the new program (time-limited, no shell). Packs are saved in
~/.riya/apps/learned.json; every tool service is built from that file, so a learned pack is available at once and goes away
when the program is uninstalled."""

from __future__ import annotations

import fnmatch
import glob
import hashlib
import json
import os
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from riya.apptools import base, registry
from riya.paths import riya_home, write_text_atomic

SAFE_VERBS = {"list", "ls", "status", "show", "info", "get", "describe", "search", "find", "inspect", "version", "help", "ps", "logs", "log", "view", "doctor", "check",
              "diff", "stats", "top", "history", "env", "whoami", "tree", "cat", "print", "verify", "validate", "lint", "outdated", "completion", "which", "config-list", "df", "du"}
NOISE_BINS = {"python", "python3", "pip", "pip3", "easy_install", "wheel", "activate", "deactivate", "env", "bash", "sh", "dash", "zsh"}
NOISE_SNAPS = re.compile(r"^(core\d*|bare|snapd|gnome-.*|gtk-.*|mesa-.*|.*-runtime|.*-sdk|.*-themes|.*-platform|kf\d.*|qt\d.*)$")
MAX_COMMANDS = 25
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def store_dir() -> Path:
    folder = riya_home() / "apps"
    folder.mkdir(parents=True, exist_ok=True)

    return folder


def sanitize(name: str) -> str:
    """A tool-group name: lower case letters, digits, underscores, starting with a letter. "" when nothing usable is left."""

    name = re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")

    return name if re.fullmatch(r"[a-z][a-z0-9_]{1,30}", name) else ""


DANGER_PARTS = {"rm", "remove", "delete", "del", "kill", "reset", "wipe", "format", "purge", "destroy", "drop", "prune", "clean", "write", "set", "edit", "push", "install", "start", "stop", "restart", "enable", "disable"}


def risk_of_verb(verb: str) -> str:
    """Only a plainly read-only command runs unasked ("list", "status", "show-environment", "is-active"); anything else asks."""

    parts = [p for p in re.split(r"[-_]", verb.lower()) if p]

    if verb.lower() in SAFE_VERBS or (parts and (parts[0] in SAFE_VERBS or parts[0] in ("is", "has", "get")) and not set(parts[1:]) & DANGER_PARTS):
        return "safe"

    return "dangerous"


# ------------------------------------------------------------------------------------------------------- the store


def load_learned() -> dict:
    try:
        return json.loads((store_dir() / "learned.json").read_text(encoding="utf-8")).get("packs", {})

    except (OSError, ValueError):
        return {}


def save_learned(packs: dict) -> None:
    write_text_atomic(store_dir() / "learned.json", json.dumps({"packs": packs}, indent=1))


def load_manifest() -> dict | None:
    try:
        return json.loads((store_dir() / "manifest.json").read_text(encoding="utf-8"))

    except (OSError, ValueError):
        return None


def save_manifest(manifest: dict) -> None:
    write_text_atomic(store_dir() / "manifest.json", json.dumps(manifest))


def forget(app: str) -> bool:
    packs = load_learned()
    found = packs.pop(sanitize(app), None)

    if found is not None:
        save_learned(packs)

    return found is not None


# ---------------------------------------------------------------------------------------------------- the scanner


@dataclass
class Candidate:
    app: str                 # the tool group: "ripgrep" -> ripgrep.*
    display: str             # what to call it out loud
    source: str              # apt, snap, flatpak, bin, desktop
    binary: str = ""         # full path of its command-line program, if it has one
    desktop: str = ""        # the app-menu id, if it has a launcher


class Scanner:
    """Looks at what is installed. Every input (folders, commands) can be replaced, so tests never touch the real computer."""

    def __init__(self, home: Path | None = None, runner=None, which=None, bin_dirs=None, desktop_apps=None, signature_files=None):
        self.home = Path(home) if home else Path.home()
        self._run = runner or (lambda argv, **k: base.runner(argv, **k))
        self.which = which or base.which
        self._bin_dirs = bin_dirs
        self._desktop_apps = desktop_apps
        self._signature_files = signature_files

    def bin_dirs(self) -> list[Path]:
        if self._bin_dirs is not None:
            return [Path(d) for d in self._bin_dirs]

        home = self.home
        dirs = [home / ".local/bin", home / ".cargo/bin", home / "go/bin", home / ".npm-global/bin", Path("/usr/local/bin"), Path("/snap/bin")]
        dirs += [Path(p) for p in sorted(glob.glob(str(home / ".nvm/versions/node/*/bin")))]

        return [d for d in dirs if d.is_dir()]

    def bins(self) -> dict:
        found = {}

        for folder in self.bin_dirs():
            try:
                for entry in os.scandir(folder):
                    if entry.is_file() and os.access(entry.path, os.X_OK) and not entry.name.startswith(".") and entry.name not in NOISE_BINS:
                        found.setdefault(entry.name, entry.path)

            except OSError:
                continue

        return found

    def lines(self, argv: list, timeout: float = 20) -> list[str]:
        if self.which(argv[0]) is None:
            return []

        try:
            result = self._run(argv, timeout=timeout)

        except Exception:
            return []

        return [l for l in result.get("output", "").splitlines() if l.strip()] if result.get("ok") else []

    def apt_manual(self) -> list[str]:
        return sorted(l.strip() for l in self.lines(["apt-mark", "showmanual"]))

    def snaps(self) -> list[str]:
        rows = self.lines(["snap", "list"])[1:]

        return sorted(r.split()[0] for r in rows if r.split() and not NOISE_SNAPS.match(r.split()[0]))

    def flatpaks(self) -> list[str]:
        return sorted(l.strip() for l in self.lines(["flatpak", "list", "--app", "--columns=application"]))

    def desktop(self) -> dict:
        if self._desktop_apps is not None:
            return dict(self._desktop_apps)

        from riya.wake.apps import installed_apps

        return {a.app_id: a.name for a in installed_apps()}

    def snapshot(self) -> dict:
        return {"apt": self.apt_manual(), "snap": self.snaps(), "flatpak": self.flatpaks(), "bins": sorted(self.bins()), "desktop": self.desktop()}

    def signature(self) -> str:
        """Cheap: when none of these folders or files changed, nothing was installed or removed, so no scan is needed."""

        files = self._signature_files
        if files is None:
            files = [Path("/var/lib/dpkg/status"), Path("/var/lib/snapd/state.json"), Path("/var/lib/flatpak/app"), self.home / ".local/share/flatpak/app", *self.bin_dirs()]
            from riya.wake.apps import linux_dirs

            files += [d for d in linux_dirs() if d.is_dir()]

        stamps = []

        for path in files:
            try:
                stamps.append(f"{path}:{Path(path).stat().st_mtime_ns}")

            except OSError:
                continue

        return hashlib.sha1("|".join(stamps).encode()).hexdigest()

    def package_files(self, package: str) -> list[str]:
        return self.lines(["dpkg", "-L", package])

    def candidates(self, old: dict, new: dict) -> list[Candidate]:
        """What was installed since `old`: one Candidate per program, command-line side and window side joined."""

        found: dict[str, Candidate] = {}
        bins = self.bins()

        def add(app: str, display: str, source: str, binary: str = "", desktop: str = ""):
            key = sanitize(app)

            if not key:
                return

            have = found.setdefault(key, Candidate(key, display, source))
            have.binary = have.binary or binary
            have.desktop = have.desktop or desktop

        for name in sorted(set(new.get("bins", [])) - set(old.get("bins", []))):
            add(name, name, "bin", bins.get(name, ""))

        for pkg in sorted(set(new.get("apt", [])) - set(old.get("apt", []))):
            files = self.package_files(pkg)
            programs = [Path(f).name for f in files if re.match(r"^/(?:usr/)?s?bin/[^/]+$|^/usr/games/[^/]+$", f)]
            menu = [Path(f).stem for f in files if f.endswith(".desktop") and "/applications/" in f]
            program = next((p for p in programs if p == pkg), programs[0] if programs else "")
            add(pkg, pkg, "apt", (self.which(program) or "") if program else "", menu[0] if menu else "")

        for name in sorted(set(new.get("snap", [])) - set(old.get("snap", []))):
            menu = next((i for i in new.get("desktop", {}) if i.startswith(name + "_")), "")
            add(name, name, "snap", name and self.which(name) or "", menu)

        for app_id in sorted(set(new.get("flatpak", [])) - set(old.get("flatpak", []))):
            add(app_id.split(".")[-1], app_id.split(".")[-1], "flatpak", "", app_id)

        for app_id in sorted(set(new.get("desktop", {})) - set(old.get("desktop", {}))):
            add(new["desktop"][app_id], new["desktop"][app_id], "desktop", "", app_id)

        return list(found.values())


# --------------------------------------------------------------------------------------------- building a pack


def parse_pairs(text: str) -> list:
    """[(command, one-line description)] from a --help's command section."""

    found, inside = [], False

    for line in text.splitlines():
        if re.match(r"^\s*(?:[A-Za-z ]*commands|subcommands)\b.*:\s*$", line, re.I):
            inside = True

            continue

        if inside:
            m = re.match(r"^\s{1,8}([a-z][a-z0-9_-]{1,24})\b(?:[ ,|]+(?:\[[^\]]*\]|<[^>]*>|\S+ )*)?\s{2,}(\S.*)?$", line)

            if m:
                found.append((m.group(1), (m.group(2) or "").strip()))

            elif re.match(r"^\s{1,8}([a-z][a-z0-9_-]{1,24})\s*$", line):
                found.append((line.strip(), ""))

            elif line.strip() == "" and found:
                inside = False

            elif line.strip() and not line.startswith(" "):
                inside = False

    seen, unique = set(), []

    for command, description in found:
        if command not in seen and command not in ("help",):
            seen.add(command)
            unique.append((command, description))

    return unique[:MAX_COMMANDS]


def generate_cli(candidate: Candidate, runner=None) -> dict:
    run = runner or (lambda argv, **k: base.runner(argv, **k))
    binary = candidate.binary
    program = Path(binary).name

    def ask(*args):
        try:
            out = run([binary, *args], timeout=8)

            return ANSI.sub("", out.get("output", "")) if out.get("ok") or out.get("output") else ""

        except Exception:
            return ""

    helptext = ask("--help") or ask("-h") or ask("help")
    version = ask("--version") or ask("-V")
    commands = parse_pairs(helptext)
    tools = [
        {"name": "help", "description": f"What {program} can do (its own help; optionally for one command).", "fixed": [], "help": True, "risk": "safe", "args": "command"},
        {"name": "read", "description": f"Run {program} with arguments that only look at things (version, list, status, show...). Refuses anything that could change something.", "fixed": [], "risk": "low", "args": "args", "readonly": True},
        {"name": "run", "description": f"Run {program} with any arguments (no shell). Asks first.", "fixed": [], "risk": "dangerous", "args": "args"},
    ]

    if version.strip():
        tools.insert(0, {"name": "version", "description": f"{program}'s version: {version.strip().splitlines()[0][:80]}", "fixed": ["--version"], "risk": "safe"})

    for command, description in commands:
        name = sanitize(command)

        if name and name not in {t["name"] for t in tools}:
            tools.append({"name": name, "description": f"{program} {command}: {description or 'run this command'}", "fixed": [command], "risk": risk_of_verb(command), "args": "args"})

    return {"app": candidate.app, "display": candidate.display, "kind": "cli", "source": candidate.source, "binary": binary, "desktop": candidate.desktop, "learned": int(time.time()), "tools": tools}


def generate_gui(candidate: Candidate) -> dict:
    return {"app": candidate.app, "display": candidate.display, "kind": "gui", "source": candidate.source, "binary": "", "desktop": candidate.desktop, "learned": int(time.time()),
            "tools": [{"name": "open", "description": f"Open {candidate.display} and read what it shows.", "risk": "moderate"},
                      {"name": "read", "description": f"Read what {candidate.display} shows on screen right now (it must be open).", "risk": "safe"}]}


def curated_app(candidate: Candidate) -> str | None:
    """The hand-made pack for this program, when there is one."""

    for app in (candidate.app, sanitize(Path(candidate.binary).name) if candidate.binary else ""):
        if app and app in registry.pack_names():
            return app

    for app, programs in registry.PACK_PROGRAMS.items():
        if candidate.binary and Path(candidate.binary).name in programs:
            return app

    return None


def learn_candidate(candidate: Candidate, runner=None) -> dict:
    """{"app", "display", "tools": n, "kind", "asks": n dangerous} after saving the pack (or noting the hand-made one)."""

    curated = curated_app(candidate)

    if curated is not None:
        have = registry.tools_in(curated)

        return {"app": curated, "display": candidate.display, "tools": len(have), "kind": "curated", "asks": sum(1 for t in have if t["risk"] == "dangerous")}

    pack = generate_cli(candidate, runner) if candidate.binary else generate_gui(candidate)
    packs = load_learned()
    packs[candidate.app] = pack
    save_learned(packs)

    return {"app": candidate.app, "display": candidate.display, "tools": len(pack["tools"]), "kind": pack["kind"], "asks": sum(1 for t in pack["tools"] if t["risk"] == "dangerous")}


def announcement(done: dict) -> str:
    text = f"I learned {done['tools']} tools for {done['display']}."

    if done["asks"]:
        text += f" The {done['asks']} that change things will ask you first."

    return text


# ------------------------------------------------------------------------------------------------- scanning


def prune(scanner: Scanner) -> list[str]:
    """Forget learned packs whose program is gone."""

    packs = load_learned()
    gone = []
    menu = scanner.desktop()

    for app, pack in list(packs.items()):
        binary_gone = pack.get("binary") and not os.path.exists(pack["binary"]) and scanner.which(Path(pack["binary"]).name) is None
        desktop_gone = not pack.get("binary") and pack.get("desktop") and pack["desktop"] not in menu

        if binary_gone or desktop_gone:
            packs.pop(app)
            gone.append(app)

    if gone:
        save_learned(packs)

    return gone


def scan(scanner: Scanner | None = None, announce=None, force: bool = False, runner=None) -> dict:
    """One look at what is installed. The first look only records what is there (a baseline): it never builds hundreds of packs at once.
    Returns {"baseline": bool, "learned": [...], "forgot": [...]}; `announce(text)` is told about each pack."""

    scanner = scanner or Scanner()
    signature = scanner.signature()
    old = load_manifest()

    if old is not None and old.get("signature") == signature and not force:
        return {"baseline": False, "learned": [], "forgot": [], "changed": False}

    new = scanner.snapshot()
    new["signature"] = signature

    if old is None:
        save_manifest(new)

        return {"baseline": True, "learned": [], "forgot": [], "changed": True}

    learned = []

    for candidate in scanner.candidates(old, new):
        try:
            done = learn_candidate(candidate, runner)

        except Exception:
            continue

        learned.append(done)

        if announce:
            announce(announcement(done))

    forgot = prune(scanner)
    save_manifest(new)

    return {"baseline": False, "learned": learned, "forgot": forgot, "changed": True}


def learn_named(name: str, scanner: Scanner | None = None, runner=None) -> dict:
    """Learn one program or app now, by the name a person says ("ripgrep", "htop", "obsidian")."""

    scanner = scanner or Scanner()
    key = re.sub(r"\s+", "-", name.strip().lower())
    binary = scanner.which(key) or scanner.which(key.replace("-", "")) or scanner.bins().get(key, "")
    desktop = ""
    display = name.strip()

    from riya.wake.apps import App, find_app

    menu = [App(n, i, i) for i, n in scanner.desktop().items()]
    found = find_app(name, menu)

    if found is not None:
        desktop, display = found.app_id, found.name

    if not binary and not desktop:
        raise base.AppError(f"I could not find a program or app called {name} on this computer")

    app = sanitize(Path(binary).name if binary else display)

    if not app:
        raise base.AppError(f"I cannot make tools for {name}: its name is not usable")

    return learn_candidate(Candidate(app, display, "named", binary, desktop), runner)


def learn_everything(scanner: Scanner | None = None, runner=None, limit: int = 60) -> list[dict]:
    """The packs for what is installed by hand right now (the part a baseline scan skips). Capped, so it is never a flood."""

    scanner = scanner or Scanner()
    now = scanner.snapshot()
    done = []

    for candidate in scanner.candidates({}, now)[:limit]:
        try:
            done.append(learn_candidate(candidate, runner))

        except Exception:
            continue

    return done


# --------------------------------------------------------------------------------------------- the tools


def learned_specs() -> list:
    """Specs (see base.Spec) for every learned command-line pack."""

    specs = []

    for app, pack in load_learned().items():
        if pack.get("kind") != "cli" or not pack.get("binary"):
            continue

        binary = pack["binary"]

        for tool in pack["tools"]:
            fixed = list(tool.get("fixed", []))
            takes = tool.get("args")
            params = {takes: ("string", "Arguments" if takes == "args" else "A command, like list", "")} if takes else {}

            if tool.get("readonly"):
                def build(a, binary=binary):
                    return [binary, *registry.split_command(a.get("args", "") or "--help")]

                spec = base.Spec(app, tool["name"], tool["description"], build, params, tool.get("risk", "dangerous"), tool["name"], binary)
                specs.append(ReadOnlySpec.wrap(spec))

                continue

            if tool.get("help"):
                def build(a, binary=binary):
                    return [binary, *([a["command"]] if a.get("command") else []), "--help"]

            else:
                def build(a, binary=binary, fixed=fixed, takes=takes):
                    return [binary, *fixed, *(registry.split_command(a.get(takes, "")) if takes else [])]

            specs.append(base.Spec(app, tool["name"], tool["description"], build, params, tool.get("risk", "dangerous"), tool["name"], binary))

    return specs


class ReadOnlySpec(base.Spec):
    """A learned `read` tool: runs only commands that look and never change anything (same rule as app.cli_read)."""

    @classmethod
    def wrap(cls, spec):
        return cls(spec.app, spec.name, spec.description, spec.build, spec.params, spec.risk, spec.words, spec.binary, spec.cwd, spec.timeout)

    def run(self, **given):
        args = self.fill(given)

        return registry.cli_read(self.binary, args.get("args") or "--help")

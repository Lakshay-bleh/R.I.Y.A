"""Deep tool packs for the programs people use every day, written as data (see base.Spec).

Reads are "safe"; a change that can be undone is "moderate"; anything that cannot be undone, leaves the computer
(push, merge, publish), deletes, or installs is "dangerous" and always waits for approval. Command lines, not
clicking: they are exact and they work with the window closed."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import shutil
import tempfile
from pathlib import Path

from riya.apptools.base import REQUIRED, AppError, Spec, runner

S, I, B = "string", "integer", "boolean"


def p(kind, description, default=""):
    return (kind, description, default)


def need(kind, description):
    return (kind, description, REQUIRED)


REPO = p(S, "Folder of the repository (default: the one used last)")


def args_of(text: str) -> list:
    """Extra words for a command, split like a shell would but never run by one."""

    import shlex

    return shlex.split(text or "")


# ---------------------------------------------------------------------------------------------------- git


def git(name, description, build, params=None, risk="safe", words="", timeout=30):
    # a change is never made to "whichever repository was used last": the folder must be named
    repo = REPO if risk in ("safe", "low") else need(S, "Folder of the repository")

    return Spec("git", name, description, lambda a: ["git", *build(a)], {"repo": repo, **(params or {})}, risk, words, "git", "repo", timeout)


GIT = [
    git("status", "Branch and changed files of a repository.", lambda a: ["status", "--short", "--branch"], words="status changes modified what changed branch"),
    git("log", "Recent commits (one line each).", lambda a: ["log", f"-{int(a['count'])}", "--pretty=format:%h %an %ar  %s"], {"count": p(I, "How many", 10)}, words="log history commits recent"),
    git("diff", "What changed (not yet committed), or only the staged changes.", lambda a: ["diff", *(["--staged"] if a["staged"] else []), "--stat", *([a["path"]] if a["path"] else [])],
        {"staged": p(B, "Only staged changes", False), "path": p(S, "Only this file")}, words="diff difference changes"),
    git("show", "One commit: message and files.", lambda a: ["show", "--stat", "--pretty=fuller", a["rev"]], {"rev": p(S, "Commit, tag or branch", "HEAD")}, words="show commit"),
    git("branches", "Local branches and the current one.", lambda a: ["branch", "-vv"], words="branches branch list"),
    git("remotes", "Where the repository pushes and pulls.", lambda a: ["remote", "-v"], words="remote remotes origin"),
    git("blame", "Who last changed each line of a file.", lambda a: ["blame", "--date=short", "-L", f"{int(a['from_line'])},{int(a['to_line'])}", a["path"]],
        {"path": need(S, "File"), "from_line": p(I, "First line", 1), "to_line": p(I, "Last line", 40)}, words="blame who wrote"),
    git("stash_list", "Saved stashes.", lambda a: ["stash", "list"], words="stash list"),
    git("fetch", "Download new commits without changing your files.", lambda a: ["fetch", "--all", "--prune"], risk="low", words="fetch download update remotes", timeout=120),
    git("add", "Stage files for the next commit.", lambda a: ["add", *args_of(a["paths"])], {"paths": need(S, "Files to stage (a dot for everything)")}, risk="moderate", words="add stage"),
    git("commit", "Commit what is staged (or everything tracked with all=true).", lambda a: ["commit", *(["-a"] if a["all"] else []), "-m", a["message"]],
        {"message": need(S, "Commit message"), "all": p(B, "Include every tracked change", False)}, risk="moderate", words="commit save"),
    git("checkout", "Switch to a branch (or make a new one).", lambda a: ["checkout", *(["-b"] if a["create"] else []), a["branch"]],
        {"branch": need(S, "Branch"), "create": p(B, "Create it", False)}, risk="moderate", words="checkout switch branch"),
    git("pull", "Bring in the remote's new commits (fast-forward only).", lambda a: ["pull", "--ff-only"], risk="moderate", words="pull update", timeout=120),
    git("stash", "Put the uncommitted changes aside.", lambda a: ["stash", "push", *(["-m", a["message"]] if a["message"] else [])], {"message": p(S, "Label")}, risk="moderate", words="stash shelve"),
    git("push", "Send commits to the remote (leaves this computer: asks first).", lambda a: ["push", *([a["remote"], a["branch"]] if a["branch"] else [])],
        {"remote": p(S, "Remote", "origin"), "branch": p(S, "Branch (default: the current one's upstream)")}, risk="dangerous", words="push publish upload", timeout=120),
    git("reset_hard", "Throw away uncommitted changes and move to a commit (cannot be undone).", lambda a: ["reset", "--hard", a["rev"]], {"rev": p(S, "Commit", "HEAD")}, risk="dangerous", words="reset discard"),
    git("clone", "Copy a repository from a URL.", lambda a: ["clone", a["url"], *([a["dest"]] if a["dest"] else [])], {"url": need(S, "Repository URL"), "dest": p(S, "Folder name")}, risk="moderate", words="clone copy download repo", timeout=300),
]


# ------------------------------------------------------------------------------------------------- docker


def docker(name, description, build, params=None, risk="safe", words="", timeout=30):
    return Spec("docker", name, description, lambda a: ["docker", *build(a)], params or {}, risk, words, "docker", "", timeout)


DOCKER = [
    docker("ps", "Containers (running, or all).", lambda a: ["ps", *(["-a"] if a["all"] else []), "--format", "table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}"],
           {"all": p(B, "Include stopped ones", False)}, words="running containers list ps what is running"),
    docker("images", "Downloaded images and their sizes.", lambda a: ["images", "--format", "table {{.Repository}}\t{{.Tag}}\t{{.Size}}"], words="images downloaded"),
    docker("logs", "The last lines a container printed.", lambda a: ["logs", "--tail", str(int(a["lines"])), a["container"]], {"container": need(S, "Container name or id"), "lines": p(I, "How many lines", 50)}, words="logs output"),
    docker("stats", "CPU and memory of the running containers right now.", lambda a: ["stats", "--no-stream", "--format", "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}"], words="stats cpu memory usage"),
    docker("inspect", "Full details of a container or image.", lambda a: ["inspect", a["name"]], {"name": need(S, "Container or image")}, words="inspect details"),
    docker("info", "Docker's own status (version, storage, containers).", lambda a: ["system", "df"], words="disk space usage info"),
    docker("compose_ps", "Services of a compose project.", lambda a: ["compose", "ps"], {"folder": need(S, "Folder with the compose file")}, words="compose services"),
    docker("start", "Start a stopped container.", lambda a: ["start", a["container"]], {"container": need(S, "Container")}, risk="moderate", words="start run again"),
    docker("stop", "Stop a running container.", lambda a: ["stop", a["container"]], {"container": need(S, "Container")}, risk="moderate", words="stop halt", timeout=60),
    docker("restart", "Restart a container.", lambda a: ["restart", a["container"]], {"container": need(S, "Container")}, risk="moderate", words="restart reboot", timeout=60),
    docker("pull", "Download an image.", lambda a: ["pull", a["image"]], {"image": need(S, "Image, like nginx:latest")}, risk="moderate", words="pull download image", timeout=600),
    docker("compose_up", "Start a compose project in the background.", lambda a: ["compose", "up", "-d"], {"folder": need(S, "Folder with the compose file")}, risk="moderate", words="compose up start project", timeout=300),
    docker("run", "Run a new container from an image.", lambda a: ["run", "-d", *args_of(a["options"]), a["image"], *args_of(a["command"])],
           {"image": need(S, "Image"), "options": p(S, "Extra docker options"), "command": p(S, "Command inside")}, risk="dangerous", words="run new container", timeout=120),
    docker("rm", "Delete a container.", lambda a: ["rm", *(["-f"] if a["force"] else []), a["container"]], {"container": need(S, "Container"), "force": p(B, "Even if running", False)}, risk="dangerous", words="remove delete container"),
    docker("rmi", "Delete an image.", lambda a: ["rmi", a["image"]], {"image": need(S, "Image")}, risk="dangerous", words="remove delete image"),
    docker("compose_down", "Stop and remove a compose project's containers.", lambda a: ["compose", "down"], {"folder": need(S, "Folder with the compose file")}, risk="dangerous", words="compose down stop project", timeout=120),
    docker("prune", "Delete stopped containers, unused networks and dangling images.", lambda a: ["system", "prune", "-f"], risk="dangerous", words="prune clean cleanup free space", timeout=120),
]
# compose commands run inside the project's folder
DOCKER = [Spec(s.app, s.name, s.description, s.build, s.params, s.risk, s.words, s.binary, "folder" if "folder" in s.params else "", s.timeout) for s in DOCKER]


# ---------------------------------------------------------------------------------------------------- gh


def gh(name, description, build, params=None, risk="safe", words="", timeout=60):
    return Spec("gh", name, description, lambda a: ["gh", *build(a)], {"repo": p(S, "owner/name (default: the repository in the folder)"), **(params or {})}, risk, words, "gh", "", timeout)


def _r(a):
    return ["--repo", a["repo"]] if a.get("repo") else []


GH = [
    gh("auth_status", "Whether GitHub is logged in on this computer.", lambda a: ["auth", "status"], words="login logged in auth status"),
    gh("pr_list", "Pull requests.", lambda a: ["pr", "list", "--state", a["state"], "--limit", str(int(a["limit"])), *_r(a)], {"state": p(S, "open, closed, merged or all", "open"), "limit": p(I, "How many", 15)}, words="pull requests prs list open"),
    gh("pr_view", "One pull request: description, checks, review state.", lambda a: ["pr", "view", str(a["number"]), *_r(a)], {"number": need(S, "PR number or branch")}, words="pull request view show pr"),
    gh("pr_checks", "The CI checks of a pull request.", lambda a: ["pr", "checks", str(a["number"]), *_r(a)], {"number": need(S, "PR number")}, words="checks ci build status"),
    gh("issue_list", "Issues.", lambda a: ["issue", "list", "--state", a["state"], "--limit", str(int(a["limit"])), *_r(a)], {"state": p(S, "open, closed or all", "open"), "limit": p(I, "How many", 15)}, words="issues list bugs"),
    gh("issue_view", "One issue with its comments.", lambda a: ["issue", "view", str(a["number"]), "--comments", *_r(a)], {"number": need(S, "Issue number")}, words="issue view show"),
    gh("run_list", "Recent workflow runs (CI).", lambda a: ["run", "list", "--limit", str(int(a["limit"])), *_r(a)], {"limit": p(I, "How many", 10)}, words="runs workflows actions ci latest"),
    gh("run_view", "One workflow run and its failed steps.", lambda a: ["run", "view", str(a["run"]), "--log-failed", *_r(a)], {"run": need(S, "Run id")}, words="run view failed logs"),
    gh("repo_view", "A repository's description and stats.", lambda a: ["repo", "view", *([a["repo"]] if a.get("repo") else [])], words="repo repository view about"),
    gh("api_get", "Read anything from the GitHub API (GET only).", lambda a: ["api", a["endpoint"]], {"endpoint": need(S, "Like repos/owner/name/releases")}, words="api get"),
    gh("pr_create", "Open a pull request from the current branch (visible to others: asks first).", lambda a: ["pr", "create", "--title", a["title"], "--body", a["body"], *_r(a)],
       {"title": need(S, "Title"), "body": p(S, "Description", "")}, risk="dangerous", words="create open pull request"),
    gh("pr_merge", "Merge a pull request (cannot be undone: asks first).", lambda a: ["pr", "merge", str(a["number"]), "--squash", *_r(a)], {"number": need(S, "PR number")}, risk="dangerous", words="merge pull request"),
    gh("issue_create", "Open an issue (visible to others: asks first).", lambda a: ["issue", "create", "--title", a["title"], "--body", a["body"], *_r(a)], {"title": need(S, "Title"), "body": p(S, "Description", "")}, risk="dangerous", words="create open issue"),
    gh("pr_comment", "Comment on a pull request (visible to others: asks first).", lambda a: ["pr", "comment", str(a["number"]), "--body", a["body"], *_r(a)], {"number": need(S, "PR number"), "body": need(S, "Comment")}, risk="dangerous", words="comment pull request"),
]


# -------------------------------------------------------------------------------------------- VS Code


def code(name, description, build, params=None, risk="safe", words=""):
    return Spec("code", name, description, lambda a: ["code", *build(a)], params or {}, risk, words, "code", "", 60)


CODE = [
    code("version", "VS Code's version.", lambda a: ["--version"], words="version"),
    code("list_extensions", "Installed extensions with versions.", lambda a: ["--list-extensions", "--show-versions"], words="extensions list installed plugins"),
    code("open", "Open a file or folder (at a line) in VS Code.", lambda a: [*(["--new-window"] if a["new_window"] else []), *(["--goto", f"{a['path']}:{int(a['line'])}"] if a["line"] else [a["path"]])],
         {"path": need(S, "File or folder"), "line": p(I, "Line to jump to", 0), "new_window": p(B, "In a new window", False)}, risk="moderate", words="open file folder project edit"),
    code("diff", "Compare two files side by side.", lambda a: ["--diff", a["left"], a["right"]], {"left": need(S, "First file"), "right": need(S, "Second file")}, risk="moderate", words="diff compare"),
    code("install_extension", "Install an extension (by id, like ms-python.python).", lambda a: ["--install-extension", a["id"]], {"id": need(S, "Extension id")}, risk="moderate", words="install extension plugin add"),
    code("uninstall_extension", "Remove an extension.", lambda a: ["--uninstall-extension", a["id"]], {"id": need(S, "Extension id")}, risk="dangerous", words="uninstall remove extension"),
]


# ----------------------------------------------------------------------------------------------- ollama


def ollama(name, description, build, params=None, risk="safe", words="", timeout=60):
    return Spec("ollama", name, description, lambda a: ["ollama", *build(a)], params or {}, risk, words, "ollama", "", timeout)


OLLAMA = [
    ollama("list", "Models downloaded for Ollama, with sizes.", lambda a: ["list"], words="models list downloaded installed"),
    ollama("ps", "Models loaded in memory right now.", lambda a: ["ps"], words="loaded running memory ps"),
    ollama("show", "Details of one model.", lambda a: ["show", a["model"]], {"model": need(S, "Model")}, words="show details model"),
    ollama("pull", "Download a model (large: asks first).", lambda a: ["pull", a["model"]], {"model": need(S, "Model, like qwen3.5:2b")}, risk="moderate", words="pull download model", timeout=3600),
    ollama("run", "Ask a model one question.", lambda a: ["run", a["model"], a["prompt"]], {"model": need(S, "Model"), "prompt": need(S, "Question")}, risk="moderate", words="run ask prompt", timeout=300),
    ollama("stop", "Unload a model from memory.", lambda a: ["stop", a["model"]], {"model": need(S, "Model")}, risk="low", words="stop unload free memory"),
    ollama("rm", "Delete a downloaded model.", lambda a: ["rm", a["model"]], {"model": need(S, "Model")}, risk="dangerous", words="remove delete model"),
]


# ------------------------------------------------------------------------------------------- LibreOffice


def _office():
    return shutil.which("soffice") or shutil.which("libreoffice") or "soffice"


LIBREOFFICE = [
    Spec("libreoffice", "convert", "Convert a document, spreadsheet or presentation (to pdf, docx, xlsx, csv, odt, txt, html...). The original is kept.",
         lambda a: [_office(), "--headless", "--convert-to", a["to"], "--outdir", a["outdir"] or str(Path(a["path"]).expanduser().parent), str(Path(a["path"]).expanduser())],
         {"path": need(S, "The file"), "to": p(S, "Target format", "pdf"), "outdir": p(S, "Where to put it (default: next to the original)")},
         "moderate", "convert export save as pdf word excel", "soffice", "", 180),
]


# ----------------------------------------------------------------------------------------------- npm/node


def _scripts(path: str) -> dict:
    try:
        return json.loads((Path(path).expanduser() / "package.json").read_text(encoding="utf-8")).get("scripts", {})

    except (OSError, ValueError) as error:
        raise AppError(f"There is no readable package.json in {path}") from error


NPM = [
    Spec("npm", "scripts", "The scripts a project defines in package.json.", lambda a: ["npm", "run"], {"folder": need(S, "Project folder")}, "safe", "scripts list tasks", "npm", "folder"),
    Spec("npm", "ls", "Packages a project depends on.", lambda a: ["npm", "ls", "--depth=0"], {"folder": need(S, "Project folder")}, "safe", "packages dependencies list installed", "npm", "folder", 60),
    Spec("npm", "outdated", "Dependencies with newer versions.", lambda a: ["npm", "outdated"], {"folder": need(S, "Project folder")}, "safe", "outdated updates newer", "npm", "folder", 90),
    Spec("npm", "run", "Run one of a project's scripts (runs project code: asks first).", lambda a: ["npm", "run", a["script"]], {"folder": need(S, "Project folder"), "script": need(S, "Script name")}, "dangerous", "run script build test start", "npm", "folder", 600),
    Spec("npm", "install", "Install a project's dependencies, or add one (asks first).", lambda a: ["npm", "install", *([a["package"]] if a["package"] else [])],
         {"folder": need(S, "Project folder"), "package": p(S, "Package to add (empty: install what package.json lists)")}, "dangerous", "install add dependency package", "npm", "folder", 600),
    Spec("node", "version", "Node's version.", lambda a: ["node", "--version"], {}, "safe", "version", "node"),
]


# ----------------------------------------------------------------------------------- package managers

MANAGERS = ("apt", "snap", "flatpak", "pip", "npm")


def _pkg_search(a):
    q, m = a["query"], a["manager"]

    return {"apt": ["apt-cache", "search", q], "snap": ["snap", "find", q], "flatpak": ["flatpak", "search", q], "pip": ["pip", "index", "versions", q], "npm": ["npm", "search", "--parseable", q]}[m]


def _pkg_info(a):
    n, m = a["name"], a["manager"]

    return {"apt": ["apt-cache", "show", n], "snap": ["snap", "info", n], "flatpak": ["flatpak", "info", n], "pip": ["pip", "show", n], "npm": ["npm", "view", n]}[m]


def _pkg_installed(a):
    m = a["manager"]

    return {"apt": ["apt", "list", "--installed"], "snap": ["snap", "list"], "flatpak": ["flatpak", "list"], "pip": ["pip", "list"], "npm": ["npm", "ls", "-g", "--depth=0"]}[m]


def _pkg_updates(a):
    m = a["manager"]

    return {"apt": ["apt", "list", "--upgradable"], "snap": ["snap", "refresh", "--list"], "flatpak": ["flatpak", "remote-ls", "--updates"], "pip": ["pip", "list", "--outdated"], "npm": ["npm", "outdated", "-g"]}[m]


def _pkg_install(a):
    n, m = a["name"], a["manager"]

    if m in ("apt", "snap"):
        raise AppError(f"{m} installs need administrator rights: use the system install tool, which asks you first")

    return {"flatpak": ["flatpak", "install", "--user", "-y", n], "pip": ["pip", "install", "--user", n], "npm": ["npm", "install", "-g", n]}[m]


def _manager(kind="Which package manager"):
    return p(S, f"{kind}: apt, snap, flatpak, pip or npm", "apt")


PKG_BINARY = {"apt": "apt", "snap": "snap", "flatpak": "flatpak", "pip": "pip", "npm": "npm"}


class PkgSpec(Spec):
    """A package-manager tool: the program depends on the manager asked for."""

    def run(self, **given) -> dict:
        args = self.fill(given)
        manager = str(args.get("manager", "apt")).lower()

        if manager not in MANAGERS:
            raise AppError(f"I know {', '.join(MANAGERS)}, not {manager}")

        args["manager"] = manager
        argv = self.build(args)

        if shutil.which(argv[0]) is None:
            raise AppError(f"{argv[0]} is not installed on this computer")

        return {**runner(argv, cwd=None, timeout=self.timeout), "ran": " ".join(argv[:6]), "manager": manager}


PKG = [
    PkgSpec("pkg", "search", "Search for software in a package manager.", _pkg_search, {"query": need(S, "What to look for"), "manager": _manager()}, "safe", "search find look for software package", "apt-cache", "", 60),
    PkgSpec("pkg", "info", "Details of one package.", _pkg_info, {"name": need(S, "Package"), "manager": _manager()}, "safe", "info details about package", "apt-cache", "", 60),
    PkgSpec("pkg", "installed", "What is installed through a package manager.", _pkg_installed, {"manager": _manager()}, "safe", "installed list what do i have", "apt", "", 60),
    PkgSpec("pkg", "updates", "What has a newer version available.", _pkg_updates, {"manager": _manager()}, "safe", "updates upgrades outdated newer", "apt", "", 120),
    PkgSpec("pkg", "install", "Install a package for your user (pip, npm, flatpak). Asks first.", _pkg_install, {"name": need(S, "Package"), "manager": _manager()}, "dangerous", "install add get software", "pip", "", 900),
]


# ------------------------------------------------------------------------------------------------ chrome


def browser_dirs() -> list:
    """Profile folders of the Chromium-family browsers on this computer (RIYA_BROWSER_DIR overrides, for tests)."""

    if os.environ.get("RIYA_BROWSER_DIR"):
        return [Path(os.environ["RIYA_BROWSER_DIR"])]

    home = Path.home()
    roots = [home / ".config/google-chrome", home / ".config/chromium", home / "snap/chromium/common/chromium", home / ".config/BraveSoftware/Brave-Browser",
             home / ".config/microsoft-edge", home / "Library/Application Support/Google/Chrome", home / "AppData/Local/Google/Chrome/User Data"]
    found = []

    for root in roots:
        if root.is_dir():
            found += [d for d in sorted(root.iterdir()) if d.is_dir() and (d.name == "Default" or d.name.startswith("Profile "))]

    return found


def _walk(node, out):
    if node.get("type") == "url":
        out.append({"title": node.get("name", ""), "url": node.get("url", "")})

    for child in node.get("children", []) or []:
        _walk(child, out)


def chrome_bookmarks(query: str = "", limit: int = 20) -> dict:
    found = []

    for profile in browser_dirs():
        try:
            data = json.loads((profile / "Bookmarks").read_text(encoding="utf-8"))

        except (OSError, ValueError):
            continue

        for root in data.get("roots", {}).values():
            if isinstance(root, dict):
                _walk(root, found)

    words = [w for w in re.findall(r"\w+", (query or "").lower())]
    hits = [b for b in found if all(w in (b["title"] + " " + b["url"]).lower() for w in words)]

    return {"ok": True, "count": len(hits), "bookmarks": hits[:int(limit)]}


def chrome_history(query: str = "", limit: int = 20) -> dict:
    """Recent history, read from a copy of the History database (the browser keeps the real one locked)."""

    rows = []

    for profile in browser_dirs():
        source = profile / "History"

        if not source.is_file():
            continue

        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "History"
            shutil.copy2(source, copy)

            try:
                db = sqlite3.connect(f"file:{copy}?mode=ro", uri=True)
                like = f"%{query}%"
                rows += db.execute("select title, url, last_visit_time from urls where (title like ? or url like ?) order by last_visit_time desc limit ?", (like, like, int(limit))).fetchall()
                db.close()

            except sqlite3.Error:
                continue

    rows.sort(key=lambda r: r[2], reverse=True)

    return {"ok": True, "history": [{"title": t or "", "url": u} for t, u, _when in rows[:int(limit)]]}


def chrome_downloads(limit: int = 10) -> dict:
    folder = Path.home() / "Downloads"
    files = sorted((f for f in folder.glob("*") if f.is_file()), key=lambda f: f.stat().st_mtime, reverse=True) if folder.is_dir() else []

    return {"ok": True, "downloads": [f.name for f in files[:int(limit)]]}


def chrome_profiles() -> dict:
    out = []

    for profile in browser_dirs():
        name = profile.name

        try:
            prefs = json.loads((profile / "Preferences").read_text(encoding="utf-8"))
            name = prefs.get("profile", {}).get("name", name)

        except (OSError, ValueError):
            pass

        out.append({"profile": profile.name, "name": name, "browser": profile.parent.name})

    return {"ok": True, "profiles": out}


def chrome_open(url: str, incognito: bool = False, new_window: bool = True) -> dict:
    from riya.wake.apps import A11Y_FLAG, CHROMIUM_BINARIES, spawn_detached

    binary = next((b for b in CHROMIUM_BINARIES if shutil.which(b)), None)

    if binary is None:
        raise AppError("There is no Chrome or Chromium browser on this computer")

    if not re.match(r"^(https?|file)://", url):
        url = "https://" + url

    spawn_detached([shutil.which(binary), A11Y_FLAG, *(["--incognito"] if incognito else []), *(["--new-window"] if new_window and not incognito else []), url])

    return {"ok": True, "opened": url, "browser": binary}


# ------------------------------------------------------------------------------------------- the players


def player_play(target: str, player: str = "") -> dict:
    from riya.wake.apps import spawn_detached

    choice = next((b for b in ([player] if player else ["mpv", "vlc"]) if shutil.which(b)), None)

    if choice is None:
        raise AppError("Neither mpv nor VLC is installed")

    spawn_detached([shutil.which(choice), *(["--play-and-exit"] if choice == "vlc" else []), str(Path(target).expanduser()) if not re.match(r"^\w+://", target) else target])

    return {"ok": True, "playing": target, "player": choice}


# ---------------------------------------------------------------------------------------------- the index

SPECS = [*GIT, *DOCKER, *GH, *CODE, *OLLAMA, *LIBREOFFICE, *NPM, *PKG]

# pure-Python tools (no command line): (app, name, description, handler, params, risk, words, needs a program)
NATIVE = [
    ("chrome", "bookmarks", "Search the browser's bookmarks.", chrome_bookmarks, {"query": p(S, "Words to look for"), "limit": p(I, "How many", 20)}, "low", "bookmarks saved sites favourites", ""),
    ("chrome", "history", "Search the browser's recent history.", chrome_history, {"query": p(S, "Words to look for"), "limit": p(I, "How many", 20)}, "low", "history visited recent pages", ""),
    ("chrome", "downloads", "The newest files in Downloads.", chrome_downloads, {"limit": p(I, "How many", 10)}, "safe", "downloads downloaded files", ""),
    ("chrome", "profiles", "The browser's profiles (people).", chrome_profiles, {}, "safe", "profiles people accounts", ""),
    ("chrome", "open", "Open a page in a new browser window (or a private one).", chrome_open, {"url": need(S, "Address"), "incognito": p(B, "Private window", False), "new_window": p(B, "New window", True)}, "moderate", "open go to website page incognito private", ""),
    ("player", "play", "Play a file or stream in mpv or VLC.", player_play, {"target": need(S, "File or URL"), "player": p(S, "mpv or vlc (default: whichever is installed)")}, "moderate", "play video music movie song", ""),
]

APP_ALIASES = {"vs code": "code", "vscode": "code", "visual studio code": "code", "chrome": "chrome", "google chrome": "chrome", "chromium": "chrome", "browser": "chrome",
               "github": "gh", "github cli": "gh", "libre office": "libreoffice", "office": "libreoffice", "writer": "libreoffice", "calc": "libreoffice",
               "packages": "pkg", "package manager": "pkg", "apt": "pkg", "snap": "pkg", "flatpak": "pkg", "pip": "pkg", "software": "pkg",
               "node": "npm", "nodejs": "npm", "node js": "npm", "mpv": "player", "vlc": "player", "video player": "player",
               "docker compose": "docker", "containers": "docker"}

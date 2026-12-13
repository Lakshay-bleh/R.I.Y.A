# App tools

RIYA writes to people through the chat apps already on the computer, by driving the real window and checking the screen at every step.

## Messaging (v1.19)

Say: "send hello to Shikhar on WhatsApp", "message Shikhar I will be late", "send a message to Shikhar saying call me", "tell Shikhar on Telegram that dinner is ready", "text priya on Slack that the build is green".

What happens:

1. RIYA opens the app. An installed app is used when there is one; a browser "app shortcut" is not (it often does not start), so WhatsApp Web opens in a new browser window instead. A window that is already open is reused.
2. It checks the app is logged in. If not: "WhatsApp is not logged in on this computer. Log in once (scan the code with your phone), then ask me again."
3. It searches the name, opens the first match and reads the chat's real name from the screen. If that name does not contain every word you said, it stops and sends nothing.
4. It types the message (one line; line breaks would send early). If the box already holds a draft, it takes back only what it typed and tells you.
5. It asks: "Send "..." to <chat> on WhatsApp? Say approve to send." Say approve (or tap it); deny and it deletes the typed text.
6. Before pressing Enter it reads the screen again: same chat, same text waiting. After Enter it reads the conversation to confirm the message appeared.

In "work on your own" mode step 5 is skipped only when the chat's name matched word for word and no other chat matched. Everything else still asks.

Tools for the planner: `message.prepare` (types, never sends), `message.send` (asks first), `message.discard`.

Best effort: Telegram Web and Slack use the same steps with their own search shortcut; WhatsApp is the one tested end to end. A page the browser exposes through its accessibility tree is read from the tree (fast, silent); otherwise RIYA reads strips of the screen with OCR.

## Deep tools for the programs you use (v1.22)

RIYA has hand-made tools for the programs people use all day, using their command lines (exact, and they work with the window closed). A pack is offered only when its program is installed.

| Say | Tools |
| --- | --- |
| "what can you do in git" (or docker, gh, vs code, chrome, ollama, libreoffice, npm, packages) | `app.help` lists what RIYA can do there |
| "git status", "show what changed in git" | `git.status`, `log`, `diff`, `show`, `branches`, `remotes`, `blame`, `fetch`; `add`, `commit`, `checkout`, `pull`, `stash`, `clone`; `push`, `reset_hard` (ask first) |
| "in docker show running containers" | `docker.ps`, `images`, `logs`, `stats`, `inspect`, `compose_ps`; `start`, `stop`, `restart`, `pull`, `compose_up`; `run`, `rm`, `rmi`, `prune`, `compose_down` (ask first) |
| "in gh list pull requests" | `gh.pr_list`, `pr_view`, `pr_checks`, `issue_list`, `issue_view`, `run_list`, `run_view`, `repo_view`, `api_get`; `pr_create`, `pr_merge`, `issue_create`, `pr_comment` (ask first) |
| "in vs code ..." | `code.open` (at a line), `diff`, `list_extensions`, `install_extension`, `uninstall_extension` |
| "in chrome show my bookmarks" | `chrome.bookmarks`, `history`, `downloads`, `profiles`, `open` (new or private window), read straight from the browser's files |
| "in packages search htop" | `pkg.search`, `info`, `installed`, `updates` across apt, snap, flatpak, pip, npm; `pkg.install` (pip, npm, flatpak for you; asks first) |
| "in ollama list models" | `ollama.list`, `ps`, `show`, `stop`, `pull`, `run`, `rm` |
| "convert this to pdf" | `libreoffice.convert` (docx, xlsx, pptx, csv, odt, pdf, ...) |
| npm / node / mpv / vlc | `npm.scripts`, `ls`, `outdated`, `run`, `install`; `node.version`; `player.play` |

For any other program: `app.help` reads its `--help` command list, `app.cli_read` runs only looking commands (`--version`, `list`, `status`, `show`...) and refuses anything that could change something, `app.cli_run` runs anything (no shell) after you approve, and `app.gui` opens a window app and reads its screen so the screen tools can go on from there. Existing groups are reused, not duplicated: `ssh.*`, `media.*` (ffmpeg), `doc.*`, `os.media_control`, `app.launch`.

Reads run by voice at once. Changes and anything outward (push, merge, delete, install) always go to the planner and always ask first. Changes to a repository need the folder named: RIYA never commits to "whichever repository you used last".

## New software gets tools automatically (v1.24)

RIYA keeps a list of what is installed and every few minutes (after a cheap check of the install folders, so a quiet computer costs nothing) looks for what is new. When you install something, it builds a tool pack for it and tells you: "I learned 8 tools for ripgrep. The 3 that change things will ask you first." (a notification, and a line in the voice log).

What counts as new software: packages you installed by hand (not libraries they pulled in), snaps, flatpak apps, programs that appeared in your own bin folders (`pip --user`, `npm -g`, cargo, go, `~/.local/bin`, `/usr/local/bin`), and new entries in the app menu (AppImages, browser app shortcuts).

What the pack is:

- A program that already has a hand-made pack (git, docker, gh, ...) gets that pack, at once.
- Any other command-line program gets one generated from its own `--help`: a tool for each command it lists, plus `help`, `version`, `read` (only looking commands) and `run` (anything: asks first). Only plainly read-only commands (list, status, show, info, is-active...) run without asking; every other command is marked dangerous and always asks, the same as the hand-made packs.
- A window-only app gets `open` (opens it and reads the screen) and `read`; the screen tools go on from there.
- Learning only ever runs `--help` and `--version` on the new program, with no shell and a time limit. Packs live in `~/.riya/apps/learned.json`; when the program is uninstalled, its pack is forgotten. A learned name never replaces a built-in tool.
- The very first look only records what is installed (it never builds hundreds of packs at once).

Say: "learn my new apps" (or "learn new software"), "learn <program>", "learn everything" (everything you installed by hand, capped). Or in a terminal: `riya tools learn` (what is new), `riya tools learn <name>`, `riya tools learn --all`, `riya tools learned`, `riya tools forget <name>`. The tools are `app.learn` and `app.forget`.

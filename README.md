# RIYA : Reliable Intelligent Yielding Agent

Cross-platform AI assistant that runs your computer: give it a goal by typing
or by voice, and it plans, acts, checks the result and tells you what it did.
Windows 10/11 first, plus Linux and macOS.

Where this is going: [ROADMAP.md](ROADMAP.md).

## Say "Riya" and it opens

With the daemon running (`riya autostart on` starts it at login), RIYA listens for its name, entirely on this computer.

- **Try it:** say "Riya", pause, then ask, or say it in one breath: "Riya, set the volume to 30", "Riya, open YouTube and play lofi music", "Riya, what's my battery", "Riya, what's the weather in Delhi". A chime plays, a small window appears at the bottom of the screen showing what it heard, the answer, and it speaks back. Say another request within about 8 seconds without "Riya". Esc, or clicking elsewhere, closes it.
- **Type instead:** press **Super+R** (set it up once with `riya popup --install-hotkey`; change it with `--hotkey "<Control><Alt>r"`). The popup opens with a text box. You can type at any time to ask something or to correct what it heard.
- **Quick things are instant.** Volume, brightness, mute, battery, time, lock, screenshot, Wi-Fi and Bluetooth, media keys, opening websites and everyday apps, searches, YouTube and weather answer straight away. Anything else goes to the AI agent (a small local model, so it stays quick).
- **It looks things up.** Fresh or factual questions ("who won yesterday", "price of bitcoin", "latest news about ...", "search for ...") are searched on the web and answered in a sentence or two, with the sites shown in the popup ("From: wikipedia.org, bbc.com"). Answers appear word by word and are spoken a sentence at a time. Offline mode turns the internet off.
- **It remembers you.** "Remember that my favourite colour is blue", "my name is ...", "I like ..."; then "what is my favourite colour". "What do you know about me" lists it all and "forget ..." removes it.
- **Long tasks keep going.** After 60 seconds Riya says it is still working, carries on in the background and tells you when it is done.
- **Any language.** Speak or type in Hindi (or any language) and it answers in that language. `riya setup languages hi ta` fetches the speech model and voices (sizes shown first).
- **It never acts on a guess.** Short or uncertain speech gets "Sorry, say that again?". Anything that changes something is shown as "I heard: ..." for a moment before it runs; Esc or a typed correction stops it. Anything risky shows Approve and Reject buttons (or say yes or no).
- **Privacy.** The wake word runs fully offline and nothing is saved: sound lives in memory for one request and is dropped. `riya wake pause` closes the microphone completely (`riya wake resume` reopens it). `riya wake status` shows what it is doing and `riya wake sensitivity 0.7` makes it quicker to wake (0 strict, 1 eager).
- **Debugging a turn:** `~/.riya/voice.log` has one line per request (what it heard, how sure it was, which path ran, how long it took). Never audio.
- **Set up once:** `riya setup voice` (downloads the small speech models) and `pip install "riya[voice]"`.

Honest limits: the wake word is a small keyword spotter, so it can miss in a very noisy room or when you speak far from the microphone; raise the sensitivity if it does. On Linux the popup uses GTK 3 through XWayland (that is what lets it sit at the bottom and stay on top under Wayland); on Windows and macOS it uses Tk. On Android a browser tab cannot listen in the background, so "Riya" always-on there needs a native app, which is the next step; the phone app listens as soon as you open it.

## Use RIYA from your phone

1. On the computer: `riya autostart on` (once), then `riya phone`. It shows a QR code, a web address and a 6-digit code.
2. On the phone (same Wi-Fi): scan the QR code with the camera, or open the address and type the code.
3. The first visit shows a certificate warning, because the certificate is made by your own computer. Tap Advanced, then continue. This is expected and only happens on your home network.
4. Tap the browser menu and choose Add to Home screen. RIYA is now an app icon.
5. Chat by typing, or hold the big button and speak. The computer understands you locally and RIYA answers in text and in the phone's voice.

Approvals, undo, automations and quick actions (volume, lock, battery, a live screenshot of the computer) are in the tabs at the bottom. `riya phone list` shows paired phones and `riya phone revoke <id>` removes one instantly. `riya phone off` turns the phone app off.

Away from home: `riya phone --anywhere` (off unless you ask; uses Tailscale if you have it, otherwise a Cloudflare tunnel after asking before it downloads anything; pairing is still required). Running RIYA on the phone itself with Termux: [docs/Phone.md](docs/Phone.md).

## Connect everything (v1.2)

RIYA connects to hundreds of services: key or token
login first (OAuth later), full read and write tools for every function, every
service also reachable as MCP tools, a vault for the keys, approvals with
history and undo, automations, and devices that control each other. All of it
works with a fully local brain; only the connectors themselves talk to their
services. The complete list is in [docs/Connectors.md](docs/Connectors.md).

**MCP servers** (68 in the catalogue)

```bash
riya connect mcp catalog database          # search
riya connect mcp install filesystem --arg path=~/Documents
riya connect mcp install github            # asks for the token, keeps it in the vault
riya connect mcp status                    # health; `restart <name>` if one is stuck
```

Installed servers start with `riya daemon`, are health-checked and restarted
automatically, and their tools appear to the agent like any other.

**Service connectors** (213 specs, 1,100+ operations)

```bash
riya connect providers payments            # browse
riya connect add stripe --token sk_live_...        # or leave --token off to be asked (hidden)
riya connect add zendesk --set subdomain=acme --token ...
riya connect test stripe                   # a real read with the stored key
riya connect openapi https://petstore3.swagger.io/api/v3/openapi.json --name petstore
riya do "list my open GitHub issues and close the duplicate one"
```

Every operation becomes a tool (`stripe.customers_list`, `github.issues_update`...)
with list, get, create, update and delete where the service has them. Add your own
spec as JSON/YAML in `~/.riya/providers/` or import an OpenAPI document.

**Vault.** `riya secrets list|set|rotate|remove`. Keys live in the OS keyring, or an
encrypted file (set `RIYA_VAULT_PASSPHRASE` to protect it with a passphrase instead
of a key file). Values are never printed and are scrubbed from logs.

**Approvals and undo.** Reads just run. A write shows what will change
(`name: 'old' -> 'new'`), asks, and is recorded: `riya changes`, then `riya changes
undo <id>` puts the old values back (creations are deleted, deletions recreated).
When nobody can be asked (the daemon, an automation, an MCP client, another device)
the action waits as a hold: `riya approvals`, `riya approvals approve <id>`, say
"approve" to the voice loop, or use the web UI.

**Automations.** Run a goal or a fixed chain on a trigger:

```bash
riya auto add tidy --trigger every:60 --goal "clean up my downloads folder"
riya auto add invoices --trigger "file:~/Downloads::*.pdf" --goal "file {event.file} in the right folder"
riya auto add new-issues --trigger "poll:github.issues_list@number" --goal "summarise issue {event.key}"
riya auto add up --trigger site:https://example.com --goal "tell me the site is {event.status}" --speak
riya auto add deploy --trigger webhook --chain '[{"tool":"vercel.deployments_list","arguments":{}}]'
```

**Devices.** On one machine `riya devices code`, on the other `riya devices add <host>
--port N --code C`. Then `riya devices run laptop "back up my notes"` or `riya devices
tool laptop os.battery`. Requests are signed; dangerous ones wait for approval on the
target. Phones: `riya devices phone` (KDE Connect or ADB).

**RIYA as an MCP server.** In Claude Desktop/Code add the command `riya mcp serve`
(or `riya mcp serve --http`). Everything RIYA can do is then available there; anything
dangerous is held for your approval on this computer.

**Web UI.** `riya daemon` then `riya ui`: Connections, Approvals, Changes, Automations,
Devices and Chat on `127.0.0.1`.

## Runs fully offline

RIYA needs no cloud and no API key. Everything below works with the network
cable pulled once the models are downloaded.

```bash
riya setup local          # finds/installs Ollama, shows sizes, asks, pulls models that fit your PC
riya setup voice          # tiny speech recogniser, wake-word model and a Piper voice (after: pip install "riya[voice]")
riya models               # what is installed, what is missing
RIYA_OFFLINE=1 riya do "what is my battery and volume"
```

- **Local first.** RIYA uses a running Ollama model, then a local GGUF through
  llama.cpp. Cloud models are off unless you run `config ai.cloud on` (or pass
  `--cloud`). Having an API key in your environment does not switch them on.
- **Offline mode.** `RIYA_OFFLINE=1`, `config offline on` or `--offline`
  blocks every outbound connection from RIYA (models, downloads, libraries).
  Tools you explicitly ask to use the network (for example `network.get`) are
  the only exception.
- **Hardware-matched models.** About 4 GB of VRAM gets `qwen3.5:4b`; small
  machines get `2b`; machines with 8 GB of VRAM or 24 GB of RAM also get an `8b`
  planner that handles planning and checking while the small model does the
  routine steps. Plus `moondream` (vision) and `nomic-embed-text`.
- **Small models, reliable tools.** Replies are generated under a JSON schema
  so a 2B-4B model can only produce valid tool calls; only the dozen most
  relevant tools are shown for each goal; a repair step fixes the odd bad reply;
  and a self-check by the local model catches "I said done but it is not".
- **Your files.** `riya index ~/Documents` then `riya ask "when is the launch?"`
  answers from your own files and names the file. Uses local embeddings, or
  TF-IDF if Ollama is not running.
- **Eyes.** `os.screen_describe`, `os.find_on_screen` and `os.click_on_screen`
  use the local vision model on a screenshot (the click asks first).
- **Skills.** After a good run: `riya skill save tidy`. Later: `riya skill run tidy`.
  If something changed and a step fails, the agent repairs the routine and keeps
  the fix.
- **Voice offline.** Wake word, speech recognition and speech output all run
  locally (`riya voice`, `riya speak --out hello.wav "hello"`).

Honest limits: small local models are slower and less clever than cloud models
(expect tens of seconds per step on a laptop GPU), they can misjudge a screen,
moondream finds buttons only roughly, and the wake word is a keyword spotter
that may hear "Riya" as "Rhea" or miss it in a noisy room (RIYA accepts both).

## What RIYA can do now (v1.0)

| You say | What happens |
| --- | --- |
| `riya do "turn the volume to 30 and switch to dark mode"` | The agent plans, calls tools, verifies, summarises. |
| `riya voice` then "Riya, what's my battery?" | Hands-free: wake word, speech to text, agent, spoken reply. |
| `riya connect mcp add files npx -y @modelcontextprotocol/server-filesystem .   # options like --env K=V go before the name:\\Users\\me` | Every tool of that MCP server becomes a RIYA tool. |
| `riya daemon` + `riya schedule add tidy --every 60 "clean up Downloads"` | Runs in the background and works on a schedule. |
| `riya autostart on` | Starts the daemon at login. |

It can change the operating system for you: volume, brightness, Wi-Fi,
Bluetooth, power (lock, sleep, hibernate, restart, shut down), dark/light
theme, wallpaper, windows (list, focus, move, minimize, close), startup apps,
services, environment variables, the Windows registry, GNOME settings,
packages (winget, apt, dnf, brew), clipboard, notifications, screenshots,
keyboard and mouse, scheduled tasks, network info, battery and processes.
Anything not covered goes through `os.run` (PowerShell, cmd or bash), which is
always shown to you and confirmed first.

### Install

```bash
pip install riya            # core
pip install "riya[voice]"   # + hands-free voice (offline speech recognition, TTS)
pip install "riya[connect]" # + MQTT, serial devices, OS keyring
pip install "riya[all]"
```

### Windows quick start

```powershell
py -m venv .venv
.venv\Scripts\pip install "riya[voice]"
$env:ANTHROPIC_API_KEY = "sk-ant-..."      # or OPENAI_API_KEY, GROQ_API_KEY, GEMINI_API_KEY ...
.venv\Scripts\riya brain                  # shows which model RIYA will use
.venv\Scripts\riya do "what is my battery and volume"
.venv\Scripts\riya speak "Hello, I am Riya"
.venv\Scripts\riya voice
.venv\Scripts\riya autostart on           # start the daemon whenever you log in
```

To keep a key out of your shell history use `riya brain key anthropic`; it
asks with a hidden prompt and stores the key in the Windows Credential Manager
(or a user-only file if `keyring` is not installed).

### Choosing the brain

RIYA runs locally by default: a running [Ollama](https://ollama.com) model, then a
local GGUF model. Cloud models are optional and only used after `config ai.cloud on`
(or `--cloud`); then RIYA picks the first provider with a key it can find.

| Provider | Key variable | Default model |
| --- | --- | --- |
| Anthropic | `ANTHROPIC_API_KEY` | `claude-sonnet-5-5` (fast tier `claude-haiku-5-5`) |
| OpenAI | `OPENAI_API_KEY` | `gpt-4o-mini` |
| Groq | `GROQ_API_KEY` | `llama-3.3-70b-versatile` |
| OpenRouter | `OPENROUTER_API_KEY` | `openrouter/auto` |
| Gemini | `GEMINI_API_KEY` or `GOOGLE_API_KEY` | `gemini-2.5-flash` |
| Ollama | none (`http://localhost:11434/v1`) | first installed chat model |
| Any OpenAI-compatible server | `RIYA_AI_API_KEY` + `RIYA_AI_BASE_URL` | set `RIYA_AI_MODEL` |

Force a choice with `RIYA_AI_PROVIDER` / `RIYA_AI_MODEL` or the `ai_provider`,
`ai_model` and `ai_base_url` settings (`config ai_provider groq`). API keys are
never stored in `config.json`.

### Voice setup

```bash
pip install "riya[voice]"
riya voice                       # say "Riya, ..."
riya voice --wake jarvis         # a different wake word (or: config wake_word jarvis)
riya voice --ptt ctrl+alt+space  # push-to-talk instead of a wake word
```

Speech recognition uses faster-whisper (offline) if installed, else Vosk
(offline; set `RIYA_VOSK_MODEL` to a downloaded model folder), else the
`speech_recognition` library (online). Speech output uses pyttsx3 (Windows
SAPI, macOS NSSpeech, Linux espeak) and `edge-tts` if you set
`config tts_engine edge`. Without the extras RIYA still starts and tells you
what to install; `riya speak "..."` already works through the built-in voice
of your OS.

### Connecting things

```bash
riya connect mcp add files npx -y @modelcontextprotocol/server-filesystem .   # options like --env K=V go before the name
riya connect mcp add remote https://example.com/mcp --token-env REMOTE_MCP_TOKEN
riya connect http add github https://api.github.com --auth-header Authorization --token "Bearer ghp_..."
riya connect homeassistant add home http://homeassistant.local:8123 --token <long-lived-token>
riya connect mqtt add bus broker.local --user me          # asks for the password
riya connect serial add arduino COM3 --baud 115200
riya connect list
riya connect test files
riya connect remove files
```

Tools appear as `mcp.<name>.<tool>`, `rest.<name>.get/request`,
`ha.<name>.states/call_service`, `mqtt.<name>.publish/read`,
`serial.<name>.send/read`. Tokens and passwords go to the OS keyring (or a
0600 file) and never into `connections.json`. The REST connector refuses paths
that leave its base URL. Home Assistant locks, alarms, covers and scripts use a
separate tool that always asks first.

### The daemon

`riya daemon` keeps RIYA running with a local API on `127.0.0.1` (random port,
random token in `~/.riya/daemon.json`; other machines and web pages cannot
reach it). `riya do` and `riya voice` use it automatically when it is running.
`riya schedule add NAME --every MINUTES GOAL` or `--cron "m h d M w"` runs goals
on a timer; unattended runs cannot confirm dangerous actions, so they decline
them unless you add `--autonomous`. `riya autostart on|off` registers it at
login (Windows Startup folder, systemd `--user`, LaunchAgent).

### Safety

- Reading and small reversible changes (volume, theme, ...) just run.
- Dangerous actions (power, `os.run`, registry writes, package installs and
  removals, services, closing windows, keyboard and mouse control, scheduled
  tasks, MCP tools that are not read-only) are shown and need a yes first,
  by keyboard or by voice.
- Autonomous mode (`riya do --autonomous`, `config autonomous true` or
  `RIYA_AUTONOMOUS=1`) skips those questions. Even then a never-allowed list
  is refused: wiping or formatting disks, `rm -rf /`, `mkfs`, `diskpart clean`,
  `diskutil erase`, and similar.
- Every step is written to `~/.riya/audit.jsonl` (`riya audit`), with
  passwords and keys redacted.

## Download a prebuilt binary

Every push to `main` builds a standalone executable for Windows, Linux and macOS.
No Python install is needed to run it.

1. Open the **Actions** tab on GitHub.
2. Click the most recent green **Build & Release RIYA** run.
3. Scroll to the **Artifacts** box at the bottom and download the file for your OS.

GitHub always serves artifacts as a `.zip`, so unzip it first.

| OS | Artifact | Run it |
| --- | --- | --- |
| Windows | `riya-windows.exe` | double-click, or `.\riya-windows.exe` |
| Linux | `riya-linux` | `chmod +x riya-linux && ./riya-linux` |
| macOS | `riya-macos` | `chmod +x riya-macos && ./riya-macos` |

Tagged releases (`git tag v0.3.2 && git push --tags`) additionally attach these
binaries to a GitHub Release.

> On macOS the binary is unsigned, so Gatekeeper will block the first launch.
> Allow it under *System Settings → Privacy & Security*, or run
> `xattr -d com.apple.quarantine riya-macos`.

## Development setup

One command creates the virtualenv and installs everything.

**Linux / macOS**

```bash
./setup.sh
```

**Windows (PowerShell)**

```powershell
.\setup.ps1
```

Then start it:

```bash
.venv/bin/riya          # Linux / macOS
.venv\Scripts\riya.exe  # Windows
```

Pass `--build` (`-Build` on PowerShell) to also produce the standalone binary in `dist/`.

> Never commit `.venv/`. A virtualenv contains absolute paths and OS-specific
> layouts (`bin/` on Linux, `Scripts/` on Windows), so a committed one is
> broken for everyone else. It is in `.gitignore` for this reason.

## Dependencies

`requirements.txt` holds the runtime dependencies and is the single source of
truth — `pyproject.toml` reads it, so adding a dependency in one place is enough.
Optional features (voice, MQTT, serial, keyring) are extras in `pyproject.toml`:
`riya[voice]`, `riya[connect]`, `riya[all]`.
`requirements-dev.txt` adds the build and test tooling.

## Workspaces

A workspace is a project. It has a root directory, a standard layout, its own
configuration, its own environment variables, and its own package environment.
Settings inside a workspace override your global ones while it is open.

```bash
workspace create api ~/projects/api   # new project
workspace init existing-project       # adopt a directory you already have
workspace open api
workspace current
workspace close
```

A new workspace gets this layout:

```
api/
  .riya-workspace.json   marks the root
  .riya/
    config.json          workspace-local configuration
    environment.json     workspace-local environment variables
    packages/            workspace-local package environment
  src/
  tests/
  data/
```

### Per-workspace settings

```bash
workspace config                    # show all
workspace config editor vim         # set
workspace config editor             # get

workspace env                       # show all
workspace env API_URL http://local  # set
workspace env unset API_URL
workspace env reset
```

`config` values take priority over your global config while the workspace is
open. `env` variables belong to the project, not to you, so they travel with
the directory.

### Per-workspace packages

```bash
workspace packages init       # create this project's package environment
workspace packages activate
workspace packages status
workspace packages deactivate
```

### All commands

| Command | Does |
| --- | --- |
| `workspace create <name> <path>` | Create a new workspace |
| `workspace init <name> [path]` | Turn an existing directory into one |
| `workspace open <name>` | Open a workspace |
| `workspace close` | Close the open workspace |
| `workspace current` | Show the open workspace |
| `workspace list` | List all workspaces |
| `workspace info <name>` | Show details |
| `workspace delete <name> [--files]` | Delete it (keeps files unless `--files`) |

RIYA remembers where you were inside each workspace, and `cd` will not take you
outside the one that is open.

## How the subsystems fit together

Three separate things, deliberately kept apart:

| Subsystem | Owns | Does not own |
| --- | --- | --- |
| `riya.workspace` | Projects, their layout, local config/env | Package management |
| `riya.packages` | Package environments, registry, locking | Projects |
| `riya.plugins` | The plugin system and bundled plugins | Either of the above |

A workspace *binds* to a package environment owned by `riya.packages` rather
than implementing its own, and neither depends on the plugin system. Workspace
used to live in `plugins/examples/`, which meant core code depended on a plugin
a user could uninstall — it is now a first-class subsystem.

## Making your own plugin (no coding)

Type `plugin-new` inside RIYA and answer the questions. That's the whole thing —
no Python, no files to edit, no restart.

```
RIYA > plugin-new

Plugin name: quicknotes
What does this plugin do [quicknotes commands.]: Quick notes

Command name (what you will type in RIYA): qnote
Short description [Run qnote.]: Save a quick note
Usage line [qnote]: qnote

  What should this step do?
    1. say   - Print a message
    2. run   - Run a program and show its output
    3. open  - Open a URL or file
    4. ask   - Ask the user a question and reuse the answer
  Choose [1]: 4
  Question to ask the user: What should I note down?
  Remember the answer as (a short name, used later as {name}): text

Add another step to this command? (y/N): y
  Choose [1]: 1
  Text to print: Noted: {text}

Add another step to this command? (y/N): n
Add another command? (y/N): n
Save this plugin? (Y/n): y
```

Your command works immediately:

```
RIYA > qnote
What should I note down? buy milk
Noted: buy milk
```

### Placeholders

Use these anywhere in a step's text:

| Placeholder | Means |
| --- | --- |
| `{1}`, `{2}`, … | the first, second, … word typed after the command |
| `{*}` | everything typed after the command |
| `{name}` | an answer saved earlier by an `ask` step |

### Managing what you built

| Command | Does |
| --- | --- |
| `plugin-new [name]` | build a plugin by answering questions |
| `plugin-add-command <plugin>` | add another command to it |
| `plugin-show <plugin>` | show what it does |
| `plugin-list` | list every plugin |
| `plugin-remove <plugin>` | delete it |

Plugins live in `~/.riya/plugins/<name>/plugin.json`. That file is plain data,
so you can edit or share it, but you never have to open it.

`run` steps execute the program directly rather than through a shell, so text
you type is passed as a literal argument and cannot be turned into extra
commands.

## Tests

```bash
.venv/bin/pytest tests -q
```

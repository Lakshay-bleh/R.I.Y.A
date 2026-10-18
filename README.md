# RIYA : Reliable Intelligent Yielding Agent

Cross-platform AI Command Line Assistant.

Where this is going: [docs/ROADMAP.md](docs/ROADMAP.md).

## Jarvis mode

RIYA can act as an autonomous assistant for your computer and home, running
entirely on your own machine with local models. No cloud, no API key.

```bash
ollama pull qwen3:8b             # or LM Studio, llama.cpp, vLLM, Jan, or .gguf files
riya jarvis models               # what it found and which model does what
riya jarvis                      # talk to it (typed)
riya jarvis --voice              # hands-free: say "Riya, ..."
riya ask "what is eating my memory?"
```

It sees the screen, drives Chrome and YouTube, uses the mouse and keyboard,
runs commands, controls smart-home devices and the other tech in the room (TVs,
Chromecast, Bluetooth, Android, MQTT, cameras...), manages its own models, can
teach itself new skills, remembers things, and acts on its own when something
happens. Anything dangerous asks first. See [docs/Jarvis.md](docs/Jarvis.md).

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

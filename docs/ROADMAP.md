# RIYA Roadmap

From a cross-platform shell to something that runs your laptop, then hardware,
then arguably an OS.

This is a plan, not a promise. Phases are ordered by dependency: each one exists
because the next one is unsafe or impossible without it.

---

## Status at v1.0.0

The roadmap below was written at v0.4.1 and is kept as the plan of record.
v1.0.0 delivers the core of Phases 2, 3, 4, 5 and 9 as one release:

| Phase | Status |
| --- | --- |
| 2 AI layer | Done: cloud and local backends, native tool calling, auto-pick |
| 3 Permissions and audit | Done for agent actions: SafetyPolicy approvals, never-allowed list, audit log |
| 4 Laptop control | Done: `os.*` tools for Windows, Linux, macOS, keyboard/mouse gated |
| 5 Always-on | Done: `riya daemon`, local API, scheduler, autostart |
| 9 Autonomy | First version: `riya do`, plan/act/verify loop, voice, memory of outcomes |
| 6 Plugin ecosystem | MCP client, REST, Home Assistant, MQTT, serial connectors added; plugin marketplace still open |
| 1 Shell core | Pipes and job control still open |
| 7 Hardware, 8 Own OS | Not started (serial devices are the first step for 7) |

Not done in 1.0: Bluetooth connect on Windows (the OS has no command; pair once
in Settings), macOS Wi-Fi scan on recent macOS (falls back to known networks),
wake-word detection uses speech recognition on each phrase rather than a
dedicated keyword engine, and the Windows backends were written to the
documented APIs and covered by mocked tests; they need more time on real PCs.

v1.1 made RIYA fully local (no cloud needed). v1.2 adds the connector layer: an MCP
catalogue, 200+ provider specs with full CRUD, OpenAPI import, a vault, approvals
with undo, automations, device pairing, RIYA as an MCP server and a local web UI.
Not done: OAuth login (key/token only for now), AWS request signing (use the aws CLI
or boto3), Tuya/OVH style signed APIs, device traffic is signed but not encrypted
(keep it on a trusted LAN or a VPN), and most provider specs are unverified against
the live API beyond a mocked CRUD round trip.

## Where we were at v0.4.1

About 11,000 lines of Python, 71 tests, Windows/Linux/macOS binaries.

**Shell core**
- Lexer -> tokens -> AST -> executor (`core/lexer.py`, `core/parser.py`, `core/ast.py`, `core/executor.py`)
- Operators: `;` `&&` `||` `>` `>>` `<` `( )` `&`
- Command registry, aliases, tab completion, persistent history
- Config, environment variables, session variables

**Plugin system**
- `Plugin` ABC + `PluginContext` + `Command` (`plugins/api.py`)
- Install / enable / disable / update / uninstall with a JSON registry
- Dependency declaration and cycle detection
- 18 bundled plugins (git, docker, http, json, network, process, archive,
  weather, calculator, workspace, notes, package-manager, system-info, ...)
- **No-code plugins**: `plugin-new` builds a plugin by asking questions and
  writing `plugin.json`. No Python, no restart.

**Distribution**
- One-file binaries per OS, uploaded as CI artifacts on every push
- `--selftest` verifies the plugin system survived packaging

### What is honestly missing

| Gap | Why it matters |
| --- | --- |
| `\|` parses but does not execute | The shell core has a hole in it |
| No AI layer at all | The README calls it an "AI Command Line Assistant" |
| No permission model | Every command runs with your full user rights |
| No daemon | It only exists while a terminal is open |
| No audit log | Nothing records what it did |
| Background jobs are fire-and-forget threads | No list, no kill, no output capture |

---

## Three ordering calls I'd argue for

These are the decisions that matter most. Everything else is detail.

### 1. Safety before capability

The instinct is to go straight for laptop control — `pyautogui` and `playwright`
are already in `requirements.txt`. Resist it for one phase.

Right now every command runs as you, with your full rights, and nothing is
recorded. Add an LLM that generates commands on top of that and the first
confidently-wrong output deletes something you cared about. The failure isn't
hypothetical: it's the normal case, and it happens on your own machine with no
undo.

**Build the capability model first (Phase 3), then give it hands (Phase 4).**
This costs you one phase and buys you the ability to move fast afterwards
without being afraid of your own tool.

### 2. Your command registry is already a tool schema

This is the highest-leverage thing in the codebase and it's already built.

```python
Command(name, description, usage, handler)
```

That is almost exactly the shape of a tool definition for an LLM. `name` ->
tool name, `description` -> what it does, `usage` -> the argument spec,
`handler` -> what runs. You have 42 of them registered and a plugin system that
adds more at runtime.

So the AI layer is not a rewrite. It's a translation layer over a registry you
already have, and every plugin anyone writes becomes a new capability for the
model for free. Wire this up early (Phase 2) — it changes what the project *is*,
and it costs less than another ten plugins.

### 3. Don't write a kernel

Covered in Phase 8. Short version: "my own OS" is achievable as a Linux image
where RIYA is the shell and service layer. Writing a kernel is a different
project that would consume years and deliver less than the distro path. Details
and the honest tradeoff are below.

---

## Phase 1 — Finish the shell core

**Goal:** no holes in the foundation before building on it.

- **Implement pipe execution.** `execute_pipe` in `core/executor.py:212` parses
  `|` and then prints "not implemented". Handlers currently `print()` and return `None`;
  piping needs them to produce a value or write to a stream. Decide the
  contract now — probably: handlers return text, executor handles the plumbing —
  because every plugin written after this depends on it.
- **Job control.** `execute_background` spawns a daemon thread and forgets it.
  Add `jobs`, `fg`, `kill`, captured output, exit statuses.
- **A real error model.** Replace bare `except Exception: print(f"Error: {e}")`
  with typed errors (`CommandError`, `PluginError`, `PermissionDenied`) so
  callers can distinguish "bad input" from "plugin crashed".
- **Structured logging** to `~/.riya/logs/`. You cannot debug an autonomous
  agent from stdout.

**Done when:** `cat file | grep x | wc -l` works, a long job can be listed and
killed, and every run leaves a log.

---

## Phase 2 — The AI layer

**Goal:** natural language in, your existing commands out.

- **Registry -> tool schema.** Generate tool definitions from `command_info` +
  `help_data`. This already exists as data since the help fix.
- **Intent routing.** User types something that isn't a command; send it to the
  model with the tool list; get back a tool call; execute it through the same
  executor path as a typed command. Same permission checks, same logging.
- **Model choice.** Use the Claude Messages API with tool use. A small fast
  model (`claude-haiku-4-5-20251001`) handles routing cheaply; escalate to
  `claude-sonnet-5` for multi-step planning. Keep the model behind an interface
  so it's swappable, and support a local model for offline use.
- **Confirmation UX.** Show the resolved command before running anything with
  side effects. `rm -rf` suggested by a model must never auto-execute.
- **Context.** Feed it cwd, recent history, OS, and available plugins. Cache the
  static part of the prompt — the tool list is large and mostly unchanging.

**Done when:** "compress my screenshots folder" resolves to the archive plugin,
shows you the command, and runs on approval.

**Watch out for:** don't let the model generate raw shell strings. Constrain it
to your registered commands. That constraint *is* the safety property.

---

## Phase 3 — Permissions, sandboxing, audit

**Goal:** make it safe to hand over the machine. Do this before Phase 4.

- **Capability declarations.** Extend the plugin manifest so a plugin states
  what it needs: `filesystem:read`, `filesystem:write`, `network`, `process:spawn`,
  `input:control`, `screen:capture`. The no-code wizard already asks questions —
  it can ask this one too.
- **Enforcement, not documentation.** Check capabilities at call time. A plugin
  that never declared `network` should fail when it opens a socket.
- **Tiered consent.** Read-only runs silently. Writes inside the workspace
  prompt once per session. Destructive or out-of-workspace actions prompt every
  time and show exactly what will happen.
- **Dry-run mode.** `--dry-run` prints the plan without executing. Essential for
  trusting AI-generated multi-step actions.
- **Audit log.** Append-only: what ran, who asked, what changed, what it
  returned. This is also your debugging tool for Phase 4 onwards.
- **Undo where possible.** Move to a trash directory instead of unlinking; keep
  a rename journal. Full undo is impossible, but covering file operations covers
  most real accidents.

**Done when:** you can hand a stranger's plugin to RIYA and know the blast
radius before it runs.

---

## Phase 4 — Laptop control

**Goal:** the thing you actually asked for.

Now that there's a permission model, this phase is mostly plugins.

- **Window and app control.** Focus, launch, close, move, list. Per-OS backends:
  Win32 API on Windows, AppleScript/Accessibility on macOS, wmctrl/X11 or a
  Wayland compositor protocol on Linux. This is where cross-platform gets
  genuinely hard — budget for it.
- **Input automation.** `pyautogui` is already a dependency. Gate it behind
  `input:control` — a plugin that can move your mouse can do anything you can.
- **Screen understanding.** Screenshot + a vision model to answer "what's on my
  screen" and to locate UI elements by description instead of pixel coordinates.
  Far more robust than hard-coded positions.
- **Browser control.** `playwright` is already a dependency. Real automation
  with proper waits, not `sleep`.
- **File intelligence.** Index the filesystem, embeddings for semantic search,
  so "find that PDF about the lease" works.
- **System state.** Battery, network, volume, brightness, bluetooth, processes —
  extending the existing `system_info` plugin.
- **Clipboard and notifications.**

**Done when:** "open the paper I was reading yesterday and put it on my second
monitor" works.

---

## Phase 5 — Always-on

**Goal:** RIYA exists when no terminal is open.

- **Daemon** (`riyad`) holding plugin state, the file index, and history.
- **IPC**: a local socket with a small protocol. The CLI becomes one client
  among several.
- **Clients**: tray icon, global hotkey overlay, later a phone client.
- **Scheduler**: cron-like triggers, plus event triggers — on USB insert, on
  network change, on file change, at battery threshold. This is where it stops
  being a tool you invoke and becomes something that acts on its own.
- **Voice**: local wake word, local STT (Whisper), TTS. The existing `speak`
  command is a placeholder that just prints.

**Done when:** you speak to it with no terminal open and it responds.

**Note:** the moment it acts on triggers rather than on your commands, the audit
log from Phase 3 stops being nice-to-have.

---

## Phase 6 — Plugin ecosystem

**Goal:** other people's plugins, safely.

- **Plugin registry**: an index, `plugin-search`, `plugin-install` from remote.
- **Signing and trust.** Manifests are data, but Python plugins are code. Sign
  them; show declared capabilities before install; refuse silent capability
  escalation on update.
- **Sandboxing.** Subprocess isolation with dropped privileges at minimum;
  containers or WASM if you want real boundaries.
- **Versioning and compatibility.** You already track versions — add an API
  version so old plugins fail loudly rather than mysteriously.
- **Richer no-code plugins**: conditionals, loops, HTTP steps, JSON extraction,
  scheduling. Careful — past a point you've invented a programming language.
  Stop at "call another command" and let real logic be a Python plugin.

---

## Phase 7 — Hardware

**Goal:** RIYA controls things that aren't the laptop.

- **Transport layer** first: serial/USB, BLE, MQTT over WiFi, GPIO when running
  on a Pi. One abstraction, several backends — the same shape as the OS-specific
  window control in Phase 4.
- **Device abstraction.** Devices declare capabilities (`switch`, `dimmer`,
  `sensor:temperature`, `motor`) so RIYA talks to *kinds* of things, not to
  specific products.
- **Discovery and pairing.** mDNS/BLE scan, `device-list`, `device-pair`.
- **Firmware side.** ESP32 or Pi Pico W speaking a small documented protocol.
  Keep the protocol boring and versioned — you will be reflashing these.
- **Start with existing standards.** Home Assistant, Matter, MQTT. Support those
  before inventing your own, so you have real devices to test against on day one.
- **Then custom hardware.** A desk unit: mic array, speaker, display, presence
  sensor. This is the point where "my own RIYA" becomes a physical object.

**Reality check:** hardware iteration is measured in weeks per revision, not
hours. Prototype on a breadboard with off-the-shelf modules for a long time
before designing a PCB.

---

## Phase 8 — "My own OS"

You have three real options. I'd pick the second.

### Option A — Desktop environment
RIYA replaces your shell and window manager on an existing Linux install.
Weeks to months. You keep hardware support, package management, security
updates. Lowest risk, and honestly delivers most of the feeling of "my own OS".

### Option B — Custom distribution *(recommended)*
A bootable image — Linux kernel, minimal userland, RIYA as PID 1's main
service and the primary interface. Built with Yocto or Buildroot. Months to a
year. You control boot, the interface, the update mechanism, and what runs.
Users see a machine that boots into RIYA and nothing else.

This is what people mean when they say "I built my own OS", and it's what almost
every appliance you own actually is.

### Option C — Kernel from scratch
Years. Before you have a usable desktop you must write or port: memory
management, scheduling, filesystems, a USB stack, a network stack, graphics
drivers, and a WiFi driver for your specific chipset. Linux is ~30 million lines
because that surface is genuinely that large.

Worth doing if the goal is *learning how kernels work* — it's an outstanding
education. Not worth it if the goal is a working RIYA machine, because you'd
spend three years on drivers and none on RIYA.

**Recommendation:** Option B. If you want the kernel education, do it as a
separate hobby project on an emulator — don't couple RIYA's fate to it.

---

## Phase 9 — Autonomy

Only once the audit log, permissions, and undo have been load-bearing for a
while.

- Multi-step planning with checkpoints
- Learning your routines and proposing automations
- Proactive suggestions ("you always do X after Y")
- Self-healing: detect a broken plugin, disable it, tell you

The engineering here is easy compared to the judgment: an autonomous agent with
your credentials on your machine is a serious thing to build. The controls from
Phase 3 are what make it defensible.

---

## What I'd deliberately not do

- **More plugins right now.** 18 is plenty to prove the system. The next plugin
  teaches you less than pipes or the AI layer.
- **A GUI before the daemon.** Without Phase 5 you'd build a GUI that dies when
  its window closes.
- **Your own protocol for hardware** before using MQTT/Matter.
- **A DSL in the no-code manifest.** When users need loops, they need Python.
- **Kernel work on the critical path.**

---

## Suggested ordering

```
Phase 1  shell core        <- foundation has a hole in it
Phase 2  AI layer          <- changes what the project is; cheap because the registry exists
Phase 3  permissions       <- MUST land before laptop control
Phase 4  laptop control    <- the actual goal
Phase 5  daemon + voice    <- makes it always-on
Phase 6  ecosystem         <- other people's plugins
Phase 7  hardware          <- can start in parallel with 5/6
Phase 8  OS image          <- long horizon
Phase 9  autonomy          <- only after 3 has proven itself
```

Phases 1-4 are the ones that matter. If you did only those, you'd have something
genuinely useful that no off-the-shelf tool gives you.

---

## Open decisions

Worth settling before they become expensive:

1. **Cloud or local models?** Cloud is far more capable; local is private and
   offline. The interface should support both — decide the default.
2. **What is the handler contract after pipes?** Return text, yield a stream, or
   write to a passed-in stdout? This decision propagates into every plugin.
3. **How far does no-code go?** Fixed step types, or a real DSL?
4. **Who else runs this?** "Just me" and "other people install it" imply very
   different answers on signing, sandboxing, and update safety.
5. **Windows parity.** Window management and input control are the hardest
   things to keep cross-platform. Is Windows a first-class target or best-effort?

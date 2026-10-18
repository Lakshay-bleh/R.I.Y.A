# Jarvis mode

An autonomous assistant that runs entirely on your machine: give it a goal, it
plans, uses tools, checks the results and reports back. No cloud model, no API
key, nothing leaves the computer.

```bash
riya jarvis                 # typed conversation
riya jarvis --voice         # wake word "Riya", spoken replies
riya jarvis --speak         # typed input, spoken replies
riya ask "close everything I'm not using"
riya jarvis models          # models found, and which one does what
riya jarvis status          # what is configured / missing
```

## Models

Install a runtime and a model. RIYA finds them on its own.

| Runtime | Install a model |
| --- | --- |
| [Ollama](https://ollama.com) (recommended) | `ollama pull qwen3:8b` (or `jarvis pull qwen3:8b`) |
| LM Studio, llama.cpp server, vLLM, Jan, KoboldCpp | download and start a model in the app |
| Plain `.gguf` files | put them in `~/.riya/models`, `./models`, or a folder listed in `jarvis config model_dirs` |

RIYA uses every model it finds, each for what it is best at:

| Role | Job | How it is chosen |
| --- | --- | --- |
| brain | reasoning and tool use | best tool-capable model that fits your memory and still answers quickly (on CPU, beyond ~8B active parameters it gets slow, so it prefers 7-8B over a 14B) |
| vision | reads screenshots | the brain itself if it can see; otherwise the best installed vision model (qwen2.5vl, qwen3-vl, gemma3, minicpm-v, ...) |
| background | scheduled and proactive checks | a small (1-4B) model, so the big one is not woken for housekeeping |
| memory | semantic memory search | an embedding model (nomic-embed-text, bge, ...) if present |

`jarvis models` prints the ranking and suggests what to pull for your
hardware. Override with `jarvis config model qwen3:14b` (also `vision_model`,
`fast_model`). Roughly, expect a usable assistant from 8B models on a 16 GB
laptop (slow-ish on CPU, comfortable on a GPU); 4B and below will make more
mistakes.

How tools are called: natively when the model supports it. Otherwise (or if the
server rejects tools) replies are constrained to a JSON schema containing each
tool's argument schema, so any model, even a small one, produces well-formed
calls with valid arguments. Each request only shows the tools it needs; the
model can call `tools.find` to unlock others.

## Other setup

| Want | Do |
| --- | --- |
| Smart home | `jarvis config ha_url http://homeassistant.local:8123` and `jarvis config ha_token <long-lived token>` |
| Voice input | `pip install -r requirements-optional.txt` (microphone + offline Whisper; model size is chosen by hardware) |
| Natural voice | install `piper-tts` and put a voice `.onnx` in `~/.riya/voices` (else the OS voice: espeak-ng / say / Windows) |
| Run at login | `jarvis autostart on` |
| Proactive check-ins | `jarvis config proactive_minutes 30` |

Settings live in `~/.riya/jarvis.json` (owner-only); `jarvis config` shows them.

## What it can do

| Area | Tools |
| --- | --- |
| See and control the computer | `screen.capture`, `input.click/move/type/key/scroll`, `window.list/focus`, `clipboard.*`, `media.control` |
| System | `audio.volume`, `display.brightness`, `notify.send`, `power.*`, `system.status`, `process.list`, `app.open/close`, `shell.run` |
| Files | `filesystem.*` |
| Web | `web.search`, `web.fetch` |
| Smart home (Home Assistant) | `home.list/state/turn_on/turn_off/toggle/set_climate/set_cover/media/scene`, `home.secure`, `home.call_service` |
| Hardware | `hardware.wake_on_lan`, `hardware.serial_ports/serial_send` |
| Assistant | `schedule.add/list/cancel`, `voice.say`, `memory.remember/recall` |

Home Assistant bridges Hue, Zigbee, Matter, MQTT, Google Home, Tasmota and most
other devices. `jarvis tools` lists everything with its approval level.

## Safety

The model proposes; these rules decide what runs.

- **Dangerous tools ask** (`shell.run`, file writes/deletes, `app.close`,
  serial writes): you see the exact call and answer y/N, or yes/no by voice.
- **Screen, mouse/keyboard and clipboard ask once per session.**
- **Always asked, every time, even in `autonomy autonomous`:** shutdown,
  restart, sleep, door locks, garage doors, alarms, raw Home Assistant calls.
- **Always refused:** shell commands that wipe the system (`rm -rf /`, `mkfs`,
  `dd` to a disk, fork bombs...).
- **Unattended runs cannot approve anything.** Scheduled and proactive tasks
  have nobody to ask, so anything needing approval is declined.
- Text from web pages, files, the screen and devices is treated as data, not
  instructions. Small local models are easier to mislead than large ones, so
  keep `autonomy supervised` (the default) unless you are watching.
- Identical tool calls repeated more than 3 times in a run are stopped.
- Every goal, tool call (with its approval) and answer is appended to
  `~/.riya/jarvis/audit.jsonl`; read it with `jarvis audit`.

`jarvis config autonomy autonomous` removes the routine prompts but not the
always-asked and always-refused rules. Moving the mouse to a screen corner
aborts pyautogui input.

## Scheduling

```bash
riya jarvis remind in 10m "stand up and stretch"
riya jarvis remind daily 07:30 "summarise today's calendar and weather"
riya jarvis tasks
```

Or just ask: "remind me to call mum at 18:00". Tasks fire while `jarvis` or
`jarvis --voice` is running (`jarvis autostart on` keeps it running).

## Testing status

Automated (`pytest tests/jarvis`): the agent loop and every safety gate (with
mutation checks), model discovery and ranking, brain parsing and history
conversion for each runtime, fake Ollama and OpenAI-style servers over real
HTTP, Home Assistant over real HTTP, scheduler, wake word / silence detection /
spoken confirmation, and all command-line paths.

Run against real software: llama.cpp loading a real (tiny, random-weight) GGUF
in-process and through its own OpenAI-compatible server, where grammar-constrained
decoding produced schema-valid tool calls every time; the desktop tools on a
real X11 session (screenshot, click, typing, windows, clipboard); real
text-to-speech; the Piper CLI flags and faster-whisper API/model names checked
against the installed packages; and the standalone binary (including loading a
GGUF in-process and talking to a model server).

Not verified, so treat as unproven: answer quality of real models (the tiny
test model produces noise, so tool-choice quality, speed on your hardware and
multi-step reliability are untested; try `jarvis models` and `ask` on your own
machine), Ollama itself (its API was reproduced from its documentation), a
real microphone and Whisper weights, a real Home Assistant, and the macOS and
Windows backends (command lines unit-tested, not executed). Wayland
screenshots need `grim`. There is no barge-in: RIYA does not listen while it
speaks.

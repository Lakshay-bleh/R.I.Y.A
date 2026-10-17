# Jarvis mode

An autonomous assistant: give it a goal, it plans, uses tools, checks results
and reports back.

```bash
riya jarvis                 # typed conversation
riya jarvis --voice         # wake word "Riya", spoken replies
riya jarvis --speak         # typed input, spoken replies
riya ask "close everything I'm not using"
riya jarvis status          # what is configured / missing
```

## Setup

| Want | Do |
| --- | --- |
| Claude as the brain | `export ANTHROPIC_API_KEY=...` (default model `claude-opus-5-5`; change with `jarvis config model claude-sonnet-5-5`) |
| Offline brain | download a model with `model`, then `jarvis config brain local` (small models are much weaker at multi-step work) |
| Smart home | `jarvis config ha_url http://homeassistant.local:8123` and `jarvis config ha_token <long-lived token>` |
| Voice input | `pip install -r requirements-optional.txt` (microphone, offline Whisper) |
| Voice output | needs `espeak-ng` (Linux), `say` (macOS) or Windows speech; or `jarvis config tts_command "piper ..."` |
| Run at login | `jarvis autostart on` |
| Proactive check-ins | `jarvis config proactive_minutes 30` |

Settings live in `~/.riya/jarvis.json` (owner-only) and can be overridden by
`RIYA_*` environment variables. `jarvis config` shows them.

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

Home Assistant bridges Hue, Zigbee, Matter, MQTT, Google Home, Tasmota and
most other devices, so one integration covers the house. `jarvis tools` lists
everything with its approval level.

## Safety

The model proposes; these rules decide what runs.

- **Dangerous tools ask** (`shell.run`, file writes/deletes, `app.close`,
  serial writes). You see the exact call and answer y/N, or say yes/no in voice
  mode.
- **Screen, mouse/keyboard and clipboard ask once per session.** A screenshot is
  sent to the AI model, so this is a privacy decision as well as a safety one.
- **Always asked, every time, even in `autonomy autonomous`:** shutdown,
  restart, sleep, door locks, garage doors, alarms, raw Home Assistant service
  calls.
- **Always refused:** shell commands that wipe the system (`rm -rf /`, `mkfs`,
  `dd` to a disk, fork bombs...).
- **Unattended runs cannot approve anything.** Scheduled and proactive tasks
  run with nobody to ask, so anything needing approval is declined.
- Text from web pages, files, the screen and devices is treated as data, not as
  instructions.
- Every goal, tool call (with its approval) and answer is appended to
  `~/.riya/jarvis/audit.jsonl`; read it with `jarvis audit`.

`jarvis config autonomy autonomous` removes the routine prompts. Only the
always-asked and always-refused rules above remain, so a malicious web page or
document that RIYA reads could try to talk it into running commands. Keep
`supervised` unless you are watching. Moving the mouse to a screen
corner aborts pyautogui input.

## Scheduling

```bash
riya jarvis remind in 10m "stand up and stretch"
riya jarvis remind daily 07:30 "summarise today's calendar and weather"
riya jarvis tasks
```

Or just ask: "remind me to call mum at 18:00". Tasks fire while `jarvis` or
`jarvis --voice` is running (use `jarvis autostart on` to keep it running).

## Testing status

Automated (`pytest tests/jarvis`): agent loop and every safety gate (with
mutation checks), brain parsing, the real `anthropic` SDK over HTTP against a
stand-in API (request shape, thinking-block replay), Home Assistant over real
HTTP, scheduler, wake word / silence detection / spoken confirmation, and all
command-line paths.

Run for real on Linux (X11): screenshot, click, typing, key presses, window
listing/focus, clipboard, click-coordinate scaling, text-to-speech, system
status, shell.

Not verified, so treat as unproven: a live call to the Claude API (no key in
the build environment), a real microphone and Whisper model, a real Home
Assistant instance, and the macOS and Windows backends (written from each OS's
documented commands; their command lines are unit-tested but not executed).
Wayland screenshots need `grim`. There is no barge-in: RIYA does not listen
while it speaks.

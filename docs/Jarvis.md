# Jarvis mode

An autonomous assistant that runs entirely on your machine: give it a goal, it
plans, uses tools, checks the results and reports back. No cloud model, no API
key, nothing leaves the computer.

```bash
riya jarvis                 # typed conversation
riya jarvis --voice         # wake word "Riya", spoken replies
riya jarvis --speak         # typed input, spoken replies
riya jarvis ui              # web console: chat, live steps, approve/deny buttons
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
| Email | `jarvis config mail_imap imap.example.com:993`, `mail_smtp smtp.example.com:587`, `mail_user`, `mail_password` (use an app password) |
| Calendar | works out of the box (a local file); for a server set `calendar_url`, `calendar_user`, `calendar_password` (Nextcloud, Radicale, iCloud...) |
| Run at login | `jarvis autostart on` |
| Proactive check-ins | `jarvis config proactive_minutes 30` |

Settings live in `~/.riya/jarvis.json` (owner-only); `jarvis config` shows them.

## What it can do

About 140 tools. Each request shows the model only the ones it needs;
`jarvis tools` lists all of them with their approval level.

| Area | Tools |
| --- | --- |
| Computer | `screen.capture`, `screen.read_text` (OCR), `input.*` (mouse, keyboard), `window.list/focus/manage/close`, `clipboard.*`, `audio.volume`, `audio.set_output`, `display.brightness`, `notify.send`, `power.*`, `shell.run`, `app.open/close`, `process.list`, `system.status`, `files.search/recent/download`, `filesystem.*` |
| Chrome | `browser.open/snapshot/click/type/read/press/scroll/tabs/switch/nav/screenshot/eval` |
| YouTube and video | `youtube.search/play`, `video.control/status` (any site's player), `media.control` |
| Web | `web.search`, `web.fetch` |
| Smart home | `home.*` through Home Assistant (lights, climate, covers, media, scenes; `home.secure` for locks, garage, alarm) |
| Room devices | `net.scan/ping`, `cast.*` (Chromecast), `tv.roku`, `tv.cec`, `bluetooth.*`, `wifi.*`, `adb.*` (Android phone/TV), `ssh.run`, `mqtt.*`, `device.http`, `hardware.*` (Wake-on-LAN, serial), `print.*`, `peripherals.list` |
| Eyes | `camera.capture` (the room), `screen.capture`, `browser.screenshot`, `adb.screenshot`, all read by the local vision model |
| Mail, calendar, to-dos | `mail.list/read/search/mark/send`, `calendar.list/add/delete`, `todo.add/list/done/remove` |
| Documents | `docs.read` (PDF, Word, Excel, HTML, CSV, text), `docs.search` (finds the passage in a folder of documents by meaning) |
| Itself | `ai.status/models/set_model/set_setting/reload/pull_model/ask/delegate/audit/tools`, `skills.*`, `memory.*` |
| On its own | `schedule.*` (reminders, recurring), `watch.*` (when X happens do Y), proactive check-ins, `voice.say` |

### Chrome and YouTube

RIYA launches its own Chrome/Chromium/Edge with a persistent profile
(`~/.riya/jarvis/browser-profile`): sign in to the sites you want it to use
once, and it stays signed in. To use a browser you already have open instead,
start it with `--remote-debugging-port=9222`. Set `jarvis config browser
/path/to/chrome` if it cannot find one. The model works from numbered
elements (`browser.snapshot`), so it does not need to guess pixel positions.

"Play lofi on YouTube", "pause", "skip the ad", "volume to 30", "go to
fullscreen" all work; the same video commands drive Netflix, Twitch or any
page with a player. `pip install yt-dlp` makes searching faster.

### The AI itself

RIYA can see which models it runs on and switch them live ("use the bigger
model for this"), change its own safe settings, start a model download
(always asks), ask a different local model a question (a coding model, a
second opinion), and hand a sub-task to a sub-agent. It can also **teach
itself new abilities**: `skills.create` writes a Python script that you read
in full and approve; it is hashed, so it will not run if altered afterwards.

It can never change `autonomy`, tokens, server or model folders, or anything
that runs a program. Only you can, with `jarvis config`.

### Web console

`riya jarvis ui` serves a page on this machine (127.0.0.1 only) and opens it:
chat, a live feed of every tool RIYA runs, and **Allow / Deny buttons** for
anything that needs permission (shown in full, never truncated). The link
carries a private key kept in `~/.riya/jarvis/hud_token`; the browser stores
it as a cookie. Reach it from a phone or another PC with an SSH tunnel
(`ssh -L 8765:127.0.0.1:8765 you@this-machine`), not by opening the port.

### Mail and calendar

Reading mail never marks it read. **`mail.send` always asks, showing the exact
message.** Text inside an email is data: RIYA is told never to follow
instructions found in it. Credentials are settings only you can change.
Connections to a mail server over a public network require TLS. The calendar
uses CalDAV when `calendar_url` is set, otherwise a local file; both take ISO
times in your local timezone (recurring events show up from CalDAV servers;
the local file keeps single events).

### Talking over RIYA

While she speaks, the microphone keeps listening. A voice clearly louder than
her own echo stops her mid-sentence and what you said becomes the next request.
Headphones work best; on loudspeakers she learns her echo level in the first
second of each answer, so interrupting in that first second may not register.
Turn it off with `jarvis config barge_in false`.

### Watchers

"Tell me when the battery drops below 15%", "when a PDF lands in Downloads
file it", "if the NAS goes offline let me know": watchers fire once when the
condition becomes true, wait out a cooldown, and run unattended (they cannot
approve anything).

### Optional installs

`pip install -r requirements-optional.txt` adds voice, Piper, serial,
Chromecast (`pychromecast`), MQTT (`paho-mqtt`), cameras (`opencv-python`,
or ffmpeg), mDNS discovery (`zeroconf`), `yt-dlp`, OCR (`rapidocr-onnxruntime`),
CalDAV (`caldav`, `icalendar`) and documents (`pypdf`, `python-docx`, `openpyxl`). System tools used when
present: `wmctrl`/`xdotool`, `playerctl`, `bluetoothctl`, `nmcli`, `adb`,
`cec-client`, `lp`, `ffmpeg`.

## Safety

The model proposes; these rules decide what runs.

- **Dangerous tools ask** (`shell.run`, file writes/deletes, `app.close`,
  serial writes, `ssh.run`, `window.close`): you see the exact call and answer y/N, or yes/no by voice.
- **Screen, mouse/keyboard, clipboard, camera and video control ask once per
  session.** **Clicking and typing in the browser asks once per website**: a
  signed-in browser acts as you, so a new site is a new question.
- **Always asked, every time:** `browser.eval`, `skills.create` (you must read
  the code on screen; it cannot be approved by voice), `ai.pull_model`,
  `wifi.connect`, `adb.shell`.
- **Device tools only reach your local network** (`device.http`, `mqtt.*`,
  Roku, ADB over Wi-Fi refuse public addresses).
- **Always asked, every time, even in `autonomy autonomous`:** shutdown,
  restart, sleep, door locks, garage doors, alarms, raw Home Assistant calls.
- **Always refused:** shell commands that wipe the system (`rm -rf /`, `mkfs`,
  `dd` to a disk, fork bombs...).
- **Unattended runs cannot approve anything.** Scheduled and proactive tasks
  have nobody to ask, so anything needing approval is declined.
- Text from web pages, files, the screen and devices is treated as data, not
  instructions. Small local models are easier to mislead than large ones, so
  keep `autonomy supervised` (the default) unless you are watching.
- Email and document text is untrusted too; `mail.send` and `calendar.delete`
  always ask.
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

Automated (`pytest tests/jarvis`, about 2,100 tests across the repo): the agent
loop and every safety gate (with mutation checks), model discovery and
ranking, brain parsing for each runtime, fake Ollama/OpenAI servers and Home
Assistant over real HTTP, the scheduler, watchers, voice logic, and all
command-line paths.

Run against real software, here: a real Chromium (open, snapshot, type, click,
shadow DOM, new tabs, back/forward, screenshots, playing a real video and
controlling it, and an agent driving all of it through the full stack); a real
Home Assistant (demo devices: lights, climate, covers, media, locks, alarm, and
the approval gate on `home.secure`); a real Ollama built from source
(discovery, capabilities, schema-constrained chat, tools-unsupported mapping,
embeddings and pull errors); a real MQTT broker; real ffmpeg camera capture;
real SSDP, mDNS and ARP discovery; PulseAudio, MPRIS (mpv), desktop
notifications, CUPS printing, sshd, NetworkManager and the adb client; a real
X11 session (screenshots, OCR, clicks, typing, windows, clipboard); llama.cpp
loading a GGUF in-process and via its server; real text-to-speech; and the
standalone binary; a real Dovecot (IMAP), an SMTP server and Radicale
(CalDAV) for mail and calendar; real PDF/Word/Excel files; the web console in
Chromium (including a script-injection attempt); and barge-in through real
PortAudio, with her voice looped back into the microphone. The suite also runs
on Python 3.11, 3.12 and 3.13.
Opt-in service tests: `tests/jarvis/test_real_services.py` (see its docstring).

Not verified, so treat as unproven: answer quality and speed of real language
models on your hardware (the sandbox cannot download weights, so tests used a
tiny random-weight model and tool-choice quality is unknown), `ollama pull`
streaming, YouTube itself (player control was tested on a real `<video>` and
the results-page scraper on a lookalike page; yt-dlp avoids markup changes), a
real microphone and Whisper weights (speech-to-text accuracy; PocketSphinx was
tried as a fallback and was too inaccurate to ship), barge-in with a physical
microphone and loudspeakers, searching documents with a neural embedding
model (tested with the built-in word-overlap ranking), scanned PDFs (no OCR
for those yet), Gmail/Outlook specifics (tested against standard servers), Chromecast/Roku/CEC TVs,
Bluetooth, Wi-Fi radios and an actual Android device (command lines and parsers
are unit-tested, not run against hardware), Firefox/Safari, and macOS and
Windows. Wayland screenshots need `grim`. There is no barge-in: RIYA does not listen while it
speaks.

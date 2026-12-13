# v1.25.1 Ask about the programs RIYA learned

- "What can you do in <program>" and "in <program> list" now also work for programs RIYA learned from your installs, not only the built-in ones. "Learn my new apps" also says which programs it forgot because you removed them.

# v1.25.0 Self-teach notices a hedge

- When RIYA answers "I don't have live access to that" without doing anything, that now counts as not knowing how, so it learns instead of just saying so.

# v1.24.0 New software gets tools automatically

- When you install something (a package you chose, a snap, a flatpak, a program in your own bin folders, a new app-menu entry), RIYA notices within minutes, builds a tool pack for it and tells you: "I learned 8 tools for ripgrep. The 3 that change things will ask you first." Programs with a hand-made pack get that one; others get one generated from their own `--help`; window apps get open and read.
- Only plainly read-only commands run without asking; everything else a learned pack can do asks first. Uninstalled programs are forgotten.
- Say "learn my new apps", "learn <program>" or "learn everything", or use `riya tools learn`, `riya tools learned`, `riya tools forget <name>`.

# v1.23.0 RIYA teaches itself

- When RIYA fails at something it no longer just reports the error: it says "I don't know how yet - let me learn", searches the web for how, reads the best pages, has its own local model work out a small tool or a few steps, tries it once (with the usual safety and approvals), and saves it. About two minutes at most, three tries.
- The next time you ask the same thing it just does it, instantly, without searching. If it could not learn it, it remembers what did not work so it does not repeat the dead end, and tells you what it tried and what it would need.
- No cloud AI and no other agent is used for this. See docs/SelfTeach.md.

# v1.22.0 Deep tools for the programs you use

- RIYA now has hand-made tools for git, Docker, the GitHub CLI, VS Code, the browser (bookmarks, history, downloads, open a window), package managers (apt, snap, flatpak, pip, npm), Ollama, LibreOffice, npm/Node and the mpv/VLC players: about 85 tools, offered only for programs that are installed.
- "What can you do in git" (or any of them) lists what it can do. "Git status", "in docker show running containers", "in gh list pull requests" answer straight away.
- Changes and anything that leaves your computer (push, merge, delete, install, run a container) always ask first, and changes to a repository need the folder named.
- Any other program: `app.help` reads its command list, `app.cli_read` runs only looking commands, `app.cli_run` runs anything after you approve, `app.gui` opens a window app and reads its screen.

# v1.21.2 Fixes from real use

- "Sign in to Netflix for me" now signs into Netflix (it used to look up "netflix for me"). "Open YouTube Music" opens music.youtube.com instantly instead of going to the slow planner.

# v1.21.1 Messaging waits for WhatsApp

- When sending a message, RIYA now waits for the search results to be listed before pressing Enter, and for the chat to open before reading its name, instead of pressing Enter too early on a slow moment.

# v1.21.0 Messaging that is fast enough to use

- Reading the screen with OCR no longer reloads the model for every picture: one worker stays loaded (and gives its memory back after a quiet minute-and-a-half), so a read takes about a second instead of ten. Every screen task gets faster, not just messaging.
- Sending a message reads only the strips of the screen it needs (the search box, the chat's name, the message box) instead of the whole picture.
- An old search still sitting in WhatsApp's search box is replaced instead of being typed after.
- Fixed "Unknown key 'grave'": bringing a window forward when several windows of one app are open no longer fails.
- Text from another window (like RIYA's own popup) lying over the message box no longer hides your typed message from the check.

# v1.20.2 Teach RIYA yourself

- Add your own abilities: `riya tools new <name> [--api|--file|--basic]` scaffolds a tool you edit in ~/.riya/tools (REST APIs, your own server, data). A full guide (screen reading with pixel positions, mouse/keyboard, a new voice phrase, built-in tools) is in docs/Teaching.md.
- Fixed: a tool whose own argument is called "name" can now be run.

# v1.20.1 Messaging leaves a trail

- Every step of sending a message (which window, what was seen, which chat opened, what was typed) is written to the voice log, so a message that did not go can be explained instead of guessed at.

# v1.20.0 Message people for you (WhatsApp first)

- "Send hello to Shikhar on WhatsApp", "message Shikhar I'll be late", "tell Shikhar on Telegram that dinner is ready": RIYA opens WhatsApp (the installed app, otherwise a new browser window), searches the name, opens the chat, reads the chat's real name off the screen and types the message. It tells you who the chat is and what it will send, and sends only after you say approve. Nothing is sent to a chat whose name does not match, and a draft you already wrote in that chat is never touched.
- If WhatsApp is not logged in, RIYA says so plainly instead of spinning. Telegram and Slack work the same way (best effort).
- In "work on your own" mode a message goes out without asking only when the chat's name matches word for word and no other chat matched; anything less still asks.
- New tools for the planner: `message.prepare`, `message.send`, `message.discard`.

# v1.19.0 Watch the screen like a video

- New `screen.watch` and the phrase "watch the screen" (or "watch the screen for 30 seconds"): RIYA follows the screen about four times a second from the accessibility tree and tells you what appeared and what went, each with its exact pixel position. No pictures, no camera sound, no clicking, and it runs at low priority.
- Only moments where something changed are kept, so a quiet screen costs almost nothing.

# v1.18.0 Silent eyes: reading the screen with no camera sound

- RIYA no longer plays the camera-shutter sound to read the screen. When a picture is needed (a page that shows nothing in the accessibility tree), it takes one frame from GNOME's screen recorder instead: silent, no flash. The old screenshot call stays only as the very last resort.
- Reading the screen never presses a key or moves the pointer: it no longer uses Alt+Tab to get out of RIYA's own window, it remembers the window you were last in.
- `screen.read` now returns the exact pixel box of every button, field and line of text it finds in the accessibility tree.
- Chrome and other Chromium browsers that RIYA opens (apps, "open youtube", links) start with page accessibility on, so their pages are read from the tree, with positions, and no picture at all. A browser that was already open without it is asked again once, then read from a silent picture, and RIYA says how to get exact positions.

# v1.17.1 Answers use the conversation too

- Questions like "what did I just ask?" or "do that again" now use the remembered conversation, not just the knowledge model.

# v1.17.0 RIYA remembers your conversation

- RIYA now keeps the recent conversation in mind across wakes (for a few hours), so follow-ups like "do it again", "the same one" or "yes, I gave it" have context instead of starting blank. Every exchange is remembered and reused.

# v1.16.2 Things you open stay open

- Apps, websites and settings pages RIYA opens now keep running even when the assistant restarts in the background. Before, anything it opened could close by itself after a while.

# v1.16.1 Basics: open the app, unmute audio

- "Open WhatsApp" (Spotify, Slack, ...) opens the installed app instead of the web version in the browser; Google/YouTube/Gmail/Maps still open in the browser.
- "Unmute audio" (and "mute audio", "turn audio on") are now understood and act instantly instead of going to the slow planner.

# v1.16.0 Add to a task while it runs

Added
- While RIYA works you can say "also ..." or "add ..." and the new request is folded into the running task. A small local model merges the original goal, a short running summary of what is already done, and your note into one updated instruction; the task carries on with it without redoing finished steps. If the task had just finished, it starts again cleanly from that instruction.
- The working context stays small: the summary keeps the last few steps word for word and squeezes older ones into one line, and follow-up questions in the same chat start from a short summary of earlier turns.
- Only two working units plus the combiner: no extra models are started.

Fixed
- Hands-free mode: the intent check judges one step of a longer request fairly (a compound request no longer fails the 4b check), and spoken "About to ..." prompts read naturally ("About to power: action restart").

# v1.15.0 Work on your own (hands-free mode, with a safety check)

Added
- Say "work on your own" or "stop asking me to approve" to switch to hands-free mode; say "ask me first" or "check with me" to go back. RIYA says which mode it is in. Setting: `autonomy` ("ask" is the default).
- In hands-free mode, changes that can be undone (opening apps, window and volume changes, moving a file to the trash...) run without a click. Before each one, two small local models (qwen3.5 2b and 4b) and a plain word rule must agree it is what you asked for, so "open YouTube" can never delete a file. If they disagree, RIYA asks out loud: "I think you want me to ... Say yes or no."
- Anything that cannot be undone (deleting for good, formatting, shutdown or restart, uninstalling, sending a message or email, calling someone, payments, git push, shell commands, system changes) always waits for a spoken "approve". It says "About to ... Say approve to go ahead." and no answer means no.
- Unknown or new tools count as irreversible until they are listed as safe to run unattended.

# v1.14.0 Model independence: RIYA picks the best model for the hardware

Added
- A model router: for each job (instant, light, heavy, vision, code, embed) RIYA chooses the most capable installed model that fits this machine and is fast enough. A 2B on a 4 GB laptop, a 70B on a big workstation, the smallest on a 4 GB PC, with no code or setting changes. Any model works, including ones RIYA has never heard of.
- `riya models` (list), `profile`, `recommend`, `pull <job>`, `use <9b|name|auto>`, `benchmark`. Hardware profiles (`RIYA_HW_PROFILE`, `riya models profile this-laptop`) make a bigger machine plan for the laptop's limits so work done there still fits when it comes back.
- Force the model for hard work: `riya models use 9b`, `RIYA_FORCE_MODEL`, or `heavy_model` in the config. Voice and quick answers stay small.
- Runtime settings per model (context size, keeping it off the card when memory is tight, how long to keep it loaded). Speech-to-text size follows the hardware too.
- Docs: docs/Models.md.

Changed
- Voice, agent, vision, search and the setup plan no longer name models anywhere: a table (`src/riya/local/registry.py`) is the only place that does.

# v1.13.0 Say "Riya stop" while it works

Added
- While RIYA is working on a task you can speak to it without touching anything: "Riya stop" / "stop" / "cancel" / "that's enough" stops the task at once and it says "Stopped."; "approve" or "deny" (also "yes" / "no", "go ahead", "don't") answers a waiting question; "also ..." or "add ..." saves an extra note, shown in the popup.
- Stopping is real: the task is cancelled (not just the window), any question it was waiting on is declined, and Esc now stops the task too.
- Short, strict phrases only, and approve/deny only count while something is waiting, so chatter in the room cannot approve anything.
- API: `POST /api/jobs/<id>/cancel`.

# v1.12.1 Plain-words error messages

- When something cannot be done, RIYA now says it in plain words ("No players found", "No home assistant connected") instead of a technical error name. Board detection also no longer breaks when esptool is installed.

# v1.12.0 Logins vault: your own passwords, kept encrypted, never spoken

Added
- `logins.*` tools over the encrypted vault (OS keyring, else an encrypted file): `logins.list`, `logins.find`, `logins.count` (sites and usernames only), `logins.get` (says the username, copies the password to the clipboard and clears it after a minute; asks first), `logins.fill` (types username, Tab, password into the login form that has the keyboard; never presses Enter; asks first), `logins.add`, `logins.delete` (ask first).
- Passwords are never returned, spoken, shown or logged: every log goes through the scrubber, and a held `logins.add` keeps its password in the vault, not in holds.json.
- `riya vault import-passwords <csv>`: loads a Chrome, Edge or Firefox password export, reports added and updated, then overwrites and deletes the CSV.
- `riya vault import-keep`: copies Google Keep notes to `~/.riya/notes/` (markdown plus an index); notes that hold passwords have the values hidden and are offered to the logins vault. Needs `pip install gkeepapi` and a Keep token kept in the vault.
- `riya vault list | add | remove`.
- Spoken: "log me into github", "fill my github login" (asks first), "what logins do you have", "do you have my gmail password" (yes or no and the username), "import my passwords".
- `keyring` and `secretstorage` are now installed with RIYA. Docs: docs/Vault.md.

# v1.11.0 System access: kernel to application

Added
- `system.*` tools (Linux; other systems get a plain "not available on this system"): `root_run` (any command as root through `sudo -n`, never a prompt, output capped, always asks),
  `access_check` (sudo without password, polkit rule, hardware groups, kernel log, accessibility, screen portal, input, each with the plain fix).
- Kernel: `modules`, `module_info`, `module_load/unload`, `sysctl_get/set/persist` (persist writes /etc/sysctl.d/90-riya.conf), `dmesg` (level, since, grep), `kernel` (version, boot parameters),
  `drivers` (lspci -k, lsusb -t), `hardware` (CPU, RAM, GPU), `temperatures` (sensors, fans, GPU), `disk_health` (SMART).
- Processes: `processes` (top by CPU, RAM or GPU), `kill` (also root processes), `renice`, `limit` (CPU/RAM through systemd), `who_uses` (file or port).
- Services and boot: `service_status/control/logs`, `failed_units`, `boot_time`, `timers`.
- Packages: `pkg_search/install/remove/upgrade_all/held/autoremove` for apt, snap and flatpak; pip and npm globally by name.
- Disks: `disks`, `disk_usage`, `mount`, `unmount`, `disk_format` and `disk_partition` (dangerous: device must be repeated as confirm_device and must not be mounted).
- Network: `firewall_status/rule` (ufw, else nftables), `hosts/hosts_add`, `dns`, `routes`, `interface` up/down.
- Power and firmware: `power_profile/_set`, `power_action` (suspend, hibernate, reboot, shutdown), `battery_health`, `firmware_updates` (lists), `firmware_install`.
- Users: `users`, `add_to_group`, `last_logins`.
- Spoken: "how hot is my laptop", "what's using my CPU / memory / GPU", "is anything failing", "any kernel errors", "how much disk is left", "update my laptop" (asks first).
- Names are checked before use and commands run as argument lists, never through a shell. `system.root_run` is refused for the same never-allowed commands as `os.run`.

# v1.10.2 Reach fixes

- Adding an event keeps the time that was said ("tomorrow at 3"), and sending mail works when a draft number is wrong but the message is given.

# v1.10.1 Reach fixes

- "Add a meeting tomorrow at 3", "reply to the email" and similar go to the agent (which asks first) instead of being answered from the web.
- A refusal such as Home Assistant not connected is spoken without the error name.

# v1.10.0 Reach: email, calendar, Home Assistant, devices on the network, boards you plug in

Added
- Email over IMAP/SMTP with an app password (presets: Gmail, Zoho, Zoho India, Outlook, Yahoo; any other server by name). The password goes to the vault, never the settings file.
  `mail.list_unread/search/read/latest/summarise_inbox` (the summary is written by the local model), `mail.draft/drafts`, `mail.send` and `mail.reply` (always ask first),
  `mail.move/archive/delete` (delete goes to the Trash; asks first), `mail.mark`, `mail.attachments_save` (never overwrites). Spoken: "any new emails?", "read my latest email",
  "summarise my inbox"; "email Asha saying I'm late" drafts it and asks before sending.
- Calendar: a calendar file on this computer works with nothing connected; CalDAV (read and write) and .ics links (read only) can be added. Repeating events are expanded.
  `calendar.today/week/next`, `calendar.add/move/delete` (ask first). Spoken: "what's on my calendar tomorrow", "add a meeting tomorrow at 3", "what's my next meeting".
- Home Assistant over its REST API with a long-lived token from the vault: `ha.devices/state/sensors/turn_on/turn_off/brightness/colour/temperature/cover/run`. Spoken: "turn off the bedroom light",
  "set the hall light to 40 percent". When it is not connected, RIYA says how to connect it.
- `lan.discover`: names and kinds (TV, printer, speaker, phone, ESP board, router) from mDNS (zeroconf or avahi-browse), SSDP and the ARP table with the maker of each device. "What devices are on my network" uses it.
- Boards: `board.detect` (USB serial boards: ESP32, ESP8266, Arduino, Pico), `board.read` (serial monitor), `board.flash` (esptool, asks first),
  `board.write_program` (the local 4B model writes the code into `~/.riya/projects/<name>`, never overwrites), `board.build`/`board.upload` (arduino-cli or mpremote, ask first; the upload then reads the serial output to check the program runs).
  Missing tools are named with the one line that installs them.
- `riya reach status | mail add | calendar add | ha connect | boards | lan`: connect things yourself; the password is typed hidden and goes to the vault.
- Docs: docs/Reach.md. `pip install riya[reach]` adds zeroconf, pyserial, esptool and mpremote.

# v1.9.1 Several requests at once, and fixed shortcuts

- "Close Chrome and open YouTube" now does both instead of saying bye: only a bare "close", "stop", "bye" or "that's all" ends the conversation. "Stop the music" pauses the music.
- Several requests in one sentence ("open Chrome, set the volume to 30 and take a screenshot") are each done in order at once when RIYA knows them, with every answer said; a step that fails stops the rest and says which.
- Fixed shortcuts that never need the model: browser tabs (new, close, reopen, next, previous), reload, back, forward, zoom, bookmark, history, downloads, full screen, private window; closing any app ("close Chrome", "quit Spotify"); every settings page ("open Bluetooth settings", Wi-Fi, sound, display, power, privacy, keyboard and more, on Linux, Windows and macOS); dark and light mode.

# v1.9.0 Phone: use RIYA from the phone, and control the phone

Added
- Phone app: replies are spoken on the phone by the local Piper voice (falls back to the browser voice if no voice is installed); typed and spoken requests take the same fast answers as the popup (battery, volume, open an app...) before the agent; live progress shows the fast path too.
- `riya phone qr` saves a pairing picture (default `~/riya-phone-pairing.png`, valid 24 hours, single use; `--hours`, `--out`). Pairing codes can now live up to a day.
- Control an Android phone through adb over Wi-Fi or cable (KDE Connect when paired): `phone.status/connect/pair/disconnect/battery/notifications/apps/open_app/open_url/send_text/type_text/key/media/volume/screenshot/ring/send_sms/call/hangup/files/pull/push`.
  Texts and calls always ask first. No phone connected is said in plain words. `riya phone connect|pair|ring|battery|notifications` work without the daemon.
- Spoken: "ring my phone", "what's my phone battery", "open WhatsApp on my phone", "pause the music on my phone", "phone volume up", "take a screenshot of my phone", "what notifications do I have on my phone".
- Docs: docs/Phone.md rewritten with pairing steps in plain words.

# v1.8.1 Background removal uses the light model

- "Remove the background" now uses the small 170 MB model instead of the 1 GB default, so it fits on a busy laptop and loads once per run. Set RIYA_BACKGROUND_MODEL to choose a sharper one.

# v1.8.0 Files and media: files, documents, pictures, video, audio, 3D

Added
- Files: create, read, edit (new file by default, or in place with the old one kept), append, move, copy, rename, delete to a trash with undo, search by name,
  text inside, kind, age and size, folder sizes, duplicates, zip/unzip (refuses paths that escape the folder), open with the default app.
- Documents: read and outline PDF, Word, Excel, PowerPoint, CSV, text and code; pull tables out of spreadsheets; create a Word, Excel, CSV, PowerPoint, PDF or text file from a description.
- Pictures: info, describe (local vision model), text (OCR), resize, crop, rotate, flip, convert, compress, brightness, contrast, saturation, black and white, blur, sharpen,
  text and watermark, collage, thumbnails, whole folders at once, and "edit by words" ("make it brighter and crop to a square"). Background removal needs rembg and says so when it is missing.
- Video and audio (ffmpeg): info, trim, merge, convert, compress, resize, extract audio, speed, mute, frames, GIF, loudness, subtitles from the local speech model, screen recording.
- 3D: STL, OBJ, GLB, PLY, OFF info (size in mm, volume, watertight), convert, scale, repair, simplify, centre, measure, preview picture; Blender for FBX and blend when installed.
- Spoken: "make this picture smaller", "convert this video to mp4", "how big is my Downloads folder", "find the PDF about rent", "what's in this image", "add subtitles to this video",
  "how big is this 3D model". "This" is the file just talked about, else the newest download, and the answer says which.
- `pip install riya[media]`. Docs: docs/Media.md.

# v1.7.0 Connectivity: Wi-Fi, Bluetooth, network, USB, screens, casting, sharing, printing, SSH

Added
- Wi-Fi: `wifi.scan`, `wifi.status` (name, signal, address), `wifi.connect` (asks for the password when it needs one and keeps it in the vault),
  `wifi.forget`, `wifi.password` (text and a QR code, asks first), `wifi.hotspot` on/off, `wifi.speed_test` (a 10 MB download, no extra program).
- Bluetooth: scan (never pairs by itself), pair, connect, disconnect, trust, remove, battery levels, and `bluetooth.audio` which connects a
  device and moves the sound to it. "earbuds", "headphones" and "speaker" find the right device.
- Network: `net.status`, `net.who` (who is on my network: ARP table plus names), `net.ports` (what is open, and what the network can reach),
  `net.public_ip` (asks first, it reaches the internet), `vpn.list/up/down` for WireGuard, OpenVPN (NetworkManager) and Tailscale.
- USB watcher in the daemon: "A phone was plugged in", "A drive was plugged in" and so on, spoken and shown; `usb.simulate` is the test hook.
- Screens: `display.list` (works on Wayland through GNOME's display service), `display.mirror/extend` and `display.restore` (the first layout is
  saved and put back; refused honestly on Wayland without gdctl).
- Casting: `cast.devices/play/stop` finds DLNA TVs and speakers (no extra package) and Chromecasts (needs `pip install pychromecast`, said plainly when missing).
- Sharing: `share.send` to the phone (KDE Connect, else adb, else a one-hour download link from the RIYA phone app), `share.receive`, `print.file/list` (CUPS),
  `scan.page/list` (SANE), `mount.share` (SMB/NFS, asks first), `wol.wake`, `ssh.hosts/save/run/copy` (run and copy ask first; keys only).
- Spoken: "connect to <wifi>", "turn on hotspot", "connect my earbuds", "who's on my wifi", "what's my IP", "send this to my phone", "print this",
  "cast <something> to the TV", "how fast is my internet", "what ports are open". Anything that must ask first goes to the agent, not the fast path.

# v1.6.3 Closing really closes

Fixed
- Closing the popup while Riya was speaking let her talk on, and a popup opened
  in that moment showed the old one and dropped what was typed into it. Closing
  now stops the voice at once, and a new popup waits for the old one to finish;
  if the old one is still busy (voicing a long answer), the new one starts the
  moment it ends, with what was typed into it.
- Long answers are spoken sentence by sentence: the first words come sooner and
  a stop takes effect between sentences.

# v1.6.2 Leave chosen tools out of a connection

Added
- `riya connect skip <name> <tool>...` (and `unskip`): tools of a connection the
  user does not want Riya to use (for example ones that would hand the request to
  a cloud AI on the far side) are left out of what Riya can call.

Fixed
- Memory ranking treats scores a hair apart as ties, so memories saved at the
  same moment keep one order (it flipped on Windows' coarse clock and failed the
  1.6.0 release build).

# v1.6.1 Screens are read with the Qwen vision model

Changed
- Describing a screen, and finding a button that neither the accessibility tree nor OCR can see, now use the local
  Qwen 3.5 4B model on a downscaled screenshot (moondream is the fallback).

# v1.6.0 Eyes and hands: Riya reads the screen, presses buttons, controls sound and devices, and makes her own tools

Added
- Reading the screen (`screen.read`): the active window, its visible text, text fields and clickable buttons, from
  the desktop's accessibility tree, plus OCR of a screenshot when a page exposes nothing (Chrome). `screen.describe`
  uses the vision model only for pictures. Works on Wayland (GNOME): screenshots through the screenshot portal.
- Hands: `screen.click` (by name, spoken names like "plus" work; accessibility action first, then the pointer), `screen.type`,
  `screen.scroll`, `screen.key`, and `window.list / focus / close / minimise / maximise`. Every action re-reads the screen
  and says whether anything changed (or whether the expected text appeared), so Riya never claims success she did not see.
- Voice: "what's on my screen", "read this page", "click Log in", "type hello into the search box", "scroll down",
  "close this window", "switch to Chrome", "press enter". Multi-step interface jobs go to the agent, which now gets the whole
  screen/window tool set whenever the goal is about an app or window.
- Sound (`sound.*`): list and switch speakers/headphones/Bluetooth and microphones, volume per app, mute the microphone,
  record N seconds, play a file, speak text to a file. "list audio outputs", "switch to headphones", "mute the mic",
  "record five seconds". Windows and macOS backends are included.
- Local devices (`devices.*`): "what's plugged in" (USB, drives, cameras, phones over adb, Bluetooth devices with battery),
  mount / unmount / eject drives (asks first; never the system drive).
- Build unlimited tools: when no tool fits, the agent writes a small Python tool (`forge.create_tool`), it is tested in a
  sandbox (no network and no writing unless declared, time and memory limits), registered as `mine.<name>` for this and every
  later goal, and asks for approval on its first real run. `riya tools mine` lists them.

# v1.5.3 Hears you faster, and in the right language

Fixed
- "Riya, play Talwinder on YouTube" was weakly guessed as Malayalam, written in
  Hindi script and answered in Bengali. Another language now has to be clearly
  recognised (Hindi clearly ahead of English, any other language very sure);
  otherwise it is English.
- "Riya, close." was refused as too short; "close", "stop", "bye" are now always
  taken as goodbyes.
- Indian English was often taken for Hindi ("Riya, what's my favourite colour"
  was written in Hindi script, translated as "the capital of Japan" and answered
  in Hindi). Commands are now read as English first; only when that reading is
  unsure is the language checked and another one tried.
- "What is my favourite colour?" is answered straight from what you told Riya
  ("Your favourite colour is blue."), instantly and without the model rambling.
- Reading a command took 6-8 s: an extra speech-model pass ran only to see whether
  a command followed "Riya". The wake listener already knows, so that pass is gone.

# v1.5.2 Spoken answers stay fast

Fixed
- Recalling memories loaded a small model onto the graphics card, which pushed
  part of the answer model off it: on a 4 GB card answers became several times
  slower. Memory lookups now run on the processor (about 0.1 s).

# v1.5.1 Speech models stay put

Fixed
- Speech models now live in ~/.riya/models/whisper and load from there without
  asking the internet first. They used to sit in a shared download cache that
  disk cleaners empty, so Riya re-downloaded half a gigabyte (and could hang
  doing it) after a restart.

# v1.5.0 Riya looks things up, remembers you, answers faster, in your language

Added
- The internet: questions that need fresh or factual answers ("who is the prime
  minister of India", "price of bitcoin", "latest news about ISRO", "search for
  ...") are searched (DuckDuckGo, Wikipedia, news headlines; Brave or SearXNG if
  you set `config web.brave_key` / `config web.searxng_url`), the top pages are
  read, and the answer is spoken with the sites shown in the popup ("From:
  wikipedia.org, bbc.com"). When the quick model says it doesn't know, Riya looks
  it up instead of saying so. The agent gets `web.search` and `web.read` too.
  Offline mode refuses the internet with a plain message.
- Learning: "remember that my favourite colour is blue", "my name is ...", "I like
  ..." are kept and used in answers ("what is my favourite colour"). "What do you
  know about me" lists them; "forget ..." removes them. Useful web answers are kept
  with their source and date.
- Answers appear word by word as they are written and are spoken a sentence at a
  time, so the first words come in about a second instead of after the whole
  answer.
- Long tasks: after 60 seconds Riya says it is still working, carries on in the
  background, and tells you (notification and voice) when it is done. Each step
  is shown in plain words ("Searching the web for ...", "Reading bbc.com").
- Every language: speak (or type) in Hindi or any other language and Riya answers
  in that language, with a voice for it when one exists (`riya setup languages`
  downloads the speech model and voices, showing sizes first; a missing voice is
  fetched the first time it is needed). Commands like the weather work in any
  language too.

Fixed
- Hindi was written in Urdu script, and Hindi words were not counted as words
  (so a Hindi request was refused as "a fragment").
- Runs that did not finish were recalled as advice and confused the next run.
- Speech models could hang while downloading on some networks.

# v1.4.3 "Riya, play <song>" plays it; the popup closes properly

Fixed
- "Can you play music on YouTube? ... Riya? Riya." (the speech model repeated
  itself) went to the agent, which pressed the media key four times. Repeated
  sentences, "can you", "please" and a trailing "Riya" are tidied away first.
- After an answer the popup kept listening (a playing video kept it busy). It now
  says "Anything else? Closing in 8 s", unclear sound just closes it, and "bye",
  "thanks" or "that's all" anywhere in a short sentence closes it with "Bye!".
- A close button (✕) on the popup, and live progress while it works
  ("Searching the web", "Working on it... 12 s  (Esc to stop)").

Added
- "Play <song>", "play <song> on YouTube" and "open YouTube and play <song>"
  start the first YouTube result straight away (falls back to the results page
  when YouTube cannot be reached). "On" heard glued to the word before it
  ("takon YouTube") no longer sends the request to the slow agent.

# v1.4.2 Small talk answers again

Fixed
- "How are you" showed "I could not do that: ... missing 1 required positional
  argument" instead of answering: the new instant replies were called the wrong
  way by the popup. A test now runs them exactly as the popup does.
- "Bye" (and "goodbye", "see you") closes the popup instead of being asked to
  say it again.

# v1.4.1 Fixes from the first real use of the voice assistant

Fixed
- Saying just "Riya" (and waiting) now wakes it. On its own the small wake
  model hears "Riya" as "Korea" or "area"; when such a look-alike opens what was
  said, the full speech model now gives a second opinion on the first 2.5 s.
  Look-alikes in the middle of a sentence are still ignored.
- "How are you" answered "Done.": losing focus closed the popup and cancelled
  the request before the answer came. Losing focus no longer cancels anything
  (Esc still does), and a busy daemon no longer makes the popup vanish.
- A quiet laptop microphone lost most of a sentence to the voice filter, leaving
  one word ("video"). Speech is now brought up to a normal level first and the
  filter is less strict.
- "Open Slack", "open Chrome", "launch VS Code": any installed app can be
  opened by name (app menu entries on Linux, Start menu on Windows, .app on
  macOS), forgiving small mishearings. Only real app entries are ever launched.

Added
- Small talk ("how are you", "hello", "thank you", "what can you do") is
  answered at once, and plain questions get one short spoken answer from the
  small local model, which is kept loaded so it replies in seconds.
- Voice requests that do go to the agent skip the extra self-check call.

# v1.4.0 Say "Riya" and it opens

Added
- An always-on, fully offline wake word inside the daemon. A loudness gate keeps
  the recogniser idle in silence (a Vosk keyword grammar with look-alike words, so
  "Korea" or "area" are not mistaken for "Riya"); "Riya", "Hey Riya" and the
  "Rhea" mishearing wake it. The microphone follows the system default through
  PipeWire/PulseAudio/ALSA recorders on Linux and sounddevice on Windows and macOS,
  is reopened after a device change or sleep, and `riya wake pause` closes it
  completely. Audio is kept in memory for the length of one request and dropped;
  nothing is ever written to disk. `riya wake status|pause|resume|sensitivity|test`.
- The popup: a small rounded window at the bottom centre of the screen, always on top,
  light or dark with the system theme, plain text: what it is hearing, the steps,
  the answer, and Approve / Reject buttons for anything that needs a yes (or say
  yes or no). A chime plays on wake; RIYA answers aloud (Piper). Follow-up requests
  work for 8 seconds without saying "Riya" again; Esc or clicking elsewhere closes
  it. You can always type, to ask or to correct what it heard. GTK 3 on Linux (through
  XWayland so it can place itself and stay on top), Tk on Windows and macOS.
- A hotkey (default Super+R) that opens the popup with a text box: `riya popup
  --install-hotkey` registers it as a GNOME custom shortcut; on Windows and macOS
  the daemon registers it itself.
- Commands are recorded properly. Recording runs from the instant the wake word is
  heard, with the last 1.5 seconds kept, so what you say in the same breath
  ("Riya open YouTube and play lofi music") is never lost; it waits for you if you
  pause after "Riya"; it ends after about 1.2 seconds of silence (WebRTC voice-activity
  detection checked against the room's noise), never while you are still talking.
- Recognition: faster-whisper base.en by default (`stt_model` setting), with the voice
  filter on and a prompt of common commands. RIYA never acts on a guess: fewer than two
  words, or low confidence, is answered with "Sorry, say that again?"; anything that
  changes something is shown as "I heard: ..." for a moment first.
- A fast path: volume, brightness, mute, battery, time and date, lock, screenshot,
  Wi-Fi and Bluetooth on/off, media keys, opening websites and everyday apps,
  YouTube and web searches, and the weather in any city run directly in well under a
  second with no language model. Everything else goes to the agent, on the smallest
  installed local model. New tool os.media_control.
- ~/.riya/voice.log: one line per voice turn (confidence, which path ran, timings,
  the transcript); never audio.
- The phone app starts listening as soon as it is opened, once the browser has been
  allowed the microphone. A browser tab cannot listen for "Riya" in the background;
  always-on wake word on Android needs a native app, which is the next step.

Changed
- Version 1.4.0. webrtcvad-wheels joins the `voice` extra.

# v1.3.1 RIYA stands on its own

Changed
- RIYA no longer mentions, depends on, or borrows from any other product. The
  MCP catalogue entry and key variable for another vendor's service are gone;
  the README, CHANGELOG and docs describe RIYA's features in RIYA's own words.
- The approvals feature (holds, change history, undo) is now plainly named
  Approvals: module `riya.approvals`, class `Approvals`. The commands
  (`riya approvals`, `riya changes`), files (holds.json, changes.jsonl) and
  settings are unchanged, so nothing needs migrating.
- Choosing a local model no longer prefers models by nickname. RIYA picks the
  model `riya setup local` installs (qwen3.5), then known families (qwen,
  llama, gemma, phi, mistral, deepseek), and only uses an unknown custom tag
  when nothing known is installed.
- Catalogue: 68 MCP servers.

Added
- A test that fails if another project's name appears anywhere in the source,
  docs, tests, README or CHANGELOG.

# v1.3.0 Use RIYA from your phone

Added
- `riya phone` serves a phone web app from the daemon on your Wi-Fi (its own
  port, 8723 by default; the rest of RIYA stays on 127.0.0.1) and prints a QR
  code and a 6-digit pairing code. The phone scans once, pairs, and keeps a
  long-lived device cookie (HttpOnly, SameSite=Strict, Secure over HTTPS).
  Pairing codes work once, expire in 5 minutes, and five wrong guesses lock
  that address out for 5 minutes. Only a hash of each phone's token is stored;
  `riya phone list|revoke <id>` (also in `riya devices`) cuts a phone off at once.
  HTTPS with a self-signed certificate is the default (browsers need it for the
  microphone and for installing the app); `--http` turns it off.
- The phone app: installable (manifest, service worker, offline shell), calm and
  text first. Chat with RIYA that streams the steps of each goal, answers
  approvals mid-goal, and speaks the reply with the phone's own voice; a big
  hold-to-talk button that records in the browser, uploads the clip to the laptop
  (5 MB limit) and transcribes it with the local speech model (PyAV or ffmpeg
  decode); optionally also speaks the reply on the laptop. Approvals
  (approve/reject holds), Changes with undo, Automations (run now, pause,
  resume), Devices, and Quick tiles: volume up/down, mute, lock, battery, and a
  live screenshot of the computer.
- `riya phone --anywhere`: for use away from home. Off by default and says so.
  Uses Tailscale (`tailscale serve`, a real HTTPS name) if it is installed and
  signed in, otherwise a Cloudflare quick tunnel; the official `cloudflared`
  binary is downloaded to ~/.riya/bin only after you say yes. Pairing is still
  required.
- Devices page of the web UI has the phone toggle, pairing code and revoke buttons.
- docs/Phone.md: using the phone app, and running RIYA inside Termux on Android.
- qrcode joins requirements.txt.

Fixed
- The phone server reads every request body before answering, so a refused
  request can no longer corrupt the next one on a kept-alive connection.

# v1.2.1 Voice approvals

Added
- The voice loop now handles approvals by voice. "What's waiting" reads the
  pending holds in plain words; "approve" (newest), "approve the first one",
  "approve all" or a bare "yes" (only when something is waiting) runs them;
  "reject" / "deny" / "no" turns them down; "undo the last change" puts the
  most recent undoable change back. While `riya voice` runs, a new hold is
  announced aloud as soon as it appears, including holds from the daemon,
  automations, MCP clients and other devices.

Fixed
- test_timeout_rejects_slow_tool failed on a slow macOS runner (0.187 s against
  a 0.15 s ceiling). The slow tool now sleeps 2 s against a 0.2 s limit, so the
  assertion has a wide margin and is unchanged in meaning.

# v1.2.0 Connect everything: MCP catalogue, 200+ service connectors, vault, approvals, automations, devices

Added
- MCP catalogue: 68 well-known MCP servers (filesystem, git, GitHub, GitLab,
  fetch, memory, Playwright, Puppeteer, SQLite, Postgres, MySQL, MongoDB, Redis,
  Slack, Discord, Telegram, Gmail, Google Drive/Calendar/Sheets, Notion, Linear,
  Jira/Confluence, Sentry, Stripe, Cloudflare, AWS, Azure, GCP, Kubernetes,
  Docker, Vercel, Netlify, Supabase, Firebase, Figma, Obsidian, Home Assistant,
  Spotify, Brave/DuckDuckGo search, Zapier, n8n and more), each with
  its npx/uvx/docker command, keys and arguments. `riya connect mcp catalog
  [search]`, `riya connect mcp install <name>` (asks for keys, stores them in
  the vault, starts the server, lists its tools), `riya connect mcp
  status|restart`. Installed servers start with the daemon, are pinged every 30
  seconds and restarted when they die. Their tools join the agent's shortlist.
- Service connectors: a declarative spec (base URL, auth
  style, resources with list/get/create/update/delete, pagination, rate limit)
  and one engine that turns every spec into tools with full CRUD. 213 specs
  (208 with tools, 1,138 operations) across source control, CI/CD, hosting,
  cloud, databases, identity, payments, commerce, chat, email, docs, project
  management, CRM, support, on-call, observability, analytics, feature flags,
  AI APIs, search, smart home, media, social, finance and public sandbox APIs.
  `riya connect providers [search]`, `riya connect add <provider> --token ...
  [--set subdomain=acme] [--as name]`, `riya connect test <name>` (a real read).
  Your own specs: JSON/YAML in ~/.riya/providers/.
- `riya connect openapi <url-or-file>` imports any OpenAPI 3 (or YAML) document
  as a provider; tested against the live Swagger Petstore.
- Secrets vault: OS keyring first, else an encrypted file (Fernet; key in the
  keyring, or derived from RIYA_VAULT_PASSPHRASE with scrypt, or a 0600 key
  file). `riya secrets list|set|rotate|remove` never prints a value. Values are
  scrubbed from the audit log, change history, holds and errors. Each connector
  only reaches its own entries. cryptography joins requirements.txt.
- Approvals: every connector write is classed read/write/destructive,
  previewed as old -> new where the API lets RIYA read the current state,
  recorded in `riya changes` (with the old values) and undoable: updates are
  put back, creations deleted, deletions recreated. Where nobody can be asked
  (daemon, automations, MCP clients, other devices) a dangerous call becomes a
  hold instead of being refused or run: `riya approvals [approve|deny <id|all>]`,
  by voice ("approve"), or in the web UI.
- Automations: `riya auto add NAME --trigger every:N | cron:... | file:PATH[::glob]
  | webhook | poll:TOOL[@key] | site:URL` with a goal or a fixed tool chain
  ({event.x} templating), `list|run|remove|log`. Results are logged, notified
  and optionally spoken. Webhooks are `POST /hook/<name>?token=...` on the daemon.
- Devices: RIYA instances pair with a one-time code, then run goals or tools on
  each other (`riya devices code|add|list|scan|run|tool|info|phone`). Requests
  are HMAC-SHA256 signed with replay and clock-skew checks; anything dangerous a
  peer asks for becomes a hold on the receiving device. `riya daemon --lan`
  listens beyond this machine and answers discovery. Phone bridge through KDE
  Connect and ADB (ping, share, SMS, battery, screenshot, tap, type, open app).
- `riya mcp serve` (stdio, or `--http [--port N]` with a bearer token) exposes
  every RIYA tool plus `riya_do` to Claude Desktop/Code or any MCP client.
  Dangerous tools are held for approval on this computer, never run silently.
- Local web UI, served by the daemon on 127.0.0.1 (`riya ui`): Connections
  (catalogue, connect with a key, test, tools), Approvals, Changes with undo,
  Automations, Devices and Chat. Calm, text first; login by one-time token link
  to a SameSite=Strict cookie, and state-changing requests need our own header.
- docs/Connectors.md is generated from the catalogues and checked by a test.

Changed
- Version bumped to 1.2.0. Non-interactive confirm callbacks may return a hold
  id; the agent loop tells the model "held for approval".
- Fixed: the connector DSL treated `name*:type` as a parameter literally named
  `name*`; a provider operation called `get` clashed with the raw-GET tool (now
  `raw_get`/`raw_request`).

# v1.1.0 Local first: RIYA is fully capable with no cloud and no API key

Added
- Local-first brain. Model choice is now a running Ollama model, then the
  bundled llama.cpp GGUF model. Cloud models (Anthropic, OpenAI, Groq,
  OpenRouter, Gemini) are used only when you switch them on
  (`config ai.cloud on`, RIYA_CLOUD=1 or `--cloud`), never silently, and a
  cloud key lying around changes nothing by itself.
- Offline mode (RIYA_OFFLINE=1, `config offline on` or `--offline`): a socket
  guard refuses every non-local connection, so no AI call, model download or
  stray library can reach the internet. Tools you explicitly ask for that
  declare the network capability (for example network.get) are the only
  exception. Tests prove connections, DNS lookups and `requests` all fail.
- `riya setup local` (offered on first start when no model exists): detects
  RAM, VRAM, CPU and OS; finds or installs Ollama (winget on Windows, the
  official script on Linux after a yes, brew on macOS); shows sizes and asks;
  then pulls a hardware-matched chat/tool model (qwen3.5 2b/4b, plus 8b as a
  planner on big machines), the small vision model moondream and the
  nomic-embed-text embedding model. `--plan` only shows the plan, `--gguf`
  downloads a GGUF through huggingface_hub for llama.cpp when Ollama cannot
  be used. `riya models` shows what is installed and what is missing.
- Reliable tool use with 2B-4B models: every turn is generated under a JSON
  schema (Ollama `format`), so the model can only answer "call this listed
  tool with valid arguments" or "final answer". Few-shot examples, a repair
  step for the rare bad reply, and tool shortlisting (the goal is embedded
  and only the top 12 tools are shown). A two-tier brain sends planning,
  checking and the summary to a bigger local model when one is installed
  (`planner_model` setting or RIYA_PLANNER_MODEL).
- Self-check: after changing things, the local model judges from the tool
  results whether the goal was really met and sends the agent back if not.
- Local senses. `riya setup voice` downloads faster-whisper tiny.en, a Vosk
  small model and one Piper voice. Offline speech recognition (faster-whisper
  or Vosk), an offline wake-word spotter for "Riya" (Vosk keyword grammar,
  runs continuously and only wakes the full recogniser when it fires), offline
  neural speech with Piper (`riya speak --out file.wav` writes a WAV),
  pyttsx3 and the OS voice as fallbacks. New tools os.screen_describe,
  os.find_on_screen and os.click_on_screen use the local vision model on a
  screenshot (clicking is gated as input:control and confirmed).
- Local knowledge: memory recall uses local embeddings when Ollama has
  nomic-embed-text (pure-Python TF-IDF otherwise). `riya index <folder>` and
  `riya ask "<question>"` search and answer over your own files with the
  local model, citing the files; nothing leaves the machine.
- Skills: `riya skill save <name>` stores the successful steps of the last
  run; `riya skill run <name> [key=value]` replays them through the normal
  safety checks, and if a step fails the agent repairs the routine and the
  fix is saved as the next version.
- New config keys: ai.cloud, offline, planner_model.

Changed
- Version bumped to 1.1.0.
- Cloud providers need ai.cloud on; naming one explicitly without it is an
  error that says how to turn it on. Offline mode overrides everything.
- With no model installed the error now points to `riya setup local`.

# v1.0.0 RIYA becomes a Jarvis: it thinks, acts on your computer, listens and connects

Added
- Brain: cloud model backends behind the existing ModelBackend interface,
  over plain HTTP with native tool calling. Anthropic Messages API
  (default claude-sonnet-5-5, fast tier claude-haiku-5-5), any
  OpenAI-compatible endpoint (OpenAI, Groq, OpenRouter, Ollama at
  http://localhost:11434/v1) and Google Gemini. Keys come from env vars
  (ANTHROPIC_API_KEY, OPENAI_API_KEY, GROQ_API_KEY, OPENROUTER_API_KEY,
  GEMINI_API_KEY) or the keyring/0600 secret store (`riya brain key
  <provider>`); never from config.json. Auto-pick: a configured cloud key,
  else a running local Ollama, else the local GGUF model. The local backend
  gets a JSON-in-text tool protocol so it can still drive tools offline.
  New config keys: ai_provider, ai_model, ai_base_url.
- `riya do "<goal>"` (also `do ...` in the shell and `/do ...` in chat): an
  autonomous agent loop that plans, calls tools, observes, verifies
  changes with a read-only check, retries failures, and stops at a step
  budget with an honest summary. Live step log, append-only audit log
  (~/.riya/audit.jsonl, secrets redacted, `riya audit`), and the memory
  subsystem for recalling facts and saving outcomes.
- Safety: every side-effecting tool still goes through SafetyPolicy.
  Dangerous tools are confirmed first. An explicit `autonomous` setting
  (config, RIYA_AUTONOMOUS=1 or --autonomous) approves them automatically
  but a never-allowed list (wiping disks, mkfs, format, rm -rf /, ...) is
  enforced before anything runs and inside os.run itself.
- Voice: `riya voice` is a hands-free loop (wake word "Riya", configurable
  with the wake_word setting or --wake; optional push-to-talk hotkey with
  --ptt). Speech to text: faster-whisper, else Vosk, else
  speech_recognition. Text to speech: pyttsx3 (SAPI / NSSpeech / espeak),
  optional edge-tts, with a no-install fallback to PowerShell speech, say,
  spd-say or espeak. The placeholder `speak` command now really speaks.
  Spoken confirmations for dangerous actions. Install with
  `pip install "riya[voice]"`; without it RIYA starts and explains how to
  enable voice.
- OS control tools (os.*) with Windows (PowerShell, ctypes, winreg, WMI,
  netsh, winget), Linux (gsettings, nmcli, bluetoothctl, pactl,
  brightnessctl, xdotool, wmctrl, systemctl, cron) and macOS (osascript,
  networksetup, pmset, launchctl, brew) backends: volume, mute, brightness,
  Wi-Fi, Bluetooth, power, theme, wallpaper, displays, windows, startup
  apps, services, environment variables, registry, gsettings, packages,
  clipboard, notifications, screenshots, keyboard and mouse (pyautogui,
  input:control, confirmed), scheduled tasks, network info, battery, plus
  the always-confirmed os.run escape hatch.
- Connect anything: an MCP client (stdio and streamable HTTP, tools/list
  and tools/call) whose tools become RIYA tools; a REST connector that
  cannot leave its base URL; Home Assistant (states and services, with
  locks/alarms/covers/scripts on a separate confirmed tool); MQTT and
  serial devices (optional paho-mqtt / pyserial). `riya connect
  mcp|http|homeassistant|mqtt|serial add`, `list`, `remove`, `test`.
  Auth values live in the OS keyring when available, else a 0600 file.
- `riya daemon`: runs in the background with a local-only HTTP API
  (127.0.0.1, random port, random bearer token in ~/.riya/daemon.json,
  Host header checked), used by the CLI and the voice loop, with a
  scheduler (`riya schedule add NAME --every MIN | --cron "..." GOAL`).
  Unattended scheduled goals can not confirm dangerous actions, so they
  decline them unless the schedule is marked autonomous.
- `riya autostart on|off|status`: Windows Startup-folder launcher, Linux
  systemd --user unit, macOS LaunchAgent.
- Optional dependency groups: riya[voice], riya[connect], riya[all].
  requests joins requirements.txt as a core dependency.

Changed
- Version bumped to 1.0.0.
- `speak` speaks instead of printing.
- Built-in tools without an input schema now expose their handler's
  signature to the model, so it can fill in the arguments.

# v0.9.13 Fix leaked approval from a failed app.close preview

Fixed
- Critical: app.close's dry-run preview grants a scoped one-shot
  approval so its own SafetyPolicy-gated dispatch can go through, but
  if that dry-run dispatch fails before ever reaching
  SafetyPolicy.check() (a disabled tool, an exceeded max_calls cap),
  the grant was never consumed by ApprovalStore.consume() and nothing
  revoked it. Declining the subsequent confirmation prompt then left
  the leaked approval in place, so a LATER turn would find app.close
  already approved and execute it for real with zero confirmation.
  ChatService._maybe_route_tool_call now revokes any still-unconsumed
  one-shot approval from a failed preview dispatch, mirroring the
  same guard already used for the real execution's approval.
- tests/ai/test_chat.py's make_close_tool() test double was literally
  named "app.close", which unintentionally triggered the same
  special-cased dry-run preview branch and made its dry-run dispatch
  fail silently (the test handler doesn't accept dry_run), so those
  tests no longer exercised what they appeared to. Renamed the test
  double to "test.dangerous_tool"; the real app.close tool is
  unaffected.

# v0.9.12 Final review fixes

Fixed
- Critical: a dangerous tool's one-shot approval was granted before
  execute_tool() ran, but execution can fail for reasons that never
  reach SafetyPolicy.check() (a disabled tool, an exceeded max_calls
  cap) — leaving the approval unconsumed and letting a LATER turn
  skip confirmation entirely. ChatService._maybe_route_tool_call now
  revokes any still-unconsumed one-shot approval when execution
  fails, including when a TypeError is caught defensively (see
  below).
- Critical: app.close matched far more processes than its
  confirmation prompt disclosed — cmdline substring matching was
  used unconditionally (measured on a real machine: "code" matched
  36 processes, "chrome" matched 31), and nothing excluded RIYA's own
  process or its ancestors. close() now matches process names first,
  falling back to command lines only when no name matches; always
  excludes the current process and every ancestor; and gained a
  dry_run parameter that previews matched processes without sending
  any signal. ChatService now runs that dry run before confirming
  app.close specifically and shows the match count/names in the
  prompt.
- Critical: routing to any of the 15 default-registered tools that
  have no input_schema could raise TypeError out of
  ChatService.send()/.stream() (e.g. the model routing app.launch
  with a plausible {"name": ...} argument collides with
  execute_tool's own first positional parameter), violating the
  "routing never raises" contract. The dispatch call is now wrapped
  in a targeted try/except TypeError that fails safe like every other
  routing path in this method.
- The schema-ordered positional-argument dispatch in
  _maybe_route_tool_call had a latent bug: it skipped missing
  interior keys when building positional args, which could shift a
  later argument's value into the wrong parameter slot (surfaced once
  app.close's schema grew a third property, dry_run). Dispatch now
  only takes a contiguous prefix of present keys positionally; every
  key at or after the first gap is passed as a keyword.
- application.py's close() only caught ProcessLookupError around
  os.kill(); a PermissionError on one process would abort the loop
  and lose results already gathered for earlier processes. Added an
  explicit except PermissionError.
- ChatCommand.run() permanently overwrote confirm on whatever
  ChatService it was given, including the process-wide memoized
  singleton from get_chat_service() — leaking an input()-blocking
  callback into any later non-interactive caller in the same
  process. run() now saves and restores the previous confirm in a
  finally block, scoping the mutation to its own execution.
- Removed an unused ToolResult import in tests/ai/test_chat.py.

Changed
- ChatService's confirm callback contract is now
  confirm(tool, arguments, preview=None) instead of
  confirm(tool, arguments) — preview is populated only for app.close
  today; every other tool passes preview=None. ChatCommand._confirm
  displays it when present.
- ToolRouter's grammar-constrained routing call now includes each
  tool's name, description, and input_schema properties in the
  system message, so the model has argument key names to route
  against instead of guessing blind — the direct cause of the
  app.launch TypeError above.

Testing
- Added tests/ai/test_routing_integration.py: the first test to
  exercise the actual default-registered tool set
  (riya.ai.api.get_tool_service()) through actual ChatService routing
  with a real SafetyPolicy, rather than a hand-built registry/tool
  double. Covers declining and approving app.close (checking the
  preview mentions a process count), routing to app.launch with a
  {"name": ...} argument without raising, and confirming a failed
  execution leaves no leaked approval.

Documentation
- docs/AI.md: softened the claim that routed arguments are validated
  against a tool's input_schema — true only for tools that actually
  have one (today, only app.close); schema-less tools rely on the
  defensive TypeError catch above instead. Removed two now-false
  sentences claiming model-driven tool calling "is not implemented",
  left over from before this feature existed; the !tool section now
  cross-references the model-driven routing section below it.
  Documented app.close's name-first matching, self/ancestor
  exclusion, dry_run preview, and the confirm(tool, arguments,
  preview=None) contract change.

# v0.9.11 Model-driven tool calling, wired into chat

Added
- The interactive chat command now wires a real, argument-aware
  confirmation prompt ("Allow app.close(name='code')? [y/N]") into
  ChatService, completing the model-driven tool-routing feature
  (routing: v0.9.7, app.close: v0.9.8, ChatService integration:
  v0.9.9, default registration: v0.9.10). get_chat_service() builds a
  ToolRouter from the real backend; non-interactive callers get
  routing with no confirm configured, which per design never executes
  a dangerous tool without one.

Documentation
- docs/AI.md: new "Model-driven tool routing" section.

# v0.9.10 Default tool registration

Fixed
- get_tool_service() built a bare ToolService() with nothing
  registered and no SafetyPolicy configured — meaning even with
  routing wired up (previous task), there was nothing for the model
  to route to, and no confirmation gate for it to run through. Now
  registers app.launch/open/exists/which/close,
  process.list/get/exists, and the system.* tools, backed by a real
  SafetyPolicy(). Deliberately excludes process.kill (only reachable
  via app.close, which resolves names instead of exposing raw PIDs
  to route to), shell.*, and filesystem/network/package/workspace
  tools.

# v0.9.9 ChatService tool routing

Added
- ChatService gains optional router/confirm constructor parameters
  and _maybe_route_tool_call(), tried after the existing !tool and
  remember shortcuts. A non-null routing decision validates its
  arguments against the tool's input_schema, and for a dangerous tool
  with no standing approval, calls the new argument-aware confirm
  callback before pre-authorizing a one-shot ApprovalStore entry and
  delegating execution to the existing, UNMODIFIED
  SafetyPolicy.check()/ToolExecutor path (see this task's design
  spec for why SafetyPolicy.check() itself could not change: its
  single-argument confirm(tool) shape is pinned by
  tests/tools/test_v0815_confirmation.py). Routing failure, an
  unrecognized tool name, or schema-invalid arguments all fail safe
  to the normal conversational reply. Both new parameters default to
  None and change nothing for existing callers.

# v0.9.8 app.close tool

Added
- ApplicationLauncher.close(name, force=False) in
  riya/tools/builtin/application.py: closes running processes whose
  name or full command line contains `name` (case-insensitive),
  reusing the same psutil/os.kill primitives process.py's
  ProcessTool.kill already uses. Matching checks both proc.name() and
  proc.cmdline() because many real processes (interpreted scripts,
  Electron-based apps, etc.) don't carry the user-meaningful name in
  their OS process name alone. Registered as a new dangerous,
  approval-gated app.close tool in create_application_tools(), the
  only builtin application tool with a real input_schema (the others
  have none) since it is the tool the model-driven router most needs
  to constrain argument shape for.

# v0.9.7 Tool router

Added
- riya.ai.router.ToolRouter: grammar-constrained routing from a chat
  message to a tool decision (or None), using LlamaGrammar.from_json_schema
  so the model's output is always syntactically valid JSON. Verified
  live that grammar constraints fix syntax but not judgment (the model
  will still route a plainly conversational message to a tool it
  shouldn't) - this module never decides on its own whether an action
  is safe, only what the model would like to do; confirmation (a later
  task) is the actual safety boundary. Supports route_fn injection for
  testing without a real model, mirroring MockModelBackend's role for
  ChatService.

# v0.9.6 Real-model verification and fixes (v0.9 — Local AI, closeout)

v0.9.5 closed out the milestone against a mocked backend. This release
downloads and runs a real GGUF model (Qwen2.5-0.5B-Instruct) end to end
through the actual CLI — model download/store/list/remove, model load,
and interactive chat — and fixes what that exposed. All of it was invisible
to the existing suite because every AI test ran against MockModelBackend.

Fixed
- Chat generation ran to `max_tokens` on almost every turn instead of
  stopping at the end of a reply: `ChatService` built a hand-rolled
  `"User: ...\nAssistant:"` text prompt and called raw completion, but an
  instruction-tuned model was never trained on that format and had no
  reliable signal for where its turn ended, so it just kept generating
  plausible continuation text — confirmed live against a real model as
  ~2000 characters of repeated filler for a "one short sentence" question.
  `ChatService` now calls a new `ModelBackend.chat()`/`.stream_chat()` pair
  that uses `llama_cpp.Llama.create_chat_completion()` with the model's own
  embedded chat template (`ai/backend.py`, `ai/backends/llama_cpp.py`,
  `ai/manager.py`, `ai/chat.py`, `ai/conversation.py` gains `to_messages()`,
  `ai/context.py` gains `trim_messages()`). `generate()`/`stream()` remain
  as a lower-level raw-text completion API and are no longer what
  `ChatService` uses.
- `GenerationConfig` never set `stop` or `repeat_penalty`, so llama-cpp-python
  used its own defaults of `stop=[]` and `repeat_penalty=1.0` (no penalty at
  all) for every call, contributing to the same runaway/repetitive output.
  Added both fields (`stop: tuple[str, ...] = ()`, `repeat_penalty: float =
  1.1`, the latter matching llama.cpp's own CLI default) and threaded them
  through `LlamaCppBackend` (`ai/generation.py`,
  `ai/backends/llama_cpp.py`).
- `ChatService.send()`/`.stream()` recorded only the assistant's reply for
  the `!tool ...` and `remember that ...` shortcut paths, never the user's
  own message — `stream()` recorded neither. A conversation containing one
  of these shortcuts silently lost what the user actually typed, and left
  two assistant turns back to back with no user turn between them. Found by
  asking a real model "what did I just ask you to remember?" after a
  `remember that ...` turn — it had nothing to answer from. Both methods now
  always record the user's message before the (possibly canned) reply
  (`ai/chat.py`).
- `ModelStorage.store_from_url(url, name=...)` saved the downloaded file
  under a filename derived from the URL while only recording the given
  `name` in a metadata dict that `list_models()`/`get()`/`remove()` never
  consult (they discover models by filename via `ModelDiscovery`). A
  caller-supplied name was therefore silently unusable — `model download
  <url> my-model` would list and require removal under the URL's filename,
  not `my-model`. Found via `model download`/`model remove` through the real
  CLI. Fixed to save under `{name}{suffix}`, matching
  `store_from_path()` (`ai/storage.py`). No test had covered
  `store_from_url()` at all.
- `tests/ai/test_inference.py` and `tests/ai/test_real_streaming.py` pointed
  at `models/<file>.gguf`, but `ModelStorage`'s real layout is
  `models/storage/<file>.gguf` — the path predates that subdirectory being
  introduced, so both tests silently skipped ("Real GGUF model not
  available") in every environment, including ones with a correctly stored
  model. Fixed the path; both now actually run and pass against a real
  model instead of skipping.
- Running the test suite could silently wipe and pollute a user's real
  `~/.riya/memory/memories.json`: `tests/ai/test_memory_integration.py` and
  several `tests/ai/test_chat.py` cases construct a bare
  `MemoryIntegration()`, which defaults to the real on-disk
  `MemoryManager()`, and one of those tests calls `memory.clear()` first.
  The isolation fixture that prevents this already existed for
  `tests/memory/` but was never applied elsewhere. Moved it to a top-level
  `tests/conftest.py` (autouse) so every test directory is covered; removed
  the now-redundant `tests/memory/conftest.py`.

# v0.9.5 Memory, Tools, Hardware & Release Prep (v0.9 — Local AI)

Added
- Memory integration: ChatService recalls relevant memories into context on every turn, and remember that ... / remember: ... messages store a new memory explicitly (ai/memory_integration.py, ai/chat.py).
- Tool integration: !tool <name> <args...> messages execute a registered tool and inject the result into the conversation instead of calling the model (ai/tool_service.py, ai/tools.py). This is explicit, user-typed invocation, not model-driven tool selection — sophisticated autonomous tool-calling is deferred to v1.0 per the milestone notes.
- ai and model CLI commands wired up end to end (commands/ai.py, commands/model.py).
- Tokenizer support for prompt/context token counting (ai/tokenizer.py).
- Model service layer tying registry, manager, and backend together (ai/model_service.py).
- Hardware detection (CPU/GPU) and resource monitoring (RAM/CPU/GPU usage) (ai/hardware.py, ai/resources.py); GPU detection is NVIDIA-only (torch/nvidia-smi).
- Performance metrics: model load time, prompt/generated tokens, tokens/sec, inference latency, now recorded by LlamaCppBackend into DEFAULT_METRICS and surfaced in ai stats (ai/metrics.py, ai/backends/llama_cpp.py, commands/ai.py).
- Model storage, cache, and download subsystems completed (ai/storage.py, ai/cache.py, ai/download.py).
- ModelManager.restart() for explicit unload+reload of the active model.
- Automatic CPU fallback in LlamaCppBackend.load() if a GPU-configured load fails.

Fixed
- chat command now builds its ChatService via riya.ai.api.get_chat_service() instead of the old ai/factory.py path, so memory recall/storage and tool invocation actually work in the interactive chat command (previously wired and tested at the class level, but unreachable from the CLI).
- riya.ai.api.get_backend() now sets gpu_layers from has_gpu() (offload all layers if a GPU is detected, else CPU-only) instead of always defaulting to CPU-only.
- ChatService now reads riya.ai.config.ModelConfig (passed as settings) for default temperature/max_tokens/top_p and context length, instead of that config type being constructed nowhere in the runtime path.
- chat's streaming loop now catches KeyboardInterrupt mid-generation (prints "Generation interrupted." and returns to the prompt) instead of only handling Ctrl-C/Ctrl-D at the input line.
- Removed dead, broken snapshot()/ResourceSnapshot code duplicated into ai/metrics.py (referenced unimported names; would have raised NameError if ever called).
- Removed unused ai/factory.py (superseded by ai/api.py, not imported anywhere after the chat command switch).
- ModelConfig.gpu_layers validation now allows -1 (llama.cpp's "offload all layers" sentinel) instead of rejecting it.

Documentation
- Added docs/AI.md (architecture, backend API, configuration, memory/tool integration, CLI commands).
- Added docs/Hardware.md (hardware detection, resource monitoring, performance metrics, supported models).
- Added docs/Troubleshooting.md (error handling and recovery paths).

Tests
- Full test suite passing (1586 tests), including dedicated coverage for memory integration, tool service, hardware, resources, metrics, model service, the ai/model commands, GPU-load fallback, manager restart, and the memory/settings wiring in ChatService.

This closes out the v0.9 — Local AI milestone: model system, local inference, model management, AI interface (chat/conversation/memory/tools), and hardware/performance are implemented, wired together end to end through the CLI, and tested.

# v0.9.4 AI System Foundations
- Added model discovery support.
- Added model download subsystem foundation.
- Added model storage subsystem foundation.
- Added model cache subsystem foundation.
- Added model metadata support.
- Added model configuration support.
- Added model service layer.
- Added context management foundation.
- Added hardware detection foundation.
- Added resource monitoring foundation.
- Added model performance metrics foundation.
- Added tools subsystem foundation.
- Expanded AI module structure for future memory, hardware, tools, and performance features.

AI Architecture

- Separated model management responsibilities into dedicated modules.
- Added dedicated modules for storage, caching, discovery, metadata, resources, hardware, metrics, and tools.
- Continued separation between model management, inference, chat, and AI services.

Tests

- Full test suite passing.
- 1547 tests passing.
- Existing model, inference, generation, streaming, prompt, conversation, and chat functionality verified.

# v0.9.3 Chat Interface + Conversation Context

Added
- Interactive chat command
- ChatService for multi-turn conversations
- Conversation history
- Streaming AI responses
- /clear conversation reset
- /exit chat exit
- ModelManager integration
- llama.cpp chat generation
- Mock backend chat testing

Tests
- Full test suite passing
- Chat command tested manually
- Streaming tested
- Conversation context tested


# v0.9.2 Prompt Handling and Generation Configuration
Generation & Streaming

- Added GenerationConfig for configurable text generation.
- Added ModelResponse for structured inference results.
- Added configurable generation through the model manager.
- Added streaming generation API.
- Added real streaming support through llama.cpp.
- Added mock streaming backend for testing.
- Added streaming validation and error handling.
- Added generation and streaming tests.
- Verified real Qwen GGUF generation.
- Verified real Qwen GGUF streaming.
- Full test suite passing.

# v0.9.1
Local Inference System completed.

* Replaced the mock inference path with a real local inference backend.
* Added llama-cpp-python integration.
* Added LlamaCppBackend.
* Added GGUF model loading.
* Added local model generation.
* Integrated real inference with ModelManager.
* Added real local inference tests.
* Verified full test suite passes.

# v0.9.0
Model System Initialization.

* Added model abstraction.
* Added model registry.
* Added model configuration.
* Added model loading and unloading.
* Added model selection.
* Added model lifecycle management.
* Added model system tests.


# v0.8.41
Documentation
Integration testing
Release Done

# v0.8.40 
Tools Security Tests done

# v0.8.39
Parallel Tool Execution

# v0.8.38
Tool Executor completed

# v0.8.37
Tool middleware

# v0.8.36
Tool Lifecycle/hooks

# v0.8.35
Tool Dependency Injection completed

# v0.8.34
Tools Testing Done

# v0.8.33
Tools Pipelines

# v0.8.32
Tool Chaining added

# v0.8.31
Tool Outputs added

# v0.8.30
Tool Schema added

# v0.8.29
Tool Arguments added
*args and *kwargs

# v0.8.28
Memory Tool

memory.store
memory.get
memory.search
memory.delete
memory.list
memory.clear
memory.count
memory.exists
memory.update
memory.metadata
memory.export
memory.import

# v0.8.27
Package Tool

- Complete PackageTool implementation
- Package installation and uninstallation
- Package information and listing
- Package validation and data conversion
- Package registry management
- Dependency inspection and resolution
- Repository management and package search
- Package search and result formatting
- Update checking
- Version parsing and comparison
- Package locking
- Package freezing
- Python environment management
- Environment creation, deletion, opening and closing
- Entry-point management and execution
- Package cache management
- Package rollback and restoration
- Package manifest management
- Package help and status
- Package state validation and readiness checks
- Integration with the RIYA Tool Framework
- 133 package tools exposed through the Tool API
- Package tool metadata and safety classification
- Comprehensive PackageTool test coverage

# v0.8.26
Workspace Tool Creation
workspace.current
workspace.root
workspace.list
workspace.exists
workspace.create
workspace.open

# v0.8.25
Application Tool Created
app.launch — launch an executable/application
app.exists — check whether an executable is available
app.which — resolve an executable path
app.open — open a file/URL using the OS default application

# v0.8.24
Network Tool Creation
Foucsed on HTTP/HTTPS requests for now

# v0.8.23
System Info Tool
system.info
├── OS
├── hostname
├── architecture
├── Python version
├── CPU
├── CPU count
├── memory
└── current user

# v0.8.22
Process Tool
Controlled management over:
- process.list
- process.get
- process.exists
- process.kill

# v0.8.21
Shell Tool Built

# v0.8.20
FileSystem Tool
Allow Riya to access : 
exists, list, read, write, create dir, delete

# v0.8.19
Built-in Tool Foundation
Transition of tool fraework to actual RIYA Capabilites
Consistent way to be: 
- created
- identified
- categorized
- registered
- discovered
- executed

# v0.8.18
Tool Timeout

# v0.8.17
Error isolation Tested

# v0.8.16
Execution Limits checked

# v0.8.15
Confirmation Mechanism

# v0.8.14
Dangerous tool detection 

# v0.8.13
Tool Approval completed

# v0.8.12
Permission System added

# v0.8.11
List / Inspect / Execute
 Tool listing through the API
 Tool inspection
 Execution events
 Lifecycle history

# v0.8.10
Register / Enable / Disable / Remove
 State tracked on registration
 Enable and disable move state
 Removal is terminal
 Clear removes every tool

# v0.8.9
Tool Lifecycle
 Tool states
 Allowed transitions
 Lifecycle events
 Event listeners
 Listener isolation
 Event history

# v0.8.8
Tool Result Format
 Truthy results
 unwrap and unwrap_or
 Result serialization
 Tool name and duration on results

# v0.8.7
Tool Execution
 Handler errors become failed results
 Bad arguments become failed results
 Handlers may return their own result
 Batch execution

# v0.8.6
Tool Lookup
 require with a helpful error
 Sorted names
 Registry containment and iteration

# v0.8.5
Tool Discovery
 Find by category
 Find by tag
 Find by capability
 Combined filters
 Text search
 Category, tag and capability listings

# v0.8.4
Tool Registration
 Duplicate detection
 Deliberate replacement
 Batch registration
 All-or-nothing batches
 Registry clear

# v0.8.3
Tool Metadata
 Structured ToolMetadata
 Version, author, category
 Tags and capabilities
 Metadata on Tool
 Dictionary or object accepted
 Metadata serialization

# v0.8.2
Tools Definition done

# v0.8.1
Tool API done

Application / CLI / Agent
          │
          ▼
       Tool API
          │
    ┌─────┴─────┐
    ▼           ▼
 Registry    Executor

# v0.8.0
Tool Architecture done 

# v0.7.6
Memory release
 CLI commands
 Help entry
 Command tests
 Documentation
 Integration
 Release v0.7

# v0.7.5
Intelligence layer
 Embeddings
 Swappable embedder
 Cosine similarity
 Similarity retrieval
 Memory ranking
 Context selection

# v0.7.4
Memory lifecycle
 Expiration
 Expire on demand
 Expired memories hidden from reads
 Memory cleanup
 Memory limits
 Eviction by importance then age

# v0.7.3
Memory management
 Memory metadata
 Importance
 Tags
 Filter by tag
 Filter by importance
 Tag listing
 Backward compatible records

# v0.7.2
Memory search
 Deterministic text search
 Case-insensitive matching
 Partial text matching
 Memory type filter
 Non-string values searchable
 Single Memory record in models
 Single persistence layer in store

# v0.7.1
Memory operations
 Store memory
 Retrieve memory
 Update memory
 Delete memory
 List memories
 Search memories
 Clear memories

# v0.7.0
Memory foundation
 Memory API
 Memory records
 Memory IDs
 Memory timestamps
 Memory types
 Persistent storage

# v0.6.3
Workspace tests and documentation

- Workspace subsystem test suite: layout, config, environment,
  packages, init and the command line
- Tests guarding the subsystem boundaries
- README: workspaces, per-workspace settings, subsystem boundaries
- v0.6 complete

# v0.6.2
Workspace command line

- workspace registered as a core command
- workspace init, config, env and packages subcommands
- Help entry covering every workspace action

# v0.6.1
Workspace separated from the plugin system

- Workspace is a top-level subsystem, no longer an example plugin
- Removed the duplicate workspace plugin
- prompt, config resolver, config and cd now use riya.workspace
- Workspace layout module: standard directories, root marker, resources
- Workspace-local configuration
- Workspace-local environment variables
- Workspace-local packages bound to a riya.packages environment
- Workspace initialization for existing directories
- Per-workspace working directory memory
- Clear boundaries: workspace owns projects, packages owns packages,
  plugins owns the plugin system

# v0.6.0
Workspace system complete.

- Workspace creation
- Workspace deletion
- Workspace opening and closing
- Current workspace tracking
- Workspace detection
- Workspace listing and information
- Workspace metadata
- Workspace configuration
- Workspace root and standard directories
- Workspace initialization
- Workspace-local configuration
- Workspace lifecycle
- Complete workspace test suite
- Error handling
- Documentation and integration

# v0.5.17
v0.5 complete/release
Final testing

# v0.5.16
v0.5 integration and cleanup

# v0.5.15
Package manager documentation and help

# v0.5.14
Package manager error handling

# v0.5.13
Package manager testing

# v0.5.12
Package rollback

# v0.5.11
Package cache

# v0.5.10
Package validation

# v0.5.9
Package commands and executable entry points

# v0.5.8
Package environments

# v0.5.7
Package lock and freeze

# v0.5.6
Package versions and upgrades

# v0.5.5
Package search

# v0.5.4
Package repositories

# v0.5.3
Package installation and uninstallation safety

# v0.5.2
Dependency management

# v0.5.1
Package metadata and manifests

# v0.5.0
Package manager foundation

# v0.4.6
persist the current directory per workspace
Workspace-aware file operations
Workspace environment
Lifecycle polish + edge-case tests

# v0.4.5
woskpace directory persistence

# v0.4.4
Make config workspace-aware

# v0.4.3
config resolver added

# v0.4.2
Workspaces configuration done

# v0.4.1

Plugins you can build without writing any code
- plugin-new: build a plugin by answering questions, no Python and no restart
- plugin-add-command: add another command to a plugin you already built
- plugin-show: show what a plugin does
- Plugins are stored as plain data in ~/.riya/plugins/<name>/plugin.json
- Four step types: say, run, open, ask
- Placeholders: {1} {2} for typed words, {*} for all of them, {name} for a saved answer
- run steps execute the program directly instead of through a shell, so typed
  text stays a literal argument

Fixed
- help now lists plugin commands and user-created plugins; 15 commands
  (every plugin-* command and note) had no help entry at all
- help printed the same category heading twice
- A fresh install had an empty plugin registry, so no plugin registered any
  command, including plugin-manager, which owns plugin-install and
  plugin-list. plugin-manager is now enabled on first run
- Disabling a plugin left its commands behind unless its handlers were bound
  methods, so reloading failed with "command is already registered"
- plugin-reload called install() on an already-installed plugin, which does
  nothing; it now disables and re-enables
- The built binary shipped without the plugin system: riya.plugins.examples
  had no __init__.py, making it a namespace package that PyInstaller drops
- main.py discarded the exit code, so a failing check could not fail a build
- mkdir passed parent= instead of parents= to Path.mkdir and always failed
- version shelled out to git describe, which never works inside a binary

Build and packaging
- Windows, Linux and macOS binaries are uploaded as artifacts on every push,
  pull request and manual run; releases are published only on a v* tag
- prompt_toolkit was declared nowhere, so CI shipped a binary that crashed on
  launch; requirements.txt is now the single source of truth and pyproject
  reads it
- CI runs pip check, an import guard, the test suite, and then runs the binary
  it is about to publish
- Added --selftest, which verifies the plugin system loaded
- setup.sh and setup.ps1 create the virtualenv and install everything in one
  command
- .venv is no longer committed; a Linux virtualenv cannot work on Windows

# v0.4.0
Plugin added by users 
Reload, delete, list path for plugins

# v0.3.24
plugin command loading tests done
All tests done 
v0.3 completed

# v0.3.23
track plugin command ownership

# v0.3.22
better error handling and cleanup
plugin lifecycle & dependency tests

# v0.3.21
rollback on failed update

# v0.3.20
Update dependency safety

# v0.3.19
centralize plugin dependency installation
finished plugin version tracking
Version comparison added
Update version of plugin added plugin-update

# v0.3.18
added plugin-info: help for plugins

# v0.3.17
Automatic dependency installation
fixed plugin lifecycle refactor
dependency cycle detection
improved plugin-list output

# v0.3.16
API Hardening done

# v0.3.15
added error handling for plugins

# v0.3.14
Fixed and added find dependencies

# v0.3.13
added dependency api and checking

# v0.3.12
added plugin manager 

# v0.3.11
added workspace as plugin for our project
configured CLI prompt again

# v0.3.10 
added package manager plugin

# v0.3.9 
added Docker plugin

# v0.3.8
added json plugin

# v0.3.7
added HTTP/API Plugin

# v0.3.6
added ZIP/TAR creation and extraction
Archive plugin

# v0.3.5
added Network plugin

# v0.3.4 
added process and fixed git

# v0.3.3
added git plugin
Commands added: git-init
git-clone
git-status
git-status-short
git-log
git-log-all
git-show
git-diff
git-diff-cached
git-remote

git-branch
git-branch-all
git-branch-create
git-branch-delete
git-checkout
git-switch
git-switch-create

git-add
git-add-all
git-restore
git-restore-staged

git-commit
git-commit-amend

git-fetch
git-pull
git-push
git-push-upstream

git-merge
git-merge-abort
git-rebase
git-rebase-abort

git-stash
git-stash-pop
git-stash-list
git-stash-drop

git-tag
git-tag-create
git-tag-delete

git-config
git-reset
git-reset-hard
git-clean-preview
git-reflog

# v0.3.2
implemented youtube music
added plugin and chromium for it
added notes plugin

# v0.3.1 
implemented weather, sys info, random plugins 
also made a common file

# v0.3.0
implemented calculator plugin using Eval in python

# v0.2.12
Added support for:
;
&&
||
|
>
>>
<
(
)

# v0.2.11
Redirection

# v0.2.10
changed some files for github builds
added better parser version using AST, Lexer and Tokenizer

# v0.2.9
Added arrow key history 

# v0.2.8
added autocompletion
Made it cross platform using prompt_toolkit

# v0.2.7
Upgraded the parser 
Redefined parsing folder structure

# v0.2.6
local variables added
fixed env variables setup
fixed config setup 
changed help config

# v0.2.5
Config and settings updated : newer version automatically update config files
Environment variables setup

# v0.2.4
Config files added (basic)
updated help for config

# v0.2.3
Help for all the commands added

# v0.2.2
Command Aliases
better prompt

# v0.2.1
Persistent History completed

# v0.2.0
Files completed

# v0.1.5 
Patched write bug

# v0.1.4
Added File Operations
Write
Read 
Append

# v0.1.3
Added File methods
Accessing, creating and deleting folders and files
copying moving files
listing, tree, find files

# v0.1.2
CLI Framework
✔ Command Registry
✔ Package Structure
✔ GitHub CI/CD
✔ Cross-platform Distribution

# v0.1.1 

Made changes in folder structure to make it future expandable

added src/riya
added pyproject.toml
added GitHub Actions
added venv setup

# v0.1.0

Initial release with CLI and setup (exe)

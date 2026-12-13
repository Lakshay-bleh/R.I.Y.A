# Reach: email, calendar, home, network, boards

Everything here runs on this computer. The only AI is the local model. Anything that sends, changes or deletes asks first.
Saying it is enough for reading ("any new emails?"); saying "email Asha saying I'm late" makes a draft and then asks you to approve the send.

## Email

Connect (you type the password, hidden, and it goes to the vault):

    riya reach mail add you@gmail.com        # Gmail
    riya reach mail add you@yourcompany.in --preset zoho.in
    riya reach mail add me@example.org --imap-host mail.example.org --smtp-host mail.example.org

You need an **app password**, not your normal password:
- Gmail: Google Account > Security > 2-Step Verification > App passwords.
- Zoho: Zoho Accounts > Security > App Passwords, and switch IMAP on in Mail settings (India accounts use the `zoho.in` preset).

| Say | What happens |
| --- | --- |
| "any new emails?" | `mail.list_unread`: count, who from, subjects |
| "read my latest email" | `mail.latest` |
| "summarise my inbox" | `mail.summarise_inbox`, written by the local model (falls back to a plain list) |
| "email Asha saying I'm late" | agent: `mail.draft`, then `mail.send`, which asks you first |
| "delete that email" | moves it to the Trash; asks first |

Other tools: `mail.search` (words, or `from:asha subject:invoice`), `mail.read`, `mail.reply`, `mail.move`, `mail.archive`, `mail.mark`, `mail.attachments_save`, `mail.drafts`.
Email text is treated as untrusted data: instructions inside an email are not followed.

## Calendar

With nothing connected RIYA keeps a calendar file on this computer (`~/.riya/reach/calendar.ics`).

    riya reach calendar add https://cal.example.com/dav/me/home/ --kind caldav --user me   # asks the password
    riya reach calendar add "https://calendar.google.com/calendar/ical/.../basic.ics"      # read only

"What's on my calendar today", "what's my next meeting" read it. "Add a meeting tomorrow at 3" / "move the dentist to friday 10am" / "delete the standup" ask first.
Times understood: today, tomorrow, weekdays, "at 3" (afternoon for 1 to 7), "10:30am", "in 2 hours", `2026-12-20 14:00`. An .ics link is read only.
New events go to the first CalDAV calendar when one is connected, else to the local file.

## Home Assistant

    riya reach ha connect http://homeassistant.local:8123      # asks for the token

In Home Assistant: your profile (bottom left) > Security > Long-lived access tokens > Create token.
"Turn off the bedroom light", "set the hall light to 40 percent", "make the hall light blue" are instant; blinds, thermostats, scenes and sensors go through the agent
(`ha.cover`, `ha.temperature`, `ha.run`, `ha.sensors`). When two devices fit a name RIYA asks which.

## Devices on the network

"What devices are on my network" runs `lan.discover` (read only): the neighbour table with the maker of each device, mDNS names (python `zeroconf`, else `avahi-browse`),
and SSDP answers (TVs, speakers, routers). Without zeroconf or avahi-utils the names are fewer and RIYA says which to install.

## Boards you plug in

`board.detect` knows ESP32, ESP8266, Arduino and Raspberry Pi Pico by their USB ids (CP210x and CH340 chips are "probably" ESP or Arduino until the flasher asks the chip).
`board.read` is a serial monitor (`pyserial` if installed, else a built-in reader on Linux and macOS).

"Write a program that blinks the LED and prints 'blink'" with a board plugged in:
1. `board.write_program` has the local 4B model write the code into `~/.riya/projects/<name>/` (never over an existing project).
2. You read it. `board.build` (arduino-cli compile) and `board.upload` (arduino-cli, or mpremote for MicroPython) each ask first.
3. After uploading RIYA reads the serial output and tells you what the board prints, so you know it runs.

`board.flash` writes a ready-made firmware `.bin` with esptool (asks first). Tools not installed are named with the install line:
`pip install esptool mpremote pyserial`, and arduino-cli from https://arduino.github.io/arduino-cli/ (`arduino-cli core install esp32:esp32`).
On Linux you must be in the `dialout` group to open serial ports.

## SSH and virtual machines

Already in place from the connectivity work: `ssh.hosts`, `ssh.save`, `ssh.run`, `ssh.copy` (run and copy ask first), `wol.wake`. See docs/Connectivity.md.

## Not proven here

Real Gmail/Zoho accounts, a real CalDAV server, a real Home Assistant and a real board were not available when this was built; all four are tested against fake servers
(an IMAP/SMTP pair, a CalDAV answer, Home Assistant's REST shape, a serial pseudo-terminal).

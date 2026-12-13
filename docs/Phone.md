# RIYA and your phone

Two directions: use RIYA from the phone (a web app), and let RIYA control the phone (adb over Wi-Fi, KDE Connect).

## Pair the phone app in two minutes

1. Keep RIYA on all the time: `riya autostart on` (once). It runs as a user service; `loginctl enable-linger $USER` makes it start at boot even before you log in (this is a system setting, so RIYA never changes it for you).
2. On the computer: `riya phone qr`. It saves `~/riya-phone-pairing.png` (valid 24 hours, works once; change with `--hours 2` or `--out file.png`). `riya phone` shows the same code in the terminal for five minutes.
3. On the phone (same Wi-Fi) scan the picture with the camera. The browser warns the certificate is self-made: tap Advanced, then continue. The phone is now paired.
4. Chrome menu, "Add to Home screen". After that RIYA opens full screen.
5. Type, or hold the big button and talk. Your voice is recorded in the browser, sent to this computer and understood by the local speech model; the answer comes back as text and is spoken on the phone by the same local voice as the computer's (Piper). Quick things (battery, volume, open an app, time) use the same fast answers as the popup, and everything else goes to the agent with live progress.

Away from home (both off until you ask): `riya phone --anywhere` uses Tailscale if it is installed and signed in, otherwise a Cloudflare quick tunnel after asking before it downloads `cloudflared`. `riya phone off` closes it. Pairing is still needed, and `riya phone revoke <id>` cuts a lost phone off.

## Let RIYA control the phone

Needs `adb` (`sudo apt install adb`). KDE Connect is optional and makes ringing and texting better.

1. On the phone: Settings, About phone, tap Build number 7 times. Then Settings, System, Developer options, turn on Wireless debugging.
2. Tap Wireless debugging, then "Pair device with pairing code". On the computer: `riya phone pair <ip:port shown> <6-digit code>` (once per computer).
3. Back on the Wireless debugging screen note "IP address & port" and run `riya phone connect <ip:port>` (or say "connect to my phone": it finds the phone on the network by itself, and tries the last address again each time it is needed). The port changes whenever Wireless debugging is switched off and on.
4. Check: `riya phone battery`, `riya phone ring`, `riya phone notifications`.

Say it, or the agent uses the `phone.*` tools: "ring my phone", "what's my phone battery", "what notifications do I have on my phone", "open WhatsApp on my phone", "open example.com on my phone", "pause the music on my phone", "phone volume up", "take a screenshot of my phone". Also available to the agent: `phone.status`, `phone.connect`, `phone.apps`, `phone.open_url`, `phone.send_text` (text, link or the clipboard), `phone.type_text`, `phone.key` (home, back, recents...), `phone.volume`, `phone.files`, `phone.pull`, `phone.push`, `phone.send_sms`, `phone.call`, `phone.hangup`.

- Sending a text and placing a call always ask first and are never a fast voice shortcut. With KDE Connect the text is sent; with only adb it opens the message ready on the phone for you to tap send (it says so).
- Pulled files go to Downloads, screenshots to Pictures, and neither overwrites anything.
- Ringing: with KDE Connect paired it rings properly. With only adb it starts the phone's alarm sound, which depends on the phone model; the answer says so.
- With no phone connected every phone tool says so in plain words and how to connect. Nothing pretends to have worked.

## Control your computer from the phone (details)

See "Use RIYA from your phone" in the README. In short: `riya phone`, scan the QR code, add the page to your home screen.

What the phone can and cannot do:

- It reaches only the phone app, on its own port. The rest of RIYA (the local API, the web UI, the vault) stays on `127.0.0.1`.
- Everything except the page itself needs the paired-phone cookie. A lost phone is cut off with `riya phone revoke <id>`.
- Dangerous actions still ask: a goal that needs approval shows Approve / Reject on the phone.
- Voice: the clip is uploaded to your computer and understood there (faster-whisper or Vosk). Nothing goes to a cloud.
- A self-signed certificate is why the first visit shows a warning. Chrome on Android still lets you use the microphone after you continue, but may decline to install the offline shell; Add to Home screen works either way. Over Tailscale (`riya phone --anywhere`) or a Cloudflare tunnel the certificate is a trusted one and the app installs fully.
- When you open the app it starts listening by itself (after you have allowed the microphone once for that address), and stops when you stop talking. A browser tab cannot listen for "Riya" in the background, so true always-on "Riya" on Android needs a native app. That is the next step and is not built yet.

## Running RIYA on the phone itself (Android, Termux)

RIYA is Python, so it runs inside Termux. This gives you the text agent and the connectors on the phone; the OS-control tools are for desktop systems, and voice recognition models are heavy, so use the phone app above for voice.

1. Install Termux from F-Droid (not the Play Store build).
2. In Termux:

   ```
   pkg update
   pkg install python git rust binutils libffi openssl
   git clone https://github.com/Lakshay-bleh/R.I.Y.A
   cd R.I.Y.A
   pip install -r requirements.txt
   pip install -e .
   riya --selftest
   ```

3. A brain: either point at a computer running Ollama (`export OLLAMA_HOST=192.168.x.x:11434` on that computer, `export RIYA_AI_PROVIDER=ollama` and `OLLAMA_HOST` on the phone), or use a small cloud key only if you choose to (`config ai.cloud on`).
4. `riya do "what is my battery"` (battery needs the Termux:API app and `pkg install termux-api`).

This is a convenience guide, not a supported mobile build. There is no APK.

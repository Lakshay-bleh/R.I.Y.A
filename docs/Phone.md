# RIYA and your phone

## Control your computer from the phone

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

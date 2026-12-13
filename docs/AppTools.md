# App tools

RIYA writes to people through the chat apps already on the computer, by driving the real window and checking the screen at every step.

## Messaging (v1.19)

Say: "send hello to Shikhar on WhatsApp", "message Shikhar I will be late", "send a message to Shikhar saying call me", "tell Shikhar on Telegram that dinner is ready", "text priya on Slack that the build is green".

What happens:

1. RIYA opens the app. An installed app is used when there is one; a browser "app shortcut" is not (it often does not start), so WhatsApp Web opens in a new browser window instead. A window that is already open is reused.
2. It checks the app is logged in. If not: "WhatsApp is not logged in on this computer. Log in once (scan the code with your phone), then ask me again."
3. It searches the name, opens the first match and reads the chat's real name from the screen. If that name does not contain every word you said, it stops and sends nothing.
4. It types the message (one line; line breaks would send early). If the box already holds a draft, it takes back only what it typed and tells you.
5. It asks: "Send "..." to <chat> on WhatsApp? Say approve to send." Say approve (or tap it); deny and it deletes the typed text.
6. Before pressing Enter it reads the screen again: same chat, same text waiting. After Enter it reads the conversation to confirm the message appeared.

In "work on your own" mode step 5 is skipped only when the chat's name matched word for word and no other chat matched. Everything else still asks.

Tools for the planner: `message.prepare` (types, never sends), `message.send` (asks first), `message.discard`.

Best effort: Telegram Web and Slack use the same steps with their own search shortcut; WhatsApp is the one tested end to end. A page the browser exposes through its accessibility tree is read from the tree (fast, silent); otherwise RIYA reads strips of the screen with OCR.

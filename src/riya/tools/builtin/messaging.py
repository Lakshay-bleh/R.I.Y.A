"""message.* tools: write to a person in WhatsApp (and Telegram / Slack, best effort) by driving the real app.

message.prepare opens the app, finds the chat and types the text but sends nothing; it says which chat it opened.
message.send presses send, and refuses unless the screen still shows that same chat with that text waiting.
Nothing is sent without the person approving it (message.send is a dangerous-risk tool, and hands-free mode
also asks unless the chat was matched word for word)."""

from __future__ import annotations

from riya.messaging import SERVICES, Messenger, MessagingError
from riya.tools.definition import Tool


def _s(description: str, **extra) -> dict:
    return {"type": "string", "description": description, **extra}


def _tool(name, description, handler, props, required, risk):
    return Tool(
        name=name, description=description, handler=handler,
        input_schema={"type": "object", "properties": props, "required": list(required)},
        metadata={"version": "1.0.0", "author": "RIYA", "category": "messaging", "tags": ["builtin", "messaging"],
                  "capabilities": ["write"], "input_description": ", ".join(props), "output_description": "What happened, in plain words.", "risk": risk},
    )


def create_messaging_tools(messenger: Messenger | None = None) -> list[Tool]:
    state = {"messenger": messenger}

    def m() -> Messenger:
        if state["messenger"] is None:
            state["messenger"] = Messenger()

        return state["messenger"]

    def plain(call):
        def go(**kwargs):
            try:
                return call(**kwargs)

            except MessagingError as error:
                raise RuntimeError(str(error)) from None

        return go

    service = _s("Which app", enum=sorted(SERVICES))
    props = {"service": service, "contact": _s("Who to message, as said (a first name is enough)"), "text": _s("The message, one line")}

    return [
        _tool("message.prepare",
              "Open WhatsApp (or Telegram / Slack), search the contact, open the chat and type the message WITHOUT sending it. "
              "Returns the chat's real name as read from the screen. Always follow with message.send (the person approves it).",
              plain(lambda contact, text, service="whatsapp": m().prepare(service, contact, text)), props, ("contact", "text"), "moderate"),
        _tool("message.send",
              "Send the message typed by message.prepare. Pass the chat name that message.prepare returned. It refuses unless the screen "
              "still shows that chat with that text waiting, then presses send and reads the conversation to confirm.",
              plain(lambda chat, text, service="whatsapp", exact=False: m().send(service, chat, text)),
              {"service": service, "chat": _s("The chat name message.prepare returned"), "text": _s("The same message text"),
               "exact": {"type": "boolean", "description": "Set by RIYA when the name matched word for word"}}, ("chat", "text"), "dangerous"),
        _tool("message.discard", "Take back a message typed by message.prepare that was not sent.",
              plain(lambda chat, text, service="whatsapp": m().discard(service, chat, text)),
              {"service": service, "chat": _s("The chat name"), "text": _s("The typed text")}, ("chat", "text"), "low"),
    ]

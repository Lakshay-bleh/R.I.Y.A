"""phone.* tools for an Android phone (ADB over Wi-Fi or cable, KDE Connect when paired). Sending a text and calling always ask first."""

from __future__ import annotations

from riya.tools.builtin.connectivity import _lan, _p, _tool


def create_android_tools(phone=None) -> list:
    from riya.connectivity.android import Android

    a = phone or Android()

    def t(name, description, handler, props=None, required=(), risk="safe", caps=("read",)):
        return _tool(name, description, handler, props, required, risk, caps, "phone")

    def share(what, kind="auto"):
        from riya.connectivity.share import Sharing

        return Sharing().send(what, kind)

    tools = [
        t("phone.status", "Is a phone connected, which one, its battery. Says plainly when none is.", a.status),
        t("phone.connect", "Connect to the phone over Wi-Fi debugging. With no address it uses the last one or finds it on the network.",
          lambda address=None: a.connect(address), {"address": _p("string", "ip:port shown in Wireless debugging; optional")}),
        t("phone.pair", "One-time pairing with the phone's Wireless debugging pairing code (address:port and the 6-digit code from the pairing screen).",
          lambda address, code: a.pair(address, code), {"address": _p("string", "ip:port of the pairing screen"), "code": _p("string", "6-digit pairing code")}, ["address", "code"], "moderate", ["write"]),
        t("phone.disconnect", "Disconnect from the phone.", a.disconnect, risk="low", caps=("write",)),
        t("phone.battery", "The phone's battery level and whether it is charging.", a.battery),
        t("phone.notifications", "List the notifications currently on the phone (app, title, text).", lambda limit=12: a.notifications(int(limit)), {"limit": {"type": "integer", "description": "How many"}}),
        t("phone.apps", "Installed apps on the phone (packages), optionally filtered.", lambda search="": a.apps(search), {"search": _p("string", "Part of a name")}),
        t("phone.open_app", "Open an app on the phone by name (WhatsApp, YouTube, Chrome, Settings...) or package.", a.open_app, {"name": _p("string", "App name or package")}, ["name"], "low", ["write"]),
        t("phone.open_url", "Open a web link in the phone's browser.", a.open_url, {"url": _p("string", "Web address")}, ["url"], "low", ["write"]),
        t("phone.send_text", "Send text, a link or the computer's clipboard (what='clipboard') to the phone.", share, {"what": _p("string", "Text, link, or 'clipboard'")}, ["what"], "moderate", ["write"]),
        t("phone.type_text", "Type text into whatever field is open on the phone.", a.type_text, {"text": _p("string", "Text")}, ["text"], "dangerous", ["write", "input:control"]),
        t("phone.key", "Press home, back, recents, power, wake, lock or enter on the phone.", a.key, {"name": _p("string", "Key name")}, ["name"], "low", ["write"]),
        t("phone.media", "Play, pause, next or previous on the phone's music or video.", a.media, {"action": _p("string", "play_pause, play, pause, next, previous, stop")}, ["action"], "low", ["write"]),
        t("phone.volume", "Phone media volume: up, down, mute or set a level 0-100.", lambda action, level=None: a.volume(action, level),
          {"action": _p("string", "up, down, mute, set"), "level": {"type": "integer", "description": "0-100 for set"}}, ["action"], "low", ["write"]),
        t("phone.screenshot", "Take a picture of the phone's screen into Pictures.", lambda path=None: a.screenshot(path), {"path": _p("string", "Where to save; optional")}, risk="low", caps=("read", "write")),
        t("phone.ring", "Make the phone ring loudly so it can be found.", a.ring, risk="low", caps=("write",)),
        t("phone.send_sms", "Send a text message from the phone. Always asks first.", lambda number, message: a.sms(number, message),
          {"number": _p("string", "Phone number"), "message": _p("string", "The text")}, ["number", "message"], "dangerous", ["write", "sms"]),
        t("phone.call", "Place a phone call from the phone. Always asks first.", lambda number: a.call(number), {"number": _p("string", "Phone number")}, ["number"], "dangerous", ["write", "call"]),
        t("phone.hangup", "End the current call.", a.hangup, risk="low", caps=("write",)),
        t("phone.files", "List files in a folder on the phone (default /sdcard).", lambda path="/sdcard": a.files(path), {"path": _p("string", "Folder on the phone")}),
        t("phone.pull", "Copy a file from the phone to this computer (Downloads; never overwrites).", lambda remote, folder=None: a.pull(remote, folder),
          {"remote": _p("string", "Path on the phone"), "folder": _p("string", "Folder here; optional")}, ["remote"], "moderate", ["write"]),
        t("phone.push", "Copy a file from this computer to the phone (Download folder by default).", lambda local, remote="/sdcard/Download/": a.push(local, remote),
          {"local": _p("string", "File here"), "remote": _p("string", "Folder on the phone")}, ["local"], "moderate", ["write"]),
    ]

    return tools

"""logins.*: the owner's own logins, held in the encrypted vault. Passwords are never returned, shown or spoken:
logins.get copies the password to the clipboard (cleared after a minute) and logins.fill types it into the focused form."""

from __future__ import annotations

import threading
import time

from riya.connect import secrets
from riya.tools.definition import Tool
from riya.vault import logins

CLIPBOARD_SECONDS = 60


def _p(description: str) -> dict:
    return {"type": "string", "description": description}


def _tool(name, description, handler, props=None, required=(), risk="safe", caps=("read",)):
    return Tool(
        name=name,
        description=description,
        handler=handler,
        input_schema={"type": "object", "properties": props or {}, "required": list(required)},
        metadata={"version": "1.0.0", "author": "RIYA", "category": "logins", "tags": ["builtin", "logins"], "capabilities": list(caps),
                  "input_description": ", ".join(props or {}) or "No arguments.", "output_description": "Sites and usernames, never passwords.", "risk": risk},
    )


def _line(record: dict) -> str:
    return f"{record['site']} ({record['username'] or 'no username'})"


def _clipboard_with_clear(backend, password: str, seconds: float = CLIPBOARD_SECONDS) -> None:
    backend.clipboard_set(password)

    def wipe():
        time.sleep(seconds)

        try:
            if backend.clipboard_get().strip() == password:
                backend.clipboard_set("")

        except Exception:
            pass

    threading.Thread(target=wipe, daemon=True).start()


def _pick(site: str, username: str) -> dict:
    hits = logins._match(site, username)

    if not hits:
        raise LookupError(f"I don't have a login for {site}.")

    return hits[0]


def create_login_tools(backend=None, eyes=None, clipboard_seconds: float = CLIPBOARD_SECONDS) -> list[Tool]:
    def os_backend():
        if backend is not None:
            return backend

        from riya.osctl import get_backend

        return get_backend()

    def screen():
        if eyes is not None:
            return eyes

        from riya.eyes.screen import Eyes

        return Eyes()

    def list_all():
        rows = logins.list_all()

        if not rows:
            return {"count": 0, "logins": [], "message": "I don't have any logins saved yet."}

        return {"count": len(rows), "logins": rows, "message": f"I have {len(rows)} logins: " + ", ".join(_line(r) for r in rows[:25]) + (" and more." if len(rows) > 25 else ".")}

    def find(query):
        rows = logins.find(query)

        if not rows:
            return {"count": 0, "logins": [], "message": f"No, I don't have a login for {query}."}

        return {"count": len(rows), "logins": rows, "message": "Yes: " + ", ".join(_line(r) for r in rows[:10]) + ". The password is kept hidden."}

    def get(site, username=""):
        record = _pick(site, username)
        secrets._remember(record["password"])

        if not record["password"]:
            return {"site": record["site"], "username": record["username"], "message": f"Your username for {record['site']} is {record['username']}. There is no password saved."}

        _clipboard_with_clear(os_backend(), record["password"], clipboard_seconds)

        return {"site": record["site"], "username": record["username"],
                "message": f"Username for {record['site']} is {record['username']}. Password copied to the clipboard; it clears in {int(clipboard_seconds)} seconds."}

    def fill(site, username="", window=""):
        record = _pick(site, username)
        secrets._remember(record["password"])
        e = screen()

        if window:
            e.window("focus", window)

        first = e.type(record["username"], "", "", record["username"][:40] or "")
        e.key("tab")
        second = e.type(record["password"], "", "", "")

        if not (first.get("changed") or first.get("verified")):
            return {"site": record["site"], "message": f"I typed the username for {record['site']} but could not see the field change. Click the username box and ask again."}

        return {"site": record["site"], "username": record["username"], "filled": True, "password_changed_field": bool(second.get("changed")),
                "message": f"Filled the login for {record['site']}: username {record['username']} and the password (filled, not shown). I did not press enter."}

    def add(site, username, password, url="", note=""):
        secrets._remember(password)
        state = logins.add(site, username, password, url, note)

        return {"message": f"Login for {site} {state}."}

    def delete(site, username=""):
        removed = logins.delete(site, username)

        return {"removed": removed, "message": f"Deleted {removed} login(s) for {site}." if removed else f"I don't have a login for {site}."}

    def count():
        return {"count": logins.count(), "message": f"{logins.count()} logins saved."}

    site = _p("Site name or address, like github.com or 'github'")
    user = _p("Username, only needed when there are two accounts on the site")

    return [
        _tool("logins.list", "Which sites have a saved login: sites and usernames only, never passwords.", list_all),
        _tool("logins.find", "Do I have a login for a site? Matches a site, address or username; says the usernames, never the password.", find, {"query": _p("Site or username words")}, ["query"]),
        _tool("logins.count", "How many logins are saved.", count),
        _tool("logins.get", "Get the login for ONE site: says the username and copies the password to the clipboard (it is never spoken or shown). The person is asked first.",
              get, {"site": site, "username": user}, ["site"], "dangerous", ["secret"]),
        _tool("logins.fill", "Log in: types the username, Tab, then the password into the login form that has the keyboard (never presses enter). The person is asked first.",
              fill, {"site": site, "username": user, "window": _p("Window to bring forward first (optional)")}, ["site"], "dangerous", ["secret", "input:control"]),
        _tool("logins.add", "Save a login, only when the person says it. Replaces the saved one for that site and username.",
              add, {"site": site, "username": _p("Username"), "password": _p("Password"), "url": _p("Login page address (optional)"), "note": _p("Note (optional)")},
              ["site", "username", "password"], "dangerous", ["secret", "write"]),
        _tool("logins.delete", "Delete the saved login for a site.", delete, {"site": site, "username": user}, ["site"], "dangerous", ["secret", "delete"]),
    ]

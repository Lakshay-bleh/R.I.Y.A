"""The login store: a thin layer over the encrypted vault (riya.connect.secrets).

Each login is one vault entry `login/<site>` holding JSON {site, url, username, password, note, updated}.
Listing and finding return the site, username and note only; the password leaves this module through
get() alone, and callers that talk to the owner (tools, voice) never repeat it.

Two accounts on one site are kept apart as `login/<site>~<username>`.
"""

from __future__ import annotations

import json
import re
import time
from urllib.parse import urlparse

from riya.connect import secrets

PREFIX = "login/"
PUBLIC = ("site", "url", "username", "note", "updated")


def site_of(site: str = "", url: str = "") -> str:
    """The short name of a site: its domain without www, e.g. github.com."""

    for raw in (url, site):
        raw = (raw or "").strip().lower()

        if not raw:
            continue

        host = urlparse(raw if "://" in raw else "//" + raw).hostname or ""
        host = re.sub(r"^www\d?\.", "", host)

        if host:
            return re.sub(r"[^a-z0-9.\-]", "", host)

    name = re.sub(r"[^a-z0-9.\-]+", "-", (site or "").strip().lower()).strip("-")

    return name


def _slug_user(username: str) -> str:
    return re.sub(r"[^a-z0-9@.\-_]+", "", username.strip().lower())


def _names(site: str) -> list[str]:
    return [i["name"] for i in secrets.list_secrets() if i["name"] == PREFIX + site or i["name"].startswith(PREFIX + site + "~")]


def _load(name: str) -> dict | None:
    raw = secrets.get_secret(name)

    if not raw:
        return None

    try:
        record = json.loads(raw)

    except ValueError:
        return None

    return record if isinstance(record, dict) else None


def _public(record: dict) -> dict:
    return {key: record.get(key, "") for key in PUBLIC}


def add(site: str, username: str, password: str, url: str = "", note: str = "") -> str:
    """Add a login, or update it when that site and username are already there. Returns "added" or "updated"."""

    key = site_of(site, url)

    if not key:
        raise ValueError("A login needs a site name or address.")

    username = (username or "").strip()
    target, state = PREFIX + key, "added"

    for name in _names(key):
        record = _load(name)

        if record and record.get("username", "").strip().lower() == username.lower():
            target, state = name, "updated"

            break

    else:
        if _names(key):
            target = f"{PREFIX}{key}~{_slug_user(username) or 'other'}"

    record = {"site": key, "url": url or "", "username": username, "password": password or "", "note": note or "", "updated": time.strftime("%Y-%m-%d")}
    secrets.set_secret(target, json.dumps(record))
    secrets._remember(password)

    return state


def _records() -> list[dict]:
    found = []

    for item in secrets.list_secrets():
        if item["name"].startswith(PREFIX):
            record = _load(item["name"])

            if record:
                record["_name"] = item["name"]
                found.append(record)

    return found


def get(site: str, username: str = "") -> dict | None:
    """The full record (password included) for one site, or None. The best match wins; a username picks between accounts."""

    hits = _match(site, username)

    return hits[0] if hits else None


def _score(record: dict, query: str) -> int:
    q = query.strip().lower()
    host = record.get("site", "").lower()
    bare = host.split(".")[0] if host else ""
    user = record.get("username", "").lower()

    if not q:
        return 0

    if q == host:
        return 100

    if q == bare:
        return 90

    if host.startswith(q) or bare.startswith(q):
        return 70

    if q in host or q in record.get("url", "").lower():
        return 55

    if q in user or q in record.get("note", "").lower():
        return 30

    return 0


def _match(query: str, username: str = "") -> list[dict]:
    query = (query or "").strip().lower()
    query = re.sub(r"^(?:my |the )", "", query)
    query = re.sub(r"\s+(?:login|password|account)$", "", query)
    host = site_of(query) if "." in query else query
    scored = [(_score(r, host), r) for r in _records()]

    if username:
        scored = [(s, r) for s, r in scored if r.get("username", "").lower() == username.strip().lower()]

    scored = [(s, r) for s, r in scored if s > 0]
    scored.sort(key=lambda pair: pair[1].get("updated", ""), reverse=True)
    scored.sort(key=lambda pair: -pair[0])

    return [r for _, r in scored]


def find(query: str) -> list[dict]:
    """Logins whose site, address, username or note matches, without passwords."""

    return [_public(r) for r in _match(query)]


def list_all() -> list[dict]:
    return sorted((_public(r) for r in _records()), key=lambda r: (r["site"], r["username"]))


def delete(site: str, username: str = "") -> int:
    """Remove the matching login(s) and return how many went. Several accounts need the username."""

    key = site_of(site)
    removed = 0

    for name in _names(key):
        record = _load(name)

        if username and (not record or record.get("username", "").lower() != username.strip().lower()):
            continue

        if secrets.delete_secret(name):
            removed += 1

    return removed


def count() -> int:
    return sum(1 for item in secrets.list_secrets() if item["name"].startswith(PREFIX))

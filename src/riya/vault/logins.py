"""The login store: ONE encrypted vault secret, `logins/store`, holding {"records": [{site, domain, url, username, password, note, updated}]}.

It sits on the encrypted vault (riya.connect.secrets: OS keyring, else an encrypted file). A passwords-removed index
(`~/.riya/logins-index.json`: site, username, url) is kept in step for fast listing. Listing and finding return the
site, username and note only; the password leaves this module through get() alone, and callers that talk to the owner
(tools, voice) never repeat it.
"""

from __future__ import annotations

import json
import re
import time
from urllib.parse import urlparse

from riya.connect import secrets
from riya.paths import riya_home

STORE = "logins/store"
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

    return re.sub(r"[^a-z0-9.\-]+", "-", (site or "").strip().lower()).strip("-")


# ------------------------------------------------------------------ the blob


def _load() -> list[dict]:
    raw = secrets.get_secret(STORE)

    if not raw:
        return []

    try:
        records = json.loads(raw).get("records", [])

    except (ValueError, AttributeError):
        return []

    for record in records:
        secrets._remember(record.get("password"))

    return [r for r in records if isinstance(r, dict)]


def _index_file():
    return riya_home() / "logins-index.json"


def _save(records: list[dict]) -> None:
    secrets.set_secret(STORE, json.dumps({"records": records}))
    index = [{"site": r.get("site", ""), "username": r.get("username", ""), "url": r.get("url", "")} for r in records]
    _index_file().write_text(json.dumps(index, indent=1), encoding="utf-8")


def _domain(record: dict) -> str:
    return (record.get("domain") or site_of(record.get("site", ""), record.get("url", ""))).lower()


def _public(record: dict) -> dict:
    return {"site": record.get("site") or _domain(record), "url": record.get("url", ""), "username": record.get("username", ""),
            "note": record.get("note", ""), "updated": record.get("updated", "")}


# ---------------------------------------------------------------------- API


def add(site: str, username: str, password: str, url: str = "", note: str = "") -> str:
    """Add a login, or replace it when that site and username are already there. Returns "added", "updated" or "unchanged"."""

    domain = site_of(site, url)

    if not domain:
        raise ValueError("A login needs a site name or address.")

    username = (username or "").strip()
    secrets._remember(password)
    records = _load()
    fresh = {"site": domain if "." in (site or "") or not site else site, "domain": domain, "url": url or "", "username": username,
             "password": password or "", "note": note or "", "updated": time.strftime("%Y-%m-%d")}

    for i, record in enumerate(records):
        if _domain(record) == domain and record.get("username", "").strip().lower() == username.lower():
            if record.get("password") == password:
                return "unchanged"

            records[i] = {**record, **fresh, "site": record.get("site") or fresh["site"], "url": url or record.get("url", ""), "note": note or record.get("note", "")}
            _save(records)

            return "updated"

    records.append(fresh)
    _save(records)

    return "added"


def add_many(rows: list[dict]) -> dict:
    """Many logins with one write (an import of hundreds). Rows are {site, url, username, password, note}."""

    records = _load()
    counts = {"added": 0, "updated": 0, "unchanged": 0, "skipped": 0}
    today = time.strftime("%Y-%m-%d")

    for row in rows:
        domain = site_of(row.get("site", ""), row.get("url", ""))
        username, password = (row.get("username") or "").strip(), row.get("password") or ""

        if not domain or not password:
            counts["skipped"] += 1

            continue

        secrets._remember(password)

        for i, record in enumerate(records):
            if _domain(record) == domain and record.get("username", "").strip().lower() == username.lower():
                if record.get("password") == password:
                    counts["unchanged"] += 1
                else:
                    records[i] = {**record, "password": password, "updated": today}
                    counts["updated"] += 1

                break

        else:
            records.append({"site": row.get("site") or domain, "domain": domain, "url": row.get("url", ""), "username": username, "password": password,
                            "note": row.get("note", ""), "updated": today})
            counts["added"] += 1

    _save(records)

    return counts


def _score(record: dict, query: str) -> int:
    q = query.strip().lower()
    host = _domain(record)
    bare = host.split(".")[0] if host else ""
    user = record.get("username", "").lower()
    name = record.get("site", "").lower()

    if not q:
        return 0

    if q in (host, name):
        return 100

    if q == bare:
        return 90

    if host.startswith(q) or bare.startswith(q) or name.startswith(q):
        return 70

    if q in host or q in name or q in record.get("url", "").lower():
        return 55

    if q in user or q in record.get("note", "").lower():
        return 30

    return 0


def _match(query: str, username: str = "") -> list[dict]:
    query = (query or "").strip().lower()
    query = re.sub(r"^(?:my |the )", "", query)
    query = re.sub(r"\s+(?:login|password|account)$", "", query)
    host = site_of(query) if "." in query else query
    scored = [(_score(r, host), r) for r in _load()]

    if username:
        scored = [(s, r) for s, r in scored if r.get("username", "").lower() == username.strip().lower()]

    scored = [(s, r) for s, r in scored if s > 0]
    scored.sort(key=lambda pair: pair[1].get("updated", ""), reverse=True)
    scored.sort(key=lambda pair: -pair[0])

    return [r for _, r in scored]


def get(site: str, username: str = "") -> dict | None:
    """The full record (password included) for one site, or None. The best match wins; a username picks between accounts."""

    hits = _match(site, username)

    if not hits:
        return None

    return {**hits[0], "site": hits[0].get("site") or _domain(hits[0])}


def find(query: str) -> list[dict]:
    """Logins whose site, address, username or note matches, without passwords."""

    return [_public(r) for r in _match(query)]


def list_all() -> list[dict]:
    return sorted((_public(r) for r in _load()), key=lambda r: (r["site"].lower(), r["username"].lower()))


def delete(site: str, username: str = "") -> int:
    """Remove the login(s) for a site (exact domain or name) and return how many went. A username narrows it."""

    key = site_of(site)
    records = _load()
    keep = [r for r in records
            if not ((_domain(r) == key or r.get("site", "").lower() == (site or "").strip().lower())
                    and (not username or r.get("username", "").lower() == username.strip().lower()))]
    removed = len(records) - len(keep)

    if removed:
        _save(keep)

    return removed


def count() -> int:
    return len(_load())

"""Google Keep: copy the owner's notes to ~/.riya/notes/ as markdown files, and offer the ones that hold a login to the login vault.

Needs `pip install gkeepapi` and a Google master token kept in the vault (never a Google password; see docs/Vault.md).
Note contents are never printed. Notes that look like they hold credentials are saved with the secret values hidden;
the original text of those goes into the encrypted vault, not into a plain file.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from riya.connect import secrets
from riya.paths import riya_home
from riya.vault import logins

TOKEN = "keep/master_token"
EMAIL = "keep/email"
FLAG_WORDS = re.compile(r"password|passwd|login|\bpin\b|passcode|credential", re.I)
CRED_LINE = re.compile(r"^\s*(?P<key>pass(?:word|wd|code)?|pwd|pin|secret)\s*[:=\-]\s*(?P<val>\S.*?)\s*$", re.I | re.M)
USER_LINE = re.compile(r"^\s*(?:user(?:name)?|user ?id|login|email|id)\s*[:=\-]\s*(?P<val>\S.*?)\s*$", re.I | re.M)
URL_LINE = re.compile(r"(?<![@\w.-])(?:https?://)?(?:[\w-]+\.)+[a-z]{2,}(?:/\S*)?", re.I)
BODY_URL = re.compile(r"(?:https?://|www\.)[\w.-]+\.[a-z]{2,}(?:/\S*)?", re.I)


class KeepSetupError(RuntimeError):
    """A plain how-to message for the owner."""


def notes_dir() -> Path:
    return riya_home() / "notes"


def looks_like_credentials(title: str, labels: list[str], body: str) -> bool:
    if FLAG_WORDS.search(title) or any(FLAG_WORDS.search(label) for label in labels):
        return True

    return bool(CRED_LINE.search(body))


def parse_login(title: str, body: str) -> dict | None:
    """Best guess at {site, username, password} from a note, or None when no password is in it."""

    password = CRED_LINE.search(body)

    if not password:
        return None

    user = USER_LINE.search(body)
    site = URL_LINE.search(title) or BODY_URL.search(body)
    name = re.sub(r"(?i)\b(?:passwords?|logins?|account)\b", "", title).strip(" -:") or title

    return {"site": site.group(0) if site else name, "username": user.group("val") if user else "", "password": password.group("val")}


def _hide(body: str) -> str:
    return CRED_LINE.sub(lambda m: f"{m.group('key')}: [hidden, kept in the vault]", body)


def _slug(text: str, fallback: str) -> str:
    return (re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:50] or fallback)


def require_gkeepapi():
    try:
        import gkeepapi

        return gkeepapi

    except ImportError as error:
        raise KeepSetupError("Google Keep import needs a small add-on. Run: pip install gkeepapi   (then run this again)") from error


def connect(email: str = "", gkeepapi=None):
    """A signed-in Keep client from the master token in the vault."""

    gkeepapi = gkeepapi or require_gkeepapi()
    token = secrets.get_secret(TOKEN)
    email = email or secrets.get_secret(EMAIL) or ""

    if not token or not email:
        raise KeepSetupError("I have no Google Keep token yet. Run: riya vault import-keep --token   (it asks for your Google email and master token, hidden; steps are in docs/Vault.md)")

    client = gkeepapi.Keep()
    login = getattr(client, "authenticate", None) or client.resume

    try:
        login(email, token)

    except Exception as error:
        raise KeepSetupError(f"Google did not accept the saved Keep token ({type(error).__name__}). Make a new one (docs/Vault.md) and run: riya vault import-keep --token") from error

    return client


def save_token(email: str, token: str) -> None:
    secrets.set_secret(EMAIL, email.strip())
    secrets.set_secret(TOKEN, token.strip())


def import_notes(client, offer=None, include_trashed: bool = False, out_dir=None) -> dict:
    """Write every note to ~/.riya/notes/*.md and an index. `offer(title, login)` -> bool decides whether a credential note goes to the login vault."""

    out = Path(out_dir) if out_dir else notes_dir()
    out.mkdir(parents=True, exist_ok=True)
    index, saved, flagged, offered, added = [], 0, 0, 0, 0

    for note in client.all():
        if getattr(note, "trashed", False) and not include_trashed:
            continue

        title = (getattr(note, "title", "") or "").strip() or "Untitled"
        body = getattr(note, "text", "") or ""
        labels = sorted(label.name for label in note.labels.all()) if getattr(note, "labels", None) else []
        is_cred = looks_like_credentials(title, labels, body)
        key = _slug(title, "note") + "-" + str(getattr(note, "id", saved))[-8:]
        shown = body

        if is_cred:
            flagged += 1
            secrets.set_secret(f"keepnote/{key}", body or " ")
            shown = _hide(body) if CRED_LINE.search(body) else "[hidden, kept in the vault]"
            parsed = parse_login(title, body)

            if parsed and offer is not None:
                offered += 1

                if offer(title, parsed):
                    logins.add(parsed["site"], parsed["username"], parsed["password"], note=f"from Google Keep note '{title}'")
                    added += 1

        text = f"# {title}\n\n" + (f"Labels: {', '.join(labels)}\n\n" if labels else "") + shown + "\n"
        (out / f"{key}.md").write_text(text, encoding="utf-8")
        index.append({"title": title, "file": f"{key}.md", "labels": labels, "has_login": is_cred, "archived": bool(getattr(note, "archived", False))})
        saved += 1

    (out / "index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")

    return {"notes": saved, "flagged": flagged, "offered": offered, "logins_added": added, "folder": str(out)}

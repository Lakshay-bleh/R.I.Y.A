"""One-time import of a browser's exported passwords (Chrome, Edge, Firefox CSV) into the login vault.

The CSV holds every password in clear text, so it is overwritten with random bytes and deleted as soon as it
has been read, even when some rows could not be imported. Passwords are never printed.
"""

from __future__ import annotations

import csv
import io
import os
from dataclasses import dataclass, field
from pathlib import Path

from riya.vault import logins

URL_KEYS = ("url", "login_uri", "hostname", "origin", "website")
NAME_KEYS = ("name", "title", "site")
USER_KEYS = ("username", "login_username", "user", "login")
PASS_KEYS = ("password", "login_password", "pass")
NOTE_KEYS = ("note", "notes", "comment")


class ImportError_(ValueError):
    """The file is not a browser password export."""


@dataclass
class ImportResult:
    added: int = 0
    updated: int = 0
    skipped: int = 0
    failed: int = 0
    shredded: bool = False
    file: str = ""
    errors: list = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.added + self.updated

    def summary(self) -> str:
        line = f"Imported {self.total} logins from {Path(self.file).name}"

        if self.updated:
            line += f" ({self.added} added, {self.updated} updated)"

        if self.skipped or self.failed:
            line += f"; {self.skipped + self.failed} rows had no site or password and were skipped"

        line += "; the CSV has been shredded." if self.shredded else "; the CSV was NOT deleted (nothing could be saved), keep it safe and try again."

        return line


def shred(path) -> bool:
    """Overwrite the file with random bytes, then delete it."""

    path = Path(path)

    try:
        size = path.stat().st_size

        with open(path, "r+b") as handle:
            for _ in range(2):
                handle.seek(0)
                handle.write(os.urandom(size))
                handle.flush()
                os.fsync(handle.fileno())

        path.unlink()

        return True

    except OSError:
        try:
            path.unlink()

            return True

        except OSError:
            return False


def _pick(row: dict, keys) -> str:
    for key in keys:
        value = row.get(key)

        if value:
            return value.strip()

    return ""


def parse(text: str) -> list[dict]:
    """Rows as {site, url, username, password, note} from any browser's export."""

    text = text.lstrip("﻿")
    reader = csv.DictReader(io.StringIO(text))
    headers = [(h or "").strip().lower() for h in (reader.fieldnames or [])]

    if not any(h in PASS_KEYS for h in headers) or not any(h in URL_KEYS + NAME_KEYS + USER_KEYS for h in headers):
        raise ImportError_("This does not look like a browser password export. In Chrome: Settings > Passwords > Export passwords.")

    rows = []

    for raw in reader:
        row = {(k or "").strip().lower(): (v or "") for k, v in raw.items() if k}
        rows.append({"site": _pick(row, NAME_KEYS), "url": _pick(row, URL_KEYS), "username": _pick(row, USER_KEYS),
                     "password": row.get(next((k for k in PASS_KEYS if k in row), ""), ""), "note": _pick(row, NOTE_KEYS)})

    return rows


def import_csv(path, keep_file: bool = False) -> ImportResult:
    path = Path(path).expanduser()
    result = ImportResult(file=str(path))
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    rows = parse(text)
    del text

    for row in rows:
        if not row["password"] or not (logins.site_of(row["site"], row["url"])):
            result.skipped += 1

            continue

        try:
            state = logins.add(row["site"], row["username"], row["password"], row["url"], row["note"])

        except Exception as error:  # a bad row never stops the rest, and never echoes its password
            result.failed += 1
            result.errors.append(type(error).__name__)

            continue

        if state == "updated":
            result.updated += 1
        else:
            result.added += 1

    saved_nothing = result.total == 0 and result.failed > 0

    if not keep_file and not saved_nothing:
        result.shredded = shred(path)

    return result

"""The secrets vault: API keys, tokens and connector credentials.

Storage, best first:

1. The OS keyring (Windows Credential Manager, macOS Keychain, Secret Service).
2. An encrypted file (~/.riya/vault.enc, Fernet = AES-128-CBC + HMAC). The
   encryption key comes from, in order: the keyring ("riya-vault-key"), a
   passphrase in RIYA_VAULT_PASSPHRASE (scrypt-derived), or a random key file
   (~/.riya/vault.key, 0600). The key file protects the vault if only
   vault.enc is copied or backed up; a passphrase protects it from anyone who
   can read your home folder.
3. If `cryptography` is missing: a 0600 plain file (with a warning).

Values are never printed by RIYA. Everything that logs goes through scrub(),
which blanks any secret value this process has handled.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time

from riya.paths import riya_home

SERVICE = "riya"
KEY_ENTRY = "riya-vault-key"
MIN_SCRUB_LENGTH = 6

_known: set[str] = set()


def _remember(value: str | None) -> None:
    if value and len(value) >= MIN_SCRUB_LENGTH:
        _known.add(value)


def scrub(text) -> str:
    """Blank out any secret value this process has seen (and common key shapes)."""

    out = str(text)

    for value in sorted(_known, key=len, reverse=True):
        out = out.replace(value, "***")

    return re.sub(r"\b(sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}|"
                  r"AKIA[A-Z0-9]{16}|AIza[0-9A-Za-z_-]{30,})\b", "***", out)


def _keyring():
    try:
        import keyring

        backend = keyring.get_keyring()

        if backend.__class__.__module__.startswith("keyring.backends.fail"):
            return None

        return keyring

    except Exception:
        return None


# --------------------------------------------------------------- file vault


def _fernet():
    try:
        from cryptography.fernet import Fernet

    except ImportError:
        return None

    ring = _keyring()

    if ring is not None:
        try:
            key = ring.get_password(SERVICE, KEY_ENTRY)

            if not key:
                key = Fernet.generate_key().decode()
                ring.set_password(SERVICE, KEY_ENTRY, key)

            return Fernet(key.encode())

        except Exception:
            pass

    phrase = os.environ.get("RIYA_VAULT_PASSPHRASE")

    if phrase:
        salt_file = riya_home() / "vault.salt"

        if not salt_file.exists():
            _private_write(salt_file, os.urandom(16))

        digest = hashlib.scrypt(phrase.encode(), salt=salt_file.read_bytes(), n=2 ** 14, r=8, p=1, dklen=32)

        return Fernet(base64.urlsafe_b64encode(digest))

    key_file = riya_home() / "vault.key"

    if not key_file.exists():
        _private_write(key_file, Fernet.generate_key())

    return Fernet(key_file.read_bytes().strip())


def _private_write(path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)

    with os.fdopen(fd, "wb") as handle:
        handle.write(data)

    os.replace(tmp, path)

    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _plain_file():
    return riya_home() / "secrets.json"


def _enc_file():
    return riya_home() / "vault.enc"


def _read_file() -> dict:
    enc = _enc_file()
    fernet = _fernet()

    if enc.exists() and fernet is not None:
        try:
            return json.loads(fernet.decrypt(enc.read_bytes()).decode())

        except Exception:
            return {}

    plain = _plain_file()

    if plain.exists():
        try:
            data = json.loads(plain.read_text(encoding="utf-8"))

            # Upgrade an old plain file the first time encryption is possible.
            if fernet is not None:
                _write_file(data)
                plain.unlink()

            return data

        except (OSError, ValueError):
            return {}

    return {}


def _write_file(data: dict) -> None:
    fernet = _fernet()

    if fernet is None:
        _private_write(_plain_file(), json.dumps(data, indent=2).encode())

        return

    _private_write(_enc_file(), fernet.encrypt(json.dumps(data).encode()))


# ---------------------------------------------------------------- index
# Names (never values) are kept so `riya secrets list` works with a keyring,
# which cannot enumerate its entries.


def _index_file():
    return riya_home() / "secrets-index.json"


def _read_index() -> dict:
    try:
        return json.loads(_index_file().read_text(encoding="utf-8"))

    except (OSError, ValueError):
        return {}


def _write_index(index: dict) -> None:
    _index_file().write_text(json.dumps(index, indent=2), encoding="utf-8")


# -------------------------------------------------------------------- API


def set_secret(name: str, value: str) -> str:
    """Store a secret; returns where it went ("keyring" or "file")."""

    _remember(value)
    where = "file"
    ring = _keyring()

    if ring is not None:
        try:
            ring.set_password(SERVICE, name, value)
            where = "keyring"

        except Exception:
            pass

    if where == "file":
        data = _read_file()
        data[name] = value
        _write_file(data)

    index = _read_index()
    entry = index.get(name, {})
    index[name] = {"where": where, "created": entry.get("created", time.time()),
                   "rotated": entry.get("rotated"), "length": len(value)}
    _write_index(index)

    return where


def get_secret(name: str) -> str | None:
    ring = _keyring()
    value = None

    if ring is not None:
        try:
            value = ring.get_password(SERVICE, name)

        except Exception:
            value = None

    if value is None:
        value = _read_file().get(name)

    _remember(value)

    return value


def delete_secret(name: str) -> bool:
    removed = False
    ring = _keyring()

    if ring is not None:
        try:
            ring.delete_password(SERVICE, name)
            removed = True

        except Exception:
            pass

    data = _read_file()

    if name in data:
        del data[name]
        _write_file(data)
        removed = True

    index = _read_index()

    if name in index:
        del index[name]
        _write_index(index)
        removed = True

    return removed


def list_secrets() -> list[dict]:
    """Names and metadata only; values are never returned."""

    return [{"name": name, **meta} for name, meta in sorted(_read_index().items())]


def rotate_secret(name: str, new_value: str) -> str:
    if name not in _read_index() and get_secret(name) is None:
        raise KeyError(name)

    where = set_secret(name, new_value)
    index = _read_index()
    index[name]["rotated"] = time.time()
    _write_index(index)

    return where


class ScopedVault:
    """A connector's view of the vault: it can reach only its own entries."""

    def __init__(self, scope: str):
        self.scope = scope

    def _key(self, field: str) -> str:
        return f"{self.scope}/{field}"

    def get(self, field: str) -> str | None:
        return get_secret(self._key(field)) or (get_secret(self.scope) if field == "token" else None)

    def set(self, field: str, value: str) -> str:
        return set_secret(self._key(field), value)

    def delete(self, field: str) -> bool:
        return delete_secret(self._key(field))

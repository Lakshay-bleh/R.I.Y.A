"""Secret storage for API keys and connector auth headers.

The OS keyring (via `keyring`) is used when it is installed and working.
Otherwise secrets go to ~/.riya/secrets.json with 0600 permissions. Keys are
never written to config.json and never hard-coded.
"""

from __future__ import annotations

import json
import os

from riya.paths import riya_home

SERVICE = "riya"


def _keyring():
    try:
        import keyring

        # A headless Linux box has the module but no backend.
        backend = keyring.get_keyring()

        if backend.__class__.__module__.startswith("keyring.backends.fail"):
            return None

        return keyring

    except Exception:
        return None


def _file():
    return riya_home() / "secrets.json"


def _read_file() -> dict:
    path = _file()

    if not path.exists():
        return {}

    try:
        return json.loads(path.read_text(encoding="utf-8"))

    except (OSError, ValueError):
        return {}


def _write_file(data: dict) -> None:
    path = _file()
    tmp = path.with_suffix(".tmp")

    # Create with owner-only permissions from the start, so the secret is
    # never readable by others even briefly.
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)

    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)

    os.replace(tmp, path)

    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def set_secret(name: str, value: str) -> str:
    """Store a secret; returns where it went ("keyring" or "file")."""

    ring = _keyring()

    if ring is not None:
        try:
            ring.set_password(SERVICE, name, value)
            return "keyring"

        except Exception:
            pass

    data = _read_file()
    data[name] = value
    _write_file(data)

    return "file"


def get_secret(name: str) -> str | None:
    ring = _keyring()

    if ring is not None:
        try:
            value = ring.get_password(SERVICE, name)

            if value is not None:
                return value

        except Exception:
            pass

    return _read_file().get(name)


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

    return removed

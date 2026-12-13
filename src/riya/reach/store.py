"""Small JSON settings kept in ~/.riya/reach (never secrets: those live in the vault)."""

from __future__ import annotations

import json

from riya.paths import riya_home, write_text_atomic


class ReachError(RuntimeError):
    """A sentence a person can read: what was tried and what to do about it."""


def folder(*parts: str):
    path = riya_home().joinpath("reach", *parts)
    path.mkdir(parents=True, exist_ok=True)

    return path


def load(name: str, default):
    path = folder() / f"{name}.json"

    try:
        return json.loads(path.read_text(encoding="utf-8"))

    except (OSError, ValueError):
        return default


def save(name: str, data) -> None:
    write_text_atomic(folder() / f"{name}.json", json.dumps(data, indent=2))

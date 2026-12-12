"""Saved connections (~/.riya/connections.json). Secrets live in the keyring/secret store."""

from __future__ import annotations

import json
import re

from riya.connect.secrets import delete_secret, get_secret, set_secret
from riya.paths import riya_home, write_text_atomic

KINDS = ("mcp", "http", "homeassistant", "mqtt", "serial", "provider", "openapi")
NAME = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


class ConnectionStore:
    def __init__(self, path=None):
        self.path = path

    def _path(self):
        return self.path or riya_home() / "connections.json"

    def load(self) -> dict:
        try:
            return json.loads(self._path().read_text(encoding="utf-8"))

        except (OSError, ValueError):
            return {}

    def _save(self, data: dict) -> None:
        write_text_atomic(self._path(), json.dumps(data, indent=2))

    def add(self, name: str, kind: str, settings: dict, secret: str | None = None) -> str:
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {', '.join(KINDS)}")

        if not NAME.match(name):
            raise ValueError("name must be 1-32 letters, digits, '-' or '_'")

        data = self.load()
        entry = {"kind": kind, **settings}
        where = "none"

        if secret:
            where = set_secret(f"conn.{name}", secret)
            entry["has_secret"] = True

        data[name] = entry
        self._save(data)

        return where

    def remove(self, name: str) -> bool:
        data = self.load()

        if name not in data:
            return False

        del data[name]
        self._save(data)
        delete_secret(f"conn.{name}")

        return True

    def get(self, name: str) -> dict | None:
        return self.load().get(name)

    def skip_tools(self, name: str, tools: list[str], skip: bool = True) -> list[str]:
        """Leave tools of this connection out (or put them back). Returns the connection's skipped tools."""

        data = self.load()

        if name not in data:
            raise KeyError(name)

        skipped = set(data[name].get("skip_tools") or [])
        skipped = skipped | set(tools) if skip else skipped - set(tools)
        data[name]["skip_tools"] = sorted(skipped)
        self._save(data)

        return data[name]["skip_tools"]

    def secret(self, name: str) -> str | None:
        return get_secret(f"conn.{name}")

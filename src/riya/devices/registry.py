"""Who am I, and who have I paired with."""

from __future__ import annotations

import json
import platform
import secrets
import socket
import threading
import time
import uuid

from riya.connect.secrets import ScopedVault
from riya.paths import riya_home

PAIR_TTL = 300.0
MAX_TRIES = 5


class DeviceStore:
    def __init__(self, path=None):
        self.path = path

    def _file(self):
        return self.path or riya_home() / "devices.json"

    def _load(self) -> dict:
        try:
            return json.loads(self._file().read_text(encoding="utf-8"))

        except (OSError, ValueError):
            return {}

    def identity(self) -> dict:
        data = self._load()
        me = data.get("_me")

        if not me:
            me = {"id": uuid.uuid4().hex[:12], "name": socket.gethostname(), "os": platform.system()}
            data["_me"] = me
            self._file().write_text(json.dumps(data, indent=2), encoding="utf-8")

        return me

    def peers(self) -> dict:
        return {k: v for k, v in self._load().items() if k != "_me"}

    def add_peer(self, peer_id: str, name: str, host: str, port: int, secret: str, trusted: bool = False) -> None:
        data = self._load()
        data[peer_id] = {"name": name, "host": host, "port": int(port), "added": time.time(), "trusted": trusted}
        self._file().write_text(json.dumps(data, indent=2), encoding="utf-8")
        ScopedVault(f"device.{peer_id}").set("secret", secret)

    def secret(self, peer_id: str) -> str | None:
        return ScopedVault(f"device.{peer_id}").get("secret")

    def remove(self, peer_id: str) -> bool:
        data = self._load()

        if peer_id not in data or peer_id == "_me":
            return False

        del data[peer_id]
        self._file().write_text(json.dumps(data, indent=2), encoding="utf-8")
        ScopedVault(f"device.{peer_id}").delete("secret")

        return True

    def find(self, name_or_id: str) -> str | None:
        for peer_id, peer in self.peers().items():
            if name_or_id in (peer_id, peer["name"]):
                return peer_id

        return None

    def update_address(self, peer_id: str, host: str, port: int) -> None:
        data = self._load()

        if peer_id in data:
            data[peer_id].update(host=host, port=int(port))
            self._file().write_text(json.dumps(data, indent=2), encoding="utf-8")


class Pairing:
    """One-time codes: show a 6-digit code on this device, enter it on the other."""

    def __init__(self, clock=time.time):
        self.clock = clock
        self._code: str | None = None
        self._expires = 0.0
        self._tries = 0
        self._lock = threading.Lock()

    def new_code(self) -> str:
        with self._lock:
            self._code = f"{secrets.randbelow(10 ** 6):06d}"
            self._expires = self.clock() + PAIR_TTL
            self._tries = 0

            return self._code

    def redeem(self, code: str) -> bool:
        with self._lock:
            if self._code is None or self.clock() > self._expires or self._tries >= MAX_TRIES:
                return False

            self._tries += 1

            if secrets.compare_digest(str(code), self._code):
                self._code = None  # single use

                return True

            return False

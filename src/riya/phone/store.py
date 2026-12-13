"""Paired phones. Only a hash of each device token is kept; revoking removes access at once."""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time
import uuid

from riya.paths import riya_home, write_text_atomic


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class PhoneStore:
    def __init__(self, path=None):
        self.path = path
        self._lock = threading.Lock()

    def _file(self):
        return self.path or riya_home() / "phones.json"

    def _load(self) -> dict:
        try:
            return json.loads(self._file().read_text(encoding="utf-8"))

        except (OSError, ValueError):
            return {}

    def _save(self, data: dict) -> None:
        write_text_atomic(self._file(), json.dumps(data, indent=2))

    def add(self, name: str) -> tuple[str, str]:
        """Register a phone; returns (id, token). The token is shown once, never stored."""

        token = secrets.token_urlsafe(32)
        phone_id = uuid.uuid4().hex[:8]

        with self._lock:
            data = self._load()
            data[phone_id] = {"name": (name or "phone")[:40], "hash": _hash(token), "created": time.time(), "last_seen": None}
            self._save(data)

        return phone_id, token

    def verify(self, token: str | None) -> dict | None:
        if not token:
            return None

        digest = _hash(token)

        with self._lock:
            data = self._load()

            for phone_id, entry in data.items():
                if secrets.compare_digest(entry["hash"], digest):
                    entry["last_seen"] = time.time()
                    self._save(data)

                    return {"id": phone_id, "name": entry["name"]}

        return None

    def list(self) -> list[dict]:
        return [{"id": k, "name": v["name"], "created": v["created"], "last_seen": v["last_seen"]} for k, v in self._load().items()]

    def revoke(self, phone_id: str) -> bool:
        with self._lock:
            data = self._load()

            if phone_id not in data:
                return False

            del data[phone_id]
            self._save(data)

        return True


class PairingGate:
    """Short codes and QR tokens, single use, and a per-address attempt limit."""

    TTL = 300.0
    MAX_FAILS = 5
    WINDOW = 60.0
    LOCKOUT = 300.0

    def __init__(self, clock=time.time):
        self.clock = clock
        self._code = self._token = None
        self._expires = 0.0
        self._fails: dict[str, list[float]] = {}
        self._locked: dict[str, float] = {}
        self._lock = threading.Lock()

    MAX_TTL = 24 * 3600.0

    def new(self, ttl: float | None = None) -> tuple[str, str]:
        with self._lock:
            self._code = f"{secrets.randbelow(10 ** 6):06d}"
            self._token = secrets.token_urlsafe(18)
            self._expires = self.clock() + min(float(ttl), self.MAX_TTL) if ttl else self.clock() + self.TTL

            return self._code, self._token

    def blocked(self, address: str) -> bool:
        with self._lock:
            return self._locked.get(address, 0) > self.clock()

    def redeem(self, secret: str, address: str) -> bool:
        """True if `secret` is the live code or QR token. Wrong guesses lock the address out."""

        with self._lock:
            now = self.clock()

            if self._locked.get(address, 0) > now:
                return False

            ok = (self._code is not None and now <= self._expires and
                  (secrets.compare_digest(str(secret), self._code) or secrets.compare_digest(str(secret), self._token)))

            if ok:
                self._code = self._token = None
                self._fails.pop(address, None)

                return True

            recent = [t for t in self._fails.get(address, []) if now - t < self.WINDOW] + [now]
            self._fails[address] = recent

            if len(recent) >= self.MAX_FAILS:
                self._locked[address] = now + self.LOCKOUT

            return False

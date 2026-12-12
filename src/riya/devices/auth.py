"""Request signing between paired devices (HMAC-SHA256 over a shared secret).

Each request carries the sender's id, a timestamp, a random nonce and a
signature of method, path, timestamp, nonce and body. The receiver rejects
old timestamps (replay window) and nonces it has already seen.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time

WINDOW = 60.0


def sign(secret: str, method: str, path: str, timestamp: str, nonce: str, body: bytes) -> str:
    message = "\n".join([method.upper(), path, timestamp, nonce, hashlib.sha256(body).hexdigest()]).encode()

    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def headers(device_id: str, secret: str, method: str, path: str, body: bytes, now: float | None = None) -> dict:
    timestamp = str(int(now if now is not None else time.time()))
    nonce = secrets.token_hex(8)

    return {"X-Riya-Device": device_id, "X-Riya-Time": timestamp, "X-Riya-Nonce": nonce,
            "X-Riya-Sig": sign(secret, method, path, timestamp, nonce, body)}


class Verifier:
    def __init__(self, clock=time.time):
        self.clock = clock
        self._seen: dict[str, float] = {}

    def check(self, secret: str, method: str, path: str, body: bytes, hdrs) -> str | None:
        """None when valid, otherwise the reason it was refused."""

        try:
            timestamp, nonce, given = hdrs["X-Riya-Time"], hdrs["X-Riya-Nonce"], hdrs["X-Riya-Sig"]
            age = abs(self.clock() - float(timestamp))

        except (KeyError, TypeError, ValueError):
            return "missing or bad signature headers"

        if age > WINDOW:
            return "request too old (check the clocks)"

        expected = sign(secret, method, path, timestamp, nonce, body)

        if not hmac.compare_digest(expected, given):
            return "bad signature"

        now = self.clock()
        self._seen = {n: t for n, t in self._seen.items() if now - t < WINDOW * 2}

        if nonce in self._seen:
            return "replayed request"

        self._seen[nonce] = now

        return None

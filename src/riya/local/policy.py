"""Where RIYA is allowed to send data.

Default: nowhere. Cloud models are opt-in (`config ai.cloud on`, RIYA_CLOUD=1
or --cloud) and offline mode (RIYA_OFFLINE=1 or `config offline on`) blocks
every outbound connection except to this machine.
"""

from __future__ import annotations

import contextlib
import os
import socket
import threading

TRUTHY = {"1", "true", "yes", "on"}


def truthy(value) -> bool:
    return str(value).strip().lower() in TRUTHY


def _config(key: str):
    try:
        from riya.core.config import config

        return config.get(key)

    except Exception:
        return None


def is_offline(env=None) -> bool:
    env = os.environ if env is None else env

    return truthy(env.get("RIYA_OFFLINE", _config("offline") or ""))


def cloud_enabled(flag: bool | None = None, env=None) -> bool:
    """Cloud models are used only when switched on, and never when offline."""

    env = os.environ if env is None else env

    if is_offline(env):
        return False

    if flag is not None:
        return bool(flag)

    return truthy(env.get("RIYA_CLOUD", _config("ai.cloud") or ""))


# ---------------------------------------------------------------- guard


class OfflineError(ConnectionError):
    """An outbound connection was refused because RIYA is offline."""


_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0", ""}
_state = {"installed": False, "allow": 0}
_lock = threading.Lock()
_real = {}


def _is_local(host) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", "ignore")

    host = str(host)

    return host in _LOCAL_HOSTS or host.startswith("127.") or host.startswith("::ffff:127.")


def _address_host(address):
    if isinstance(address, (tuple, list)) and address:
        return address[0]

    # AF_UNIX paths are local by definition.
    return "localhost" if isinstance(address, (str, bytes)) else address


def _check(host) -> None:
    if _state["allow"] > 0 or _is_local(host):
        return

    raise OfflineError(
        f"RIYA is offline: refused to connect to {host}. "
        "Unset RIYA_OFFLINE (or `config offline off`) to allow network access."
    )


def install_guard() -> None:
    """Make non-local socket use raise OfflineError (idempotent)."""

    with _lock:
        if _state["installed"]:
            return

        _real.update(
            connect=socket.socket.connect,
            connect_ex=socket.socket.connect_ex,
            getaddrinfo=socket.getaddrinfo,
        )

        def connect(self, address):
            _check(_address_host(address))

            return _real["connect"](self, address)

        def connect_ex(self, address):
            _check(_address_host(address))

            return _real["connect_ex"](self, address)

        def getaddrinfo(host, *args, **kwargs):
            _check(host)

            return _real["getaddrinfo"](host, *args, **kwargs)

        socket.socket.connect = connect
        socket.socket.connect_ex = connect_ex
        socket.getaddrinfo = getaddrinfo
        _state["installed"] = True


def remove_guard() -> None:
    with _lock:
        if not _state["installed"]:
            return

        socket.socket.connect = _real["connect"]
        socket.socket.connect_ex = _real["connect_ex"]
        socket.getaddrinfo = _real["getaddrinfo"]
        _state["installed"] = False


def guard_active() -> bool:
    return _state["installed"]


@contextlib.contextmanager
def allow_network():
    """Let a tool the user asked for reach the network while offline."""

    with _lock:
        _state["allow"] += 1

    try:
        yield

    finally:
        with _lock:
            _state["allow"] -= 1


def enforce(env=None) -> bool:
    """Install the guard if offline mode is on. Returns whether it is on."""

    if is_offline(env):
        install_guard()

        return True

    return False

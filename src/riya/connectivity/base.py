"""Shared helpers: a command runner that raises plain-English errors, and platform detection."""

from __future__ import annotations

import platform
import shutil
import subprocess


class ConnError(RuntimeError):
    """Something a person can read: what was tried and why it failed."""


class Missing(ConnError):
    """A tool this feature needs is not installed on this machine."""


def run(cmd: list[str], timeout: float = 20, input: str | None = None, check: bool = True) -> str:
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, input=input, encoding="utf-8", errors="replace")

    except FileNotFoundError as error:
        raise Missing(f"{cmd[0]} is not installed") from error

    except subprocess.TimeoutExpired as error:
        raise ConnError(f"{cmd[0]} timed out after {int(timeout)} seconds") from error

    if check and done.returncode != 0:
        raise ConnError((done.stderr or done.stdout).strip()[:300] or f"{cmd[0]} failed")

    return done.stdout


def system_name() -> str:
    return {"Windows": "windows", "Darwin": "mac"}.get(platform.system(), "linux")


def split_terse(line: str) -> list[str]:
    """Split one line of `nmcli -t` output: fields are separated by ':' and a literal colon is written '\\:'."""

    parts, current, i = [], "", 0

    while i < len(line):
        ch = line[i]

        if ch == "\\" and i + 1 < len(line):
            current += line[i + 1]
            i += 2

            continue

        if ch == ":":
            parts.append(current)
            current = ""
        else:
            current += ch

        i += 1

    parts.append(current)

    return parts


class Backend:
    """Holds the injectable runner, `which` and platform so every OS path can be tested with fakes."""

    def __init__(self, runner=run, which=shutil.which, system: str | None = None):
        self.run = runner
        self.which = which
        self.system = system or system_name()

    def need(self, tool: str, hint: str = "") -> None:
        if not self.which(tool):
            raise Missing(f"{tool} is not installed. {hint}".strip())

    def unsupported(self, what: str):
        raise ConnError(f"{what} is not supported on this computer yet.")

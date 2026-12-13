"""Running an installed program's command line the safe, boring way: an argument list (never a shell), a time limit,
and a clipped answer. Everything in the app packs goes through run_cli, so tests can swap it for a fake."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

CLIP = 6000
REQUIRED = object()  # a parameter with no default


class AppError(RuntimeError):
    """A plain-words reason a tool could not do its job."""


def clip(text: str, limit: int = CLIP) -> str:
    text = (text or "").strip()

    return text if len(text) <= limit else text[:limit] + f"\n... ({len(text) - limit} more characters)"


def run_cli(argv: list, cwd: str | None = None, timeout: float = 30, stdin: str | None = None) -> dict:
    """{"ok", "code", "output"} for one command. No shell, a time limit, stderr folded into the output."""

    try:
        done = subprocess.run([str(a) for a in argv], cwd=cwd, capture_output=True, text=True, timeout=timeout, input=stdin,
                              env={**os.environ, "LC_ALL": "C.UTF-8", "NO_COLOR": "1", "GIT_PAGER": "cat", "PAGER": "cat"}, encoding="utf-8", errors="replace")

    except FileNotFoundError as error:
        raise AppError(f"{Path(str(argv[0])).name} is not installed on this computer") from error

    except subprocess.TimeoutExpired as error:
        raise AppError(f"{Path(str(argv[0])).name} did not finish within {int(timeout)} seconds") from error

    return {"ok": done.returncode == 0, "code": done.returncode, "output": clip((done.stdout or "") + (("\n" + done.stderr) if done.stderr.strip() else ""))}


# tests replace this
RUNNER: Callable = run_cli


def runner(argv: list, **kwargs) -> dict:
    return RUNNER(argv, **kwargs)


def which(name: str) -> str | None:
    return shutil.which(name)


def default_repo() -> str:
    """The repository to use when none is named: RIYA_REPO, the current folder, else the one touched most recently under the usual code folders."""

    if os.environ.get("RIYA_REPO"):
        return os.environ["RIYA_REPO"]

    cwd = Path.cwd()

    if (cwd / ".git").exists():
        return str(cwd)

    best, newest = "", 0.0

    for root in ("code", "projects", "dev", "src", "work", "repos"):
        folder = Path.home() / root

        if not folder.is_dir():
            continue

        for child in folder.iterdir():
            for mark in ("HEAD", "index"):
                try:
                    stamp = (child / ".git" / mark).stat().st_mtime

                except OSError:
                    continue

                if stamp > newest:
                    best, newest = str(child), stamp

    return best or str(cwd)


@dataclass(frozen=True)
class Spec:
    """One tool of an app pack, written as data: which program, what it takes, the command line it becomes, how risky it is."""

    app: str                                   # the pack: "git", "docker", ...
    name: str                                  # the tool: git.status
    description: str
    build: Callable[[dict], list]              # arguments -> argv (starting with the program)
    params: dict = field(default_factory=dict) # name -> (json type, description, default or REQUIRED)
    risk: str = "safe"                         # safe (reads) | low | moderate (undoable change) | dangerous (cannot be undone / leaves the computer)
    words: str = ""                            # what people say for it, for "in <app>, <action>"
    binary: str = ""                           # the program that must exist (default: the app)
    cwd: str = ""                              # the parameter that holds the working folder, if any
    timeout: float = 30

    @property
    def tool_name(self) -> str:
        return f"{self.app}.{self.name}"

    def schema(self) -> dict:
        props = {k: {"type": t, "description": d} for k, (t, d, _default) in self.params.items()}

        return {"type": "object", "properties": props, "required": [k for k, (_t, _d, default) in self.params.items() if default is REQUIRED]}

    def fill(self, given: dict) -> dict:
        out = {}

        for key, (_t, _d, default) in self.params.items():
            if key in given and given[key] not in (None, ""):
                out[key] = given[key]

            elif default is REQUIRED:
                raise AppError(f"{self.tool_name} needs {key}")

            else:
                out[key] = default

        return out

    def run(self, **given) -> dict:
        args = self.fill(given)
        argv = self.build(args)
        program = self.binary or self.app

        if which(program) is None and not os.path.isabs(str(argv[0])):
            raise AppError(f"{program} is not installed on this computer")

        cwd = None

        if self.cwd:
            cwd = str(Path(str(args.get(self.cwd) or (default_repo() if self.cwd == "repo" else "."))).expanduser())

            if not Path(cwd).is_dir():
                raise AppError(f"There is no folder {cwd}")

        result = runner(argv, cwd=cwd, timeout=self.timeout)

        return {**result, "ran": " ".join(str(a) for a in argv[:8]), **({"folder": cwd} if cwd else {})}

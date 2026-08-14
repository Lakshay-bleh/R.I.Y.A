"""
RIYA built-in application launcher.

v0.8.25

Provides controlled application launching and OS-default opening.

All application-launching operations are marked dangerous because
they can start external programs or cause external side effects.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import psutil

from riya.tools.definition import Tool


class ApplicationLauncher:
    """
    Application launching capability for RIYA.

    This class contains the actual operating-system interaction.
    The Tool objects created below expose these operations through
    the normal RIYA Tool framework.
    """

    def launch(
        self,
        application: str,
        *args: str,
        wait: bool = False,
    ) -> dict[str, Any]:
        """
        Launch an executable/application.

        The application name is resolved using PATH. Arguments are
        passed directly to subprocess rather than through a shell.

        wait=False:
            Start the application and return immediately.

        wait=True:
            Wait for the application to terminate and return its
            exit code.
        """

        self._validate_application(
            application
        )

        if not isinstance(wait, bool):
            raise TypeError(
                "wait must be a boolean."
            )

        validated_args = self._validate_args(
            args
        )

        executable = shutil.which(
            application
        )

        if executable is None:
            raise FileNotFoundError(
                f"Application not found: {application}"
            )

        command = [
            executable,
            *validated_args,
        ]

        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

        result = {
            "application": application,
            "executable": executable,
            "pid": process.pid,
            "started": True,
        }

        if wait:
            returncode = process.wait()

            result["returncode"] = returncode
            result["completed"] = True

        else:
            result["completed"] = False

        return result

    def exists(
        self,
        application: str,
    ) -> bool:
        """
        Return whether an executable is available on PATH.
        """

        self._validate_application(
            application
        )

        return shutil.which(
            application
        ) is not None

    def which(
        self,
        application: str,
    ) -> str | None:
        """
        Resolve an executable using PATH.
        """

        self._validate_application(
            application
        )

        return shutil.which(
            application
        )

    def open(
        self,
        target: str,
    ) -> dict[str, Any]:
        """
        Open a file, directory, or URL using the operating system's
        default application.

        Linux:
            xdg-open

        macOS:
            open

        Windows:
            os.startfile
        """

        if not isinstance(target, str):
            raise TypeError(
                "target must be a string."
            )

        target = target.strip()

        if not target:
            raise ValueError(
                "target cannot be empty."
            )

        if sys.platform.startswith("linux"):
            opener = shutil.which(
                "xdg-open"
            )

            if opener is None:
                raise FileNotFoundError(
                    "xdg-open is not available."
                )

            process = subprocess.Popen(
                [
                    opener,
                    target,
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )

            return {
                "target": target,
                "opener": opener,
                "pid": process.pid,
                "started": True,
            }

        if sys.platform == "darwin":
            opener = shutil.which(
                "open"
            )

            if opener is None:
                raise FileNotFoundError(
                    "open command is not available."
                )

            process = subprocess.Popen(
                [
                    opener,
                    target,
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )

            return {
                "target": target,
                "opener": opener,
                "pid": process.pid,
                "started": True,
            }

        if os.name == "nt":
            os.startfile(target)

            return {
                "target": target,
                "opener": "os.startfile",
                "pid": None,
                "started": True,
            }

        raise RuntimeError(
            f"Unsupported operating system: {sys.platform}"
        )

    def close(
        self,
        name: str,
        force: bool = False,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """
        Close running application(s) whose process name — or, only when
        no process name matches at all, command line — contains `name`
        (case-insensitive substring match).

        Matching is name-first: the first pass checks only
        `proc.name()`. Command-line substring matching is far more
        permissive (many unrelated processes happen to mention the
        needle somewhere in their arguments), so it is only used as a
        fallback when the name-only pass finds nothing, to still catch
        interpreted scripts and Electron-style apps that don't carry
        meaningful identifying information in their process name alone.

        RIYA's own process and every one of its ancestors (the shell
        that launched it, etc.) are always excluded from matching, so
        this tool can never terminate the process running it or
        something upstream of it.

        The same psutil/os.kill primitives that `process.list` in
        riya/tools/builtin/process.py uses are employed here, kept
        independent rather than imported since the two modules have no
        shared dependency today.

        dry_run=True runs the exact same matching logic but never sends
        a signal — every matched entry's "terminated" key is False
        (nothing was attempted), so callers can preview the blast
        radius before anything actually runs.

        A name matching zero processes is not an error: it returns an
        empty match list. A name matching several processes closes all
        of them.
        """

        self._validate_application(name)

        if not isinstance(force, bool):
            raise TypeError(
                "force must be a boolean."
            )

        if not isinstance(dry_run, bool):
            raise TypeError(
                "dry_run must be a boolean."
            )

        needle = name.lower()
        signal_to_send = signal.SIGKILL if force else signal.SIGTERM

        excluded_pids = self._self_and_ancestor_pids()

        candidates = list(psutil.process_iter(["pid", "name"]))

        name_matches = [
            proc
            for proc in candidates
            if proc.info["pid"] not in excluded_pids
            and needle in (proc.info["name"] or "").lower()
        ]

        if name_matches:
            targets = name_matches
        else:
            targets = []

            for proc in candidates:
                if proc.info["pid"] in excluded_pids:
                    continue

                try:
                    cmdline = proc.cmdline()
                    cmdline_str = " ".join(cmdline).lower()
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    continue

                if needle in cmdline_str:
                    targets.append(proc)

        matched = []

        for proc in targets:
            process_name = proc.info["name"] or ""
            terminated = False

            if not dry_run:
                try:
                    os.kill(proc.info["pid"], signal_to_send)
                    terminated = True

                except ProcessLookupError:
                    terminated = False

                except PermissionError:
                    terminated = False

            matched.append(
                {
                    "pid": proc.info["pid"],
                    "name": process_name,
                    "terminated": terminated,
                }
            )

        return {
            "name": name,
            "matched": matched,
        }

    @staticmethod
    def _self_and_ancestor_pids() -> set[int]:
        """PIDs of the current process and every ancestor up the tree."""

        pids = {os.getpid()}

        try:
            current = psutil.Process(os.getpid())

            for ancestor in current.parents():
                pids.add(ancestor.pid)

        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

        return pids

    # ========================================================
    # INTERNAL VALIDATION
    # ========================================================

    @staticmethod
    def _validate_application(
        application: str,
    ) -> None:
        if not isinstance(
            application,
            str,
        ):
            raise TypeError(
                "application must be a string."
            )

        if not application.strip():
            raise ValueError(
                "application cannot be empty."
            )

        # Do not allow the application field itself to contain
        # whitespace-separated commands. Arguments belong in *args.
        if any(
            character.isspace()
            for character in application
        ):
            raise ValueError(
                "application must contain only the executable name or path."
            )

    @staticmethod
    def _validate_args(
        args,
    ) -> list[str]:
        validated = []

        for argument in args:
            if not isinstance(
                argument,
                str,
            ):
                raise TypeError(
                    "Application arguments must be strings."
                )

            validated.append(argument)

        return validated


def create_application_tools() -> list[Tool]:
    """
    Create the RIYA application launcher tools.
    """

    launcher = ApplicationLauncher()

    return [
        Tool(
            name="app.launch",
            description=(
                "Launch an installed application or executable."
            ),
            handler=launcher.launch,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "application",
                "tags": [
                    "builtin",
                    "application",
                    "launcher",
                ],
                "capabilities": [
                    "execute",
                    "launch",
                ],
                "input_description": (
                    "Application name, optional string arguments, "
                    "and optional wait flag."
                ),
                "output_description": (
                    "Application executable, process ID and launch state."
                ),
                "risk": "dangerous",
            },
        ),
        Tool(
            name="app.exists",
            description=(
                "Check whether an application is available."
            ),
            handler=launcher.exists,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "application",
                "tags": [
                    "builtin",
                    "application",
                    "inspect",
                ],
                "capabilities": [
                    "read",
                    "inspect",
                ],
                "input_description": (
                    "Application executable name."
                ),
                "output_description": (
                    "Boolean indicating whether the executable exists."
                ),
                "risk": "safe",
            },
        ),
        Tool(
            name="app.which",
            description=(
                "Resolve the executable path of an application."
            ),
            handler=launcher.which,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "application",
                "tags": [
                    "builtin",
                    "application",
                    "inspect",
                ],
                "capabilities": [
                    "read",
                    "inspect",
                ],
                "input_description": (
                    "Application executable name."
                ),
                "output_description": (
                    "Resolved executable path or None."
                ),
                "risk": "safe",
            },
        ),
        Tool(
            name="app.open",
            description=(
                "Open a file, directory, or URL with the OS default application."
            ),
            handler=launcher.open,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "application",
                "tags": [
                    "builtin",
                    "application",
                    "launcher",
                ],
                "capabilities": [
                    "execute",
                    "launch",
                ],
                "input_description": (
                    "File, directory, or URL to open."
                ),
                "output_description": (
                    "Launcher information and process ID when available."
                ),
                "risk": "dangerous",
            },
        ),
        Tool(
            name="app.close",
            description=(
                "Close running application(s) matching a name."
            ),
            handler=launcher.close,
            input_schema={
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": (
                            "Substring to match against running "
                            "process names and command lines, "
                            "case-insensitive."
                        ),
                    },
                    "force": {
                        "type": "boolean",
                        "description": (
                            "Use SIGKILL instead of SIGTERM."
                        ),
                    },
                    "dry_run": {
                        "type": "boolean",
                        "description": (
                            "Preview matched processes without "
                            "terminating any of them."
                        ),
                    },
                },
                "required": ["name"],
            },
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "application",
                "tags": [
                    "builtin",
                    "application",
                    "process",
                ],
                "capabilities": [
                    "kill",
                    "execute",
                ],
                "input_description": (
                    "Application/process name substring, "
                    "and optional force flag."
                ),
                "output_description": (
                    "List of matched processes and whether each "
                    "was terminated."
                ),
                "risk": "dangerous",
            },
        ),
    ]

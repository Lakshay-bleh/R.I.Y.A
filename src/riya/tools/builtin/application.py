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
    ) -> dict[str, Any]:
        """
        Close running application(s) whose process name or command line
        contains `name` (case-insensitive substring match). Matches
        against both proc.name() and proc.cmdline() because many real
        processes (interpreted scripts, Electron-based apps, etc.) don't
        carry meaningful identifying information in their OS process name
        alone; the full command line is often more precise.

        The same psutil/os.kill primitives that `process.list` in
        riya/tools/builtin/process.py uses are employed here, kept
        independent rather than imported since the two modules have no
        shared dependency today.

        A name matching zero processes is not an error: it returns an
        empty match list. A name matching several processes closes all
        of them.
        """

        self._validate_application(name)

        if not isinstance(force, bool):
            raise TypeError(
                "force must be a boolean."
            )

        needle = name.lower()
        signal_to_send = signal.SIGKILL if force else signal.SIGTERM

        matched = []

        for proc in psutil.process_iter(["pid", "name"]):
            process_name = proc.info["name"] or ""

            # Check if needle is in the process name
            if needle in process_name.lower():
                found = True
            else:
                # Also check the command line for a match
                found = False
                try:
                    cmdline = proc.cmdline()
                    cmdline_str = " ".join(cmdline).lower()
                    if needle in cmdline_str:
                        found = True
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    # If we can't read the command line, just use the name match
                    pass

            if not found:
                continue

            terminated = False

            try:
                os.kill(proc.info["pid"], signal_to_send)
                terminated = True

            except ProcessLookupError:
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

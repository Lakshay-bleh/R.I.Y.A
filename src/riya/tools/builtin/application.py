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
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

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
    ]

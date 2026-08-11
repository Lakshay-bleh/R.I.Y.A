import getpass
import os
import platform
import socket
import sys

from riya.tools.definition import Tool


class SystemInfoTool:
    """
    RIYA built-in system information capability.

    Read-only information about the machine running RIYA.
    """

    def os(self) -> dict:
        return {
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
        }

    def hostname(self) -> str:
        return socket.gethostname()

    def architecture(self) -> str:
        return platform.machine()

    def python(self) -> str:
        return platform.python_version()

    def cpu(self) -> dict:
        return {
            "count": os.cpu_count(),
            "processor": platform.processor(),
        }

    def memory(self) -> dict:
        """
        Return basic memory information.

        Linux /proc/meminfo is used when available.
        """

        meminfo = "/proc/meminfo"

        if not os.path.exists(meminfo):
            return {}

        result = {}

        with open(
            meminfo,
            "r",
            encoding="utf-8",
        ) as file:
            for line in file:
                parts = line.split()

                if len(parts) < 2:
                    continue

                key = parts[0].rstrip(":")

                try:
                    value = int(parts[1])
                except ValueError:
                    continue

                unit = (
                    parts[2]
                    if len(parts) > 2
                    else None
                )

                result[key] = {
                    "value": value,
                    "unit": unit,
                }

        return result

    def user(self) -> str:
        return getpass.getuser()

    def info(self) -> dict:
        """
        Return a combined system information snapshot.
        """

        return {
            "os": self.os(),
            "hostname": self.hostname(),
            "architecture": self.architecture(),
            "python": self.python(),
            "cpu": self.cpu(),
            "memory": self.memory(),
            "user": self.user(),
        }


def create_system_info_tools() -> list[Tool]:
    """
    Create the RIYA system information tools.
    """

    system = SystemInfoTool()

    return [
        Tool(
            name="system.os",
            description="Get operating system information.",
            handler=system.os,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "system",
                "tags": [
                    "builtin",
                    "system",
                    "read",
                ],
                "capabilities": [
                    "read",
                    "inspect",
                ],
                "input_description": (
                    "No arguments."
                ),
                "output_description": (
                    "Operating system information."
                ),
                "risk": "safe",
            },
        ),
        Tool(
            name="system.hostname",
            description="Get the machine hostname.",
            handler=system.hostname,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "system",
                "tags": [
                    "builtin",
                    "system",
                    "read",
                ],
                "capabilities": [
                    "read",
                    "inspect",
                ],
                "input_description": (
                    "No arguments."
                ),
                "output_description": (
                    "Machine hostname."
                ),
                "risk": "safe",
            },
        ),
        Tool(
            name="system.architecture",
            description="Get the machine architecture.",
            handler=system.architecture,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "system",
                "tags": [
                    "builtin",
                    "system",
                    "read",
                ],
                "capabilities": [
                    "read",
                    "inspect",
                ],
                "input_description": (
                    "No arguments."
                ),
                "output_description": (
                    "Machine architecture."
                ),
                "risk": "safe",
            },
        ),
        Tool(
            name="system.python",
            description="Get the running Python version.",
            handler=system.python,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "system",
                "tags": [
                    "builtin",
                    "system",
                    "read",
                ],
                "capabilities": [
                    "read",
                    "inspect",
                ],
                "input_description": (
                    "No arguments."
                ),
                "output_description": (
                    "Python version string."
                ),
                "risk": "safe",
            },
        ),
        Tool(
            name="system.cpu",
            description="Get CPU information.",
            handler=system.cpu,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "system",
                "tags": [
                    "builtin",
                    "system",
                    "read",
                ],
                "capabilities": [
                    "read",
                    "inspect",
                ],
                "input_description": (
                    "No arguments."
                ),
                "output_description": (
                    "CPU count and processor information."
                ),
                "risk": "safe",
            },
        ),
        Tool(
            name="system.memory",
            description="Get system memory information.",
            handler=system.memory,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "system",
                "tags": [
                    "builtin",
                    "system",
                    "read",
                ],
                "capabilities": [
                    "read",
                    "inspect",
                ],
                "input_description": (
                    "No arguments."
                ),
                "output_description": (
                    "System memory information."
                ),
                "risk": "safe",
            },
        ),
        Tool(
            name="system.user",
            description="Get the current operating system user.",
            handler=system.user,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "system",
                "tags": [
                    "builtin",
                    "system",
                    "read",
                ],
                "capabilities": [
                    "read",
                    "inspect",
                ],
                "input_description": (
                    "No arguments."
                ),
                "output_description": (
                    "Current operating system username."
                ),
                "risk": "safe",
            },
        ),
        Tool(
            name="system.info",
            description="Get a complete system information snapshot.",
            handler=system.info,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "system",
                "tags": [
                    "builtin",
                    "system",
                    "read",
                ],
                "capabilities": [
                    "read",
                    "inspect",
                ],
                "input_description": (
                    "No arguments."
                ),
                "output_description": (
                    "Combined system information."
                ),
                "risk": "safe",
            },
        ),
    ]


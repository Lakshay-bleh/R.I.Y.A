from pathlib import Path
import os
import signal

from riya.tools.definition import Tool


class ProcessTool:
    """
    RIYA built-in process capability.

    Provides process inspection and controlled process termination.
    """

    def list(self) -> list[dict]:
        """
        Return basic information about running processes.

        Uses /proc on Linux.
        """

        processes = []

        proc = Path("/proc")

        if not proc.exists():
            raise RuntimeError(
                "Process inspection requires /proc."
            )

        for entry in proc.iterdir():
            if not entry.name.isdigit():
                continue

            pid = int(entry.name)

            name = ""

            try:
                name = (
                    entry / "comm"
                ).read_text(
                    encoding="utf-8"
                ).strip()

            except (FileNotFoundError, PermissionError):
                continue

            processes.append(
                {
                    "pid": pid,
                    "name": name,
                }
            )

        processes.sort(
            key=lambda process: process["pid"]
        )

        return processes

    def get(self, pid: int) -> dict | None:
        """
        Return information about one process.
        """

        if isinstance(pid, bool) or not isinstance(pid, int):
            raise TypeError(
                "pid must be an integer."
            )

        if pid <= 0:
            raise ValueError(
                "pid must be greater than zero."
            )

        proc = Path("/proc") / str(pid)

        if not proc.exists():
            return None

        try:
            name = (
                proc / "comm"
            ).read_text(
                encoding="utf-8"
            ).strip()

        except (FileNotFoundError, PermissionError):
            return None

        return {
            "pid": pid,
            "name": name,
        }

    def exists(self, pid: int) -> bool:
        """
        Check whether a process exists.
        """

        return self.get(pid) is not None

    def kill(
        self,
        pid: int,
        force: bool = False,
    ) -> bool:
        """
        Terminate a process.

        SIGTERM is used by default.
        SIGKILL is used when force=True.
        """

        if isinstance(pid, bool) or not isinstance(pid, int):
            raise TypeError(
                "pid must be an integer."
            )

        if pid <= 0:
            raise ValueError(
                "pid must be greater than zero."
            )

        if isinstance(force, bool) is False:
            raise TypeError(
                "force must be a boolean."
            )

        signal_to_send = (
            signal.SIGKILL
            if force
            else signal.SIGTERM
        )

        try:
            os.kill(
                pid,
                signal_to_send,
            )

        except ProcessLookupError:
            return False

        return True


def create_process_tools() -> list[Tool]:
    """
    Create the RIYA process tools.
    """

    process = ProcessTool()

    return [
        Tool(
            name="process.list",
            description="List running system processes.",
            handler=process.list,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "process",
                "tags": [
                    "builtin",
                    "process",
                    "read",
                ],
                "capabilities": [
                    "read",
                    "list",
                    "inspect",
                ],
                "input_description": (
                    "No arguments."
                ),
                "output_description": (
                    "List of process IDs and names."
                ),
                "risk": "safe",
            },
        ),
        Tool(
            name="process.get",
            description="Inspect a running process.",
            handler=process.get,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "process",
                "tags": [
                    "builtin",
                    "process",
                    "read",
                ],
                "capabilities": [
                    "read",
                    "inspect",
                ],
                "input_description": (
                    "Process ID."
                ),
                "output_description": (
                    "Process information or None."
                ),
                "risk": "safe",
            },
        ),
        Tool(
            name="process.exists",
            description="Check whether a process exists.",
            handler=process.exists,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "process",
                "tags": [
                    "builtin",
                    "process",
                    "read",
                ],
                "capabilities": [
                    "read",
                    "inspect",
                ],
                "input_description": (
                    "Process ID."
                ),
                "output_description": (
                    "Boolean indicating whether the process exists."
                ),
                "risk": "safe",
            },
        ),
        Tool(
            name="process.kill",
            description="Terminate a running process.",
            handler=process.kill,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "process",
                "tags": [
                    "builtin",
                    "process",
                    "dangerous",
                ],
                "capabilities": [
                    "kill",
                    "execute",
                ],
                "input_description": (
                    "Process ID and optional force flag."
                ),
                "output_description": (
                    "True if the termination signal was sent."
                ),
                "risk": "dangerous",
            },
        ),
    ]

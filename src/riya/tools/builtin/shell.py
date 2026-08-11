from subprocess import CompletedProcess, run

from riya.tools.definition import Tool


class ShellTool:
    """
    RIYA built-in shell capability.

    Commands are executed as subprocesses without invoking a shell
    interpreter by default. This keeps command arguments explicit and
    avoids accidental shell expansion.
    """

    def execute(
        self,
        command: str,
        timeout: float | None = None,
    ) -> dict:
        if not isinstance(command, str):
            raise TypeError(
                "command must be a string."
            )

        command = command.strip()

        if not command:
            raise ValueError(
                "command cannot be empty."
            )

        if timeout is not None:
            if isinstance(timeout, bool):
                raise ValueError(
                    "timeout must be a positive number."
                )

            if not isinstance(
                timeout,
                (int, float),
            ):
                raise ValueError(
                    "timeout must be a positive number."
                )

            if timeout <= 0:
                raise ValueError(
                    "timeout must be greater than zero."
                )

        completed: CompletedProcess = run(
            command.split(),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )

        return {
            "command": command,
            "returncode": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
        }


def create_shell_tool() -> Tool:
    """
    Create the RIYA shell tool.
    """

    shell = ShellTool()

    return Tool(
        name="shell.execute",
        description="Execute a system command.",
        handler=shell.execute,
        metadata={
            "version": "1.0.0",
            "author": "RIYA",
            "category": "shell",
            "tags": [
                "builtin",
                "shell",
                "execute",
            ],
            "capabilities": [
                "execute",
                "shell",
            ],
            "input_description": (
                "A system command and optional timeout."
            ),
            "output_description": (
                "Command, exit code, stdout and stderr."
            ),
            "risk": "dangerous",
        },
    )

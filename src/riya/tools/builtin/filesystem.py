import os
from pathlib import Path
from typing import Any

from riya.tools.definition import Tool


def resolve(path) -> Path:
    """Paths come from users and models: honour ~ and $VARS instead of
    silently creating a folder literally named '~' in the working directory."""

    return Path(os.path.expandvars(str(path))).expanduser()


class FilesystemTool:
    """
    RIYA built-in filesystem capability.

    Provides controlled file and directory operations through
    the Tool framework.
    """

    def exists(self, path: str) -> bool:
        return resolve(path).exists()

    def list(self, path: str = ".") -> list[str]:
        directory = resolve(path)

        if not directory.exists():
            raise FileNotFoundError(
                f"Path does not exist: {path}"
            )

        if not directory.is_dir():
            raise NotADirectoryError(
                f"Not a directory: {path}"
            )

        return sorted(
            item.name
            for item in directory.iterdir()
        )

    def read(self, path: str) -> str:
        file = resolve(path)

        if not file.exists():
            raise FileNotFoundError(
                f"File does not exist: {path}"
            )

        if not file.is_file():
            raise IsADirectoryError(
                f"Not a file: {path}"
            )

        return file.read_text(
            encoding="utf-8"
        )

    def write(
        self,
        path: str,
        content: str,
    ) -> bool:
        file = resolve(path)

        file.write_text(
            content,
            encoding="utf-8",
        )

        return True

    def mkdir(self, path: str) -> bool:
        directory = resolve(path)

        directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        return True

    def delete(self, path: str) -> bool:
        target = resolve(path)

        if not target.exists():
            return False

        if target.is_dir():
            target.rmdir()
        else:
            target.unlink()

        return True


def create_filesystem_tools() -> list[Tool]:
    """
    Create the filesystem tools exposed to RIYA.

    Each operation is represented as an independent Tool so that
    permissions and approvals can be applied individually.
    """

    filesystem = FilesystemTool()

    return [
        Tool(
            name="filesystem.exists",
            description="Check whether a file or directory exists.",
            handler=filesystem.exists,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "filesystem",
                "tags": [
                    "builtin",
                    "filesystem",
                    "read",
                ],
                "capabilities": [
                    "read",
                    "inspect",
                ],
                "input_description": "Path to inspect.",
                "output_description": "Boolean indicating whether the path exists.",
                "risk": "safe",
            },
        ),
        Tool(
            name="filesystem.list",
            description="List the contents of a directory.",
            handler=filesystem.list,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "filesystem",
                "tags": [
                    "builtin",
                    "filesystem",
                    "read",
                ],
                "capabilities": [
                    "read",
                    "list",
                ],
                "input_description": "Directory path.",
                "output_description": "Sorted list of directory entries.",
                "risk": "safe",
            },
        ),
        Tool(
            name="filesystem.read",
            description="Read the text contents of a file.",
            handler=filesystem.read,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "filesystem",
                "tags": [
                    "builtin",
                    "filesystem",
                    "read",
                ],
                "capabilities": [
                    "read",
                ],
                "input_description": "Path to a text file.",
                "output_description": "File contents as text.",
                "risk": "safe",
            },
        ),
        Tool(
            name="filesystem.write",
            description="Write text contents to a file.",
            handler=filesystem.write,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "filesystem",
                "tags": [
                    "builtin",
                    "filesystem",
                    "write",
                ],
                "capabilities": [
                    "write",
                ],
                "input_description": "File path and text content.",
                "output_description": "True when the write succeeds.",
                "risk": "dangerous",
            },
        ),
        Tool(
            name="filesystem.mkdir",
            description="Create a directory.",
            handler=filesystem.mkdir,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "filesystem",
                "tags": [
                    "builtin",
                    "filesystem",
                    "write",
                ],
                "capabilities": [
                    "write",
                ],
                "input_description": "Directory path.",
                "output_description": "True when the directory exists.",
                "risk": "dangerous",
            },
        ),
        Tool(
            name="filesystem.delete",
            description="Delete a file or an empty directory.",
            handler=filesystem.delete,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "filesystem",
                "tags": [
                    "builtin",
                    "filesystem",
                    "delete",
                ],
                "capabilities": [
                    "delete",
                    "write",
                ],
                "input_description": "Path to delete.",
                "output_description": "True if something was deleted.",
                "risk": "dangerous",
            },
        ),
    ]
# src/jarvis/commands/rmdir.py

from pathlib import Path


def rmdir(args):
    if not args:
        print("Usage: rmdir <directory>")
        return

    for directory in args:
        path = Path(directory).expanduser()

        if not path.is_absolute():
            path = Path.cwd() / path

        path = path.resolve()

        if not path.exists():
            print(f"rmdir: '{directory}' not found")
            continue

        if not path.is_dir():
            print(f"rmdir: '{directory}' is not a directory")
            continue

        try:
            path.rmdir()
            print(f"Directory removed: {directory}")

        except OSError:
            print(
                f"rmdir: '{directory}' is not empty"
            )
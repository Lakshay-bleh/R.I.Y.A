# src/jarvis/commands/cp.py

from pathlib import Path
import shutil


def cp(args):
    if len(args) != 2:
        print("Usage: cp <source> <destination>")
        return

    source = Path(args[0]).expanduser()
    destination = Path(args[1]).expanduser()

    if not source.is_absolute():
        source = Path.cwd() / source

    if not destination.is_absolute():
        destination = Path.cwd() / destination

    source = source.resolve()
    destination = destination.resolve()

    if not source.exists():
        print(f"cp: '{args[0]}' not found")
        return

    if source.is_dir():
        print(f"cp: '{args[0]}' is a directory")
        return

    try:
        if destination.is_dir():
            destination = destination / source.name

        shutil.copy2(source, destination)
        print("Copied successfully.")

    except Exception as e:
        print(f"cp: {e}")
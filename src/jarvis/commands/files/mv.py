# src/jarvis/commands/mv.py

from pathlib import Path
import shutil


def mv(args):
    if len(args) != 2:
        print("Usage: mv <source> <destination>")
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
        print(f"mv: '{args[0]}' not found")
        return

    try:
        if destination.is_dir():
            destination = destination / source.name

        shutil.move(str(source), str(destination))
        print("Moved successfully.")

    except Exception as e:
        print(f"mv: {e}")
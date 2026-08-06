from pathlib import Path
import os


def cd(args):
    if not args:
        print("Usage: cd <directory>")
        return

    destination = Path(args[0]).expanduser()

    # Convert relative path to absolute path
    if not destination.is_absolute():
        destination = Path.cwd() / destination

    # Resolve things like "." and ".."
    destination = destination.resolve()

    if not destination.exists():
        print(f"cd: no such file or directory: {destination}")
        return

    if not destination.is_dir():
        print(f"cd: not a directory: {destination}")
        return

    os.chdir(destination)

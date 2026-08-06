from pathlib import Path
import shutil

def cp(args):
    if len(args) != 2:
        print("Usage: cp <source> <destination>")
        return

    source = Path(args[0]).expanduser()
    destination = Path(args[1]).expanduser()

    shutil.copy2(source, destination)

    print("Copied successfully.")
from pathlib import Path
import shutil

def mv(args):
    if len(args) != 2:
        print("Usage: mv <source> <destination>")
        return

    source = Path(args[0]).expanduser()
    destination = Path(args[1]).expanduser()

    shutil.move(source, destination)

    print("Moved successfully.")
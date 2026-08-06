from pathlib import Path

def rmdir(args):
    if not args:
        print("Usage: rmdir <directory>")
        return

    path = Path(args[0]).expanduser()

    if not path.is_absolute():
        path = Path.cwd() / path

    path.rmdir()

    print("Directory removed.")
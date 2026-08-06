from pathlib import Path


def read(args):
    if not args:
        print("Usage: read <file>")
        return

    path = Path(args[0]).expanduser()

    if not path.is_absolute():
        path = Path.cwd() / path

    if not path.exists():
        print(f"read: '{args[0]}' does not exist")
        return

    if path.is_dir():
        print(f"read: '{args[0]}' is a directory")
        return

    try:
        print(path.read_text())
    except Exception as e:
        print(f"read: {e}")
from pathlib import Path

def cat(args):
    if not args:
        print("Usage: cat <file>")
        return

    path = Path(args[0]).expanduser()

    if not path.is_absolute():
        path = Path.cwd() / path

    if not path.exists():
        print("File not found.")
        return

    if path.is_dir():
        print("Cannot read a directory.")
        return

    print(path.read_text())
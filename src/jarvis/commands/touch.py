from pathlib import Path


def mkdir(args):
    if not args:
        print("Usage: mkdir <directory>")
        return

    for directory in args:
        path = Path(directory).expanduser()

        if not path.is_absolute():
            path = Path.cwd() / path

        if path.exists():
            print(f"mkdir: '{directory}' already exists")
            continue

        path.mkdir()

        print(f"Created directory: {path.name}")
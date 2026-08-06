from pathlib import Path


def touch(args):
    if not args:
        print("Usage: touch <file>")
        return

    for file in args:
        path = Path(file).expanduser()

        if not path.is_absolute():
            path = Path.cwd() / path

        if path.exists():
            print(f"touch: '{file}' already exists")
            continue

        path.touch(exist_ok=True)

        print(f"Created file: {path.name}")
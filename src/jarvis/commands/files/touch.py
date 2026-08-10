from pathlib import Path


def touch(args, workspace=None):
    if not args:
        print("Usage: touch <file>")
        return

    for file in args:
        path = Path(file).expanduser()

        if not path.is_absolute():
            path = Path.cwd() / path

        path = path.resolve()

        if path.exists():
            print(f"touch: '{file}' already exists")
            continue

        try:
            path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            path.touch()

            print(f"Created file: {path.name}")

        except OSError as e:
            print(f"touch: cannot create '{file}': {e}")
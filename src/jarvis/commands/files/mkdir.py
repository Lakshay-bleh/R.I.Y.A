from pathlib import Path


def mkdir(args, workspace=None):
    if not args:
        print("Usage: mkdir <directory>")
        return

    for directory in args:

        path = Path(directory).expanduser()

        # Relative paths are resolved from the current directory.
        if not path.is_absolute():
            path = Path.cwd() / path

        path = path.resolve()

        if path.exists():
            print(f"mkdir: '{directory}' already exists")
            continue

        try:
            path.mkdir(
                parents=True,
                exist_ok=True,
            )

            print(f"Created directory: {path.name}")

        except OSError as e:
            print(f"mkdir: cannot create '{directory}': {e}")
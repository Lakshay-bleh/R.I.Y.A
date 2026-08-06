from pathlib import Path


def mkdir(args):
    if not args:
        print("Usage: mkdir <directory>")
        return

    for directory in args:
        # convert to a path . expanded in path 
        path = Path(directory).expanduser()

        if not path.is_absolute():
            # relative path
            path = Path.cwd() / path

        if path.exists():
            #skip if it already exists
            print(f"mkdir: '{directory}' already exists")
            continue

        path.mkdir(parents=True, exist_ok=True)

        print(f"Created directory: {path.name}")
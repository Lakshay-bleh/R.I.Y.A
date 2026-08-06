from pathlib import Path

def rm(args):
    if not args:
        print("Usage: rm <file>")
        return

    for file in args:
        path = Path(file).expanduser()

        if not path.is_absolute():
            path = Path.cwd() / path

        if not path.exists():
            print(f"{file} not found")
            continue

        if path.is_dir():
            print(f"{file} is a directory")
            continue

        path.unlink()

        print(f"Deleted {file}")
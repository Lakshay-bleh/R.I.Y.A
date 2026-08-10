from pathlib import Path


def cat(args, workspace=None):
    if not args:
        print("Usage: cat <file>")
        return

    for file in args:
        path = Path(file).expanduser()

        if not path.is_absolute():
            path = Path.cwd() / path

        path = path.resolve()

        if not path.exists():
            print(f"cat: '{file}': No such file or directory")
            continue

        if path.is_dir():
            print(f"cat: '{file}': Is a directory")
            continue

        try:
            print(path.read_text(encoding="utf-8"))

        except OSError as e:
            print(f"cat: cannot read '{file}': {e}")
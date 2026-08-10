from pathlib import Path
import shutil


def rm(args, workspace=None):
    if not args:
        print("Usage: rm <file>")
        return

    for file in args:
        path = Path(file).expanduser()

        if not path.is_absolute():
            path = Path.cwd() / path

        path = path.resolve()

        if not path.exists():
            print(f"rm: '{file}': No such file or directory")
            continue

        if path.is_dir():
            print(
                f"rm: '{file}': Is a directory "
                "(use a directory removal command)"
            )
            continue

        try:
            path.unlink()
            print(f"Deleted {file}")

        except OSError as e:
            print(f"rm: cannot delete '{file}': {e}")
from pathlib import Path


def ls(args, workspace=None):
    if args:
        directory = Path(args[0]).expanduser()
    else:
        directory = Path.cwd()

    if not directory.is_absolute():
        directory = Path.cwd() / directory

    directory = directory.resolve()

    if not directory.exists():
        print(
            f"ls: cannot access '{directory}': "
            "No such file or directory"
        )
        return

    if not directory.is_dir():
        print(
            f"ls: '{directory}' is not a directory"
        )
        return

    for item in sorted(directory.iterdir()):
        if item.is_dir():
            print("[DIR]", item.name)
        else:
            print("     ", item.name)
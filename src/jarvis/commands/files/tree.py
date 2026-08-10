# src/jarvis/commands/tree.py

from pathlib import Path


def tree(args):
    root = Path(args[0]).expanduser() if args else Path.cwd()

    if not root.is_absolute():
        root = Path.cwd() / root

    root = root.resolve()

    if not root.exists():
        print(f"tree: '{root}' not found")
        return

    if not root.is_dir():
        print(f"tree: '{root}' is not a directory")
        return

    print(root.name)

    def walk(directory, prefix=""):
        try:
            items = sorted(
                directory.iterdir(),
                key=lambda p: (not p.is_dir(), p.name.lower()),
            )
        except PermissionError:
            print(prefix + "[Permission denied]")
            return

        for index, item in enumerate(items):
            last = index == len(items) - 1

            branch = "└── " if last else "├── "
            print(prefix + branch + item.name)

            if item.is_dir():
                extension = "    " if last else "│   "
                walk(item, prefix + extension)

    walk(root)
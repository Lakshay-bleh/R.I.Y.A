from pathlib import Path


def append(args):
    if len(args) < 2:
        print("Usage: append <file> <text>")
        return

    path = Path(args[0]).expanduser()

    if not path.is_absolute():
        path = Path.cwd() / path

    text = " ".join(args[1:])

    try:
        with path.open("a") as file:
            file.write(text + "\n")

        print(f"Appended to: {path.name}")

    except Exception as e:
        print(f"append: {e}")
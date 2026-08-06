from pathlib import Path


def write(args):
    if len(args) < 2:
        print("Usage: write <file> <text>")
        return

    path = Path(args[0]).expanduser()

    if not path.is_absolute():
        path = Path.cwd() / path

    text = " ".join(args[1:])

    try:
        path.write_text(text)
        print(f"Wrote to: {path.name}")

    except Exception as e:
        print(f"write: {e}")
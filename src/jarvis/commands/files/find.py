from pathlib import Path

def find(args):
    if not args:
        print("Usage: find <name>")
        return

    name = args[0]

    for file in Path.cwd().rglob("*"):
        if file.name == name:
            print(file)
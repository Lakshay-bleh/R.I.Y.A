from pathlib import Path

def tree(args):

    def walk(folder, indent=""):
        for item in sorted(folder.iterdir()):
            print(indent + item.name)

            if item.is_dir():
                walk(item, indent + "    ")

    walk(Path.cwd())
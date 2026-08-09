import json
import shutil
from pathlib import Path


WORKSPACE_ROOT = Path.home() / ".jarvis" / "workspaces"
STATE_FILE = Path.home() / ".jarvis" / "workspace.json"


def ensure_root():
    WORKSPACE_ROOT.mkdir(
        parents=True,
        exist_ok=True,
    )


def workspace_path(name: str) -> Path:
    return WORKSPACE_ROOT / name


def metadata_path(name: str) -> Path:
    return workspace_path(name) / ".jarvis" / "workspace.json"


def create(name: str):

    ensure_root()

    path = workspace_path(name)

    if path.exists():
        return False, f"Workspace '{name}' already exists."

    path.mkdir(parents=True)

    metadata_dir = path / ".jarvis"
    metadata_dir.mkdir()

    metadata = {
        "name": name,
        "version": "1.0",
    }

    with open(
        metadata_dir / "workspace.json",
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            metadata,
            file,
            indent=4,
        )

    return True, f"Created workspace: {name}"


def list_workspaces():

    ensure_root()

    workspaces = [
        path.name
        for path in WORKSPACE_ROOT.iterdir()
        if path.is_dir()
    ]

    workspaces.sort()

    if not workspaces:
        return True, "No workspaces found."

    return True, "\n".join(workspaces)


def exists(name: str):
    return workspace_path(name).is_dir()


def open_workspace(name: str):

    if not exists(name):
        return False, f"Workspace '{name}' does not exist."

    path = workspace_path(name)

    return True, str(path)


def set_current(name: str):

    if not exists(name):
        return False, f"Workspace '{name}' does not exist."

    STATE_FILE.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    data = {
        "workspace": name,
    }

    with open(
        STATE_FILE,
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            data,
            file,
            indent=4,
        )

    return True, name


def get_current():

    if not STATE_FILE.exists():
        return None

    try:

        with open(
            STATE_FILE,
            "r",
            encoding="utf-8",
        ) as file:

            data = json.load(file)

        name = data.get("workspace")

        if name and exists(name):
            return name

    except Exception:
        pass

    return None

def clear_current():

    if not STATE_FILE.exists():
        return False, "No active workspace."

    STATE_FILE.unlink(
        missing_ok=True
    )

    return True, "Workspace closed."

def delete(name: str):

    path = workspace_path(name)

    if not path.exists():
        return False, f"Workspace '{name}' does not exist."

    current = get_current()

    if current == name:
        STATE_FILE.unlink(
            missing_ok=True
        )

    shutil.rmtree(path)

    return True, f"Deleted workspace: {name}"


def info(name: str):

    path = workspace_path(name)

    if not path.exists():
        return False, f"Workspace '{name}' does not exist."

    metadata_file = metadata_path(name)

    if not metadata_file.exists():
        return False, "Workspace metadata is missing."

    with open(
        metadata_file,
        "r",
        encoding="utf-8",
    ) as file:

        metadata = json.load(file)

    current = get_current()

    active = "yes" if current == name else "no"

    lines = [
        f"Name: {metadata.get('name', name)}",
        f"Version: {metadata.get('version', 'unknown')}",
        f"Path: {path}",
        f"Active: {active}",
    ]

    return True, "\n".join(lines)
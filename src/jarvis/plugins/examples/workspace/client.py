import json
import os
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
    return (
        workspace_path(name)
        / ".jarvis"
        / "workspace.json"
    )


def ensure_workspace_metadata(name: str):
    path = metadata_path(name)

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    if not path.exists():
        metadata = {
            "name": name,
            "version": "1.0",
            "current_directory": str(
                workspace_path(name)
            ),
        }

        with path.open(
            "w",
            encoding="utf-8",
        ) as file:
            json.dump(
                metadata,
                file,
                indent=4,
            )


def create(name: str):

    ensure_root()

    path = workspace_path(name)

    if path.exists():
        return (
            False,
            f"Workspace '{name}' already exists.",
        )

    path.mkdir(
        parents=True,
    )

    metadata_dir = path / ".jarvis"

    metadata_dir.mkdir()

    metadata = {
        "name": name,
        "version": "1.0",
        "current_directory": str(path),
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

    return (
        True,
        f"Created workspace: {name}",
    )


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
        return (
            False,
            f"Workspace '{name}' does not exist.",
        )

    path = workspace_path(name)

    ensure_workspace_metadata(name)

    return True, str(path)


def set_current(name: str):

    if not exists(name):
        return (
            False,
            f"Workspace '{name}' does not exist.",
        )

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


def get_workspace_directory(name: str):

    if not exists(name):
        return (
            False,
            f"Workspace '{name}' does not exist.",
        )

    ensure_workspace_metadata(name)

    metadata_file = metadata_path(name)

    try:

        with metadata_file.open(
            "r",
            encoding="utf-8",
        ) as file:

            metadata = json.load(file)

    except (
        OSError,
        json.JSONDecodeError,
    ):
        return (
            False,
            "Workspace metadata is invalid.",
        )

    directory = metadata.get(
        "current_directory"
    )

    if not directory:
        directory = str(
            workspace_path(name)
        )

    directory = Path(directory).expanduser()

    if not directory.is_absolute():
        directory = (
            workspace_path(name)
            / directory
        )

    try:
        directory = directory.resolve()

    except OSError:
        return (
            False,
            "Workspace directory could not be resolved.",
        )

    if not directory.exists():
        directory = workspace_path(name)

    if not directory.is_dir():
        directory = workspace_path(name)

    return True, str(directory)


def set_workspace_directory(
    name: str,
    directory,
):

    if not exists(name):
        return (
            False,
            f"Workspace '{name}' does not exist.",
        )

    workspace_root = (
        workspace_path(name)
        .resolve()
    )

    directory = Path(directory).expanduser()

    if not directory.is_absolute():
        directory = (
            Path.cwd() / directory
        )

    try:
        directory = directory.resolve()

    except OSError:
        return (
            False,
            "Directory could not be resolved.",
        )

    # A workspace's saved directory must remain
    # inside that workspace.
    try:
        directory.relative_to(
            workspace_root
        )

    except ValueError:
        return (
            False,
            "Directory must be inside the workspace.",
        )

    if not directory.exists():
        return (
            False,
            f"Directory does not exist: {directory}",
        )

    if not directory.is_dir():
        return (
            False,
            f"Not a directory: {directory}",
        )

    ensure_workspace_metadata(name)

    metadata_file = metadata_path(name)

    try:

        with metadata_file.open(
            "r",
            encoding="utf-8",
        ) as file:

            metadata = json.load(file)

    except (
        OSError,
        json.JSONDecodeError,
    ):
        metadata = {
            "name": name,
            "version": "1.0",
        }

    metadata["current_directory"] = str(
        directory
    )

    try:

        with metadata_file.open(
            "w",
            encoding="utf-8",
        ) as file:

            json.dump(
                metadata,
                file,
                indent=4,
            )

    except OSError as e:
        return False, str(e)

    return True, str(directory)


def clear_current():

    if not STATE_FILE.exists():
        return False, "No active workspace."

    current = get_current()

    STATE_FILE.unlink(
        missing_ok=True
    )

    if current:
        return (
            True,
            f"Workspace closed: {current}",
        )

    return True, "Workspace closed."


def delete(name: str):

    path = workspace_path(name)

    if not path.exists():
        return (
            False,
            f"Workspace '{name}' does not exist.",
        )

    current = get_current()

    if current == name:
        return (
            False,
            f"Workspace '{name}' is active. "
            "Close it before deleting.",
        )

    shutil.rmtree(path)

    return (
        True,
        f"Deleted workspace: {name}",
    )


def info(name: str):

    path = workspace_path(name)

    if not path.exists():
        return (
            False,
            f"Workspace '{name}' does not exist.",
        )

    metadata_file = metadata_path(name)

    if not metadata_file.exists():
        return (
            False,
            "Workspace metadata is missing.",
        )

    try:

        with open(
            metadata_file,
            "r",
            encoding="utf-8",
        ) as file:

            metadata = json.load(file)

    except (
        OSError,
        json.JSONDecodeError,
    ):
        return (
            False,
            "Workspace metadata is invalid.",
        )

    current = get_current()

    active = (
        "yes"
        if current == name
        else "no"
    )

    success, directory = (
        get_workspace_directory(name)
    )

    if not success:
        directory = "unknown"

    lines = [
        f"Name:              "
        f"{metadata.get('name', name)}",

        f"Version:           "
        f"{metadata.get('version', 'unknown')}",

        f"Path:              {path}",

        f"Current directory: "
        f"{directory}",

        f"Active:            {active}",
    ]

    return True, "\n".join(lines)
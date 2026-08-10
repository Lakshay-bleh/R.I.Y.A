import json
from pathlib import Path

RIYA_DIR = (
    Path.home()
    / ".riya"
)

WORKSPACE_DIR = (
    RIYA_DIR
    / "workspaces"
)

REGISTRY_FILE = (
    RIYA_DIR
    / "workspaces.json"
)

def _default_registry():
    return {
        "workspaces": {},
        "current": None,
    }


def ensure_registry():
    RIYA_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    if not REGISTRY_FILE.exists():
        REGISTRY_FILE.write_text(
            json.dumps(
                _default_registry(),
                indent=4,
                sort_keys=True,
            ),
            encoding="utf-8",
        )


def load_registry():
    ensure_registry()

    try:
        data = json.loads(
            REGISTRY_FILE.read_text(
                encoding="utf-8"
            )
        )

    except (
        json.JSONDecodeError,
        OSError,
    ):
        data = _default_registry()

    if not isinstance(data, dict):
        data = _default_registry()

    if not isinstance(
        data.get("workspaces"),
        dict,
    ):
        data["workspaces"] = {}

    if (
        "current" not in data
        or (
            data["current"] is not None
            and not isinstance(
                data["current"],
                str,
            )
        )
    ):
        data["current"] = None

    return data


def save_registry(data):
    if not isinstance(data, dict):
        raise TypeError(
            "workspace registry must be a dictionary."
        )

    if not isinstance(
        data.get("workspaces"),
        dict,
    ):
        data["workspaces"] = {}

    if (
        "current" not in data
        or (
            data["current"] is not None
            and not isinstance(
                data["current"],
                str,
            )
        )
    ):
        data["current"] = None

    RIYA_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    REGISTRY_FILE.write_text(
        json.dumps(
            data,
            indent=4,
            sort_keys=True,
        ),
        encoding="utf-8",
    )


def create_workspace(
    name,
    path,
    description="",
    metadata=None,
    config=None,
):
    if metadata is None:
        metadata = {}

    if config is None:
        config = {}

    data = load_registry()

    if name in data["workspaces"]:
        return False

    data["workspaces"][name] = {
        "name": name,
        "path": str(path),
        "description": description,
        "metadata": dict(metadata),
        "config": dict(config),
    }

    save_registry(data)

    return True

RIYA_DIR = (
    Path.home()
    / ".riya"
)

WORKSPACE_DIR = (
    RIYA_DIR
    / "workspaces"
)

REGISTRY_FILE = (
    RIYA_DIR
    / "workspaces.json"
)
def register_workspace(
    name,
    path,
    description="",
    metadata=None,
    config=None,
):
    if metadata is None:
        metadata = {}

    if config is None:
        config = {}

    data = load_registry()

    data["workspaces"][name] = {
        "name": name,
        "path": str(path),
        "description": description,
        "metadata": dict(metadata),
        "config": dict(config),
    }

    save_registry(data)


def unregister_workspace(name):
    data = load_registry()

    if name not in data["workspaces"]:
        return False

    del data["workspaces"][name]

    if data.get("current") == name:
        data["current"] = None

    save_registry(data)

    return True


def workspace_exists(name):
    data = load_registry()

    return name in data["workspaces"]


def get_workspace(name):
    data = load_registry()

    return data["workspaces"].get(name)


def list_workspaces():
    data = load_registry()

    return dict(data["workspaces"])


def set_current_workspace(name):
    data = load_registry()

    if name is not None:
        if name not in data["workspaces"]:
            return False

    data["current"] = name

    save_registry(data)

    return True


def get_current_workspace():
    data = load_registry()

    current = data.get("current")

    if current is None:
        return None

    return data["workspaces"].get(current)


def get_current_workspace_name():
    data = load_registry()

    return data.get("current")


def clear_current_workspace():
    data = load_registry()

    data["current"] = None

    save_registry(data)

    return True
import json
from pathlib import Path
import os

from jarvis.plugins.examples.workspace.client import (
    workspace_path,
    exists,
)


def config_path(name: str) -> Path:
    return (
        workspace_path(name)
        / ".jarvis"
        / "config.json"
    )


def ensure_config(name: str):
    if not exists(name):
        return False, f"Workspace '{name}' does not exist."

    path = config_path(name)

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    if not path.exists():
        with path.open("w", encoding="utf-8") as file:
            json.dump({}, file, indent=4)

    return True, path


def load_config(name: str):
    success, result = ensure_config(name)

    if not success:
        return False, result

    try:
        with result.open("r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, dict):
            return False, "Workspace config must contain an object."

        return True, data

    except json.JSONDecodeError:
        return False, "Workspace config contains invalid JSON."


def save_config(name: str, data: dict):
    if not isinstance(data, dict):
        return False, "Workspace config must be a dictionary."

    success, result = ensure_config(name)

    if not success:
        return False, result

    with result.open("w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            indent=4,
        )

    return True, "Workspace configuration saved."


def get_config(name: str, key: str):
    success, data = load_config(name)

    if not success:
        return False, data

    if key not in data:
        return False, f"Configuration key '{key}' not found."

    return True, data[key]


def set_config(name: str, key: str, value):
    success, data = load_config(name)

    if not success:
        return False, data

    data[key] = value

    return save_config(name, data)


def reset_config(name: str):
    return save_config(name, {})


def reset_key(name: str, key: str):
    success, data = load_config(name)

    if not success:
        return False, data

    if key not in data:
        return False, f"Configuration key '{key}' not found."

    del data[key]

    return save_config(name, data)
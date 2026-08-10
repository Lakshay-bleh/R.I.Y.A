"""Workspace-local configuration: <workspace>/.riya/config.json

Moved out of the workspace example plugin. Core modules (config_resolver,
the config command) read workspace config, so it cannot live in a plugin that
a user is free to uninstall.

Every function returns (ok, value_or_message).
"""

import json

from riya.workspace import layout
from riya.workspace.registry import get_workspace


def _root(name):
    data = get_workspace(name)

    if data is None:
        return None

    return data["path"]


def config_path(name):
    root = _root(name)

    if root is None:
        return None

    return layout.config_file(root)


def ensure_config(name):
    root = _root(name)

    if root is None:
        return False, f"Workspace '{name}' does not exist."

    path = layout.config_file(root)

    try:
        path.parent.mkdir(parents=True, exist_ok=True)

        if not path.exists():
            path.write_text("{}\n", encoding="utf-8")

    except OSError as error:
        return False, f"Could not create workspace config: {error}"

    return True, path


def load_config(name):
    ok, result = ensure_config(name)

    if not ok:
        return False, result

    try:
        data = json.loads(result.read_text(encoding="utf-8"))

    except json.JSONDecodeError:
        return False, "Workspace config contains invalid JSON."

    except OSError as error:
        return False, f"Could not read workspace config: {error}"

    if not isinstance(data, dict):
        return False, "Workspace config must contain an object."

    return True, data


def save_config(name, data):
    if not isinstance(data, dict):
        return False, "Workspace config must be a dictionary."

    ok, result = ensure_config(name)

    if not ok:
        return False, result

    try:
        result.write_text(
            json.dumps(data, indent=4, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    except OSError as error:
        return False, f"Could not write workspace config: {error}"

    return True, "Workspace configuration saved."


def get_config(name, key):
    ok, data = load_config(name)

    if not ok:
        return False, data

    if key not in data:
        return False, f"Configuration key '{key}' not found."

    return True, data[key]


def set_config(name, key, value):
    key = str(key).strip()

    if not key:
        return False, "Configuration key cannot be empty."

    ok, data = load_config(name)

    if not ok:
        return False, data

    data[key] = value

    return save_config(name, data)


def reset_config(name):
    return save_config(name, {})


def reset_key(name, key):
    ok, data = load_config(name)

    if not ok:
        return False, data

    if key not in data:
        return False, f"Configuration key '{key}' not found."

    del data[key]

    return save_config(name, data)

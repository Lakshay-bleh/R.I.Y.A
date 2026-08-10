"""Workspace-local environment variables: <workspace>/.riya/environment.json

Separate from the global environment (riya.core.environment): these travel
with the project, not with the user.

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


def environment_path(name):
    root = _root(name)

    if root is None:
        return None

    return layout.environment_file(root)


def ensure_environment(name):
    root = _root(name)

    if root is None:
        return False, f"Workspace '{name}' does not exist."

    path = layout.environment_file(root)

    try:
        path.parent.mkdir(parents=True, exist_ok=True)

        if not path.exists():
            path.write_text("{}\n", encoding="utf-8")

    except OSError as error:
        return False, f"Could not create workspace environment: {error}"

    return True, path


def load_environment(name):
    ok, result = ensure_environment(name)

    if not ok:
        return False, result

    try:
        data = json.loads(result.read_text(encoding="utf-8"))

    except json.JSONDecodeError:
        return False, "Workspace environment contains invalid JSON."

    except OSError as error:
        return False, f"Could not read workspace environment: {error}"

    if not isinstance(data, dict):
        return False, "Workspace environment must contain an object."

    return True, data


def save_environment(name, data):
    if not isinstance(data, dict):
        return False, "Workspace environment must be a dictionary."

    ok, result = ensure_environment(name)

    if not ok:
        return False, result

    try:
        result.write_text(
            json.dumps(data, indent=4, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    except OSError as error:
        return False, f"Could not write workspace environment: {error}"

    return True, "Workspace environment saved."


def set_variable(name, key, value):
    key = str(key).strip()

    if not key:
        return False, "Environment variable name cannot be empty."

    ok, data = load_environment(name)

    if not ok:
        return False, data

    data[key] = str(value)

    ok, message = save_environment(name, data)

    if not ok:
        return False, message

    return True, f"Set {key}={value}"


def get_variable(name, key):
    ok, data = load_environment(name)

    if not ok:
        return False, data

    if key not in data:
        return False, f"Environment variable '{key}' not found."

    return True, data[key]


def list_variables(name):
    ok, data = load_environment(name)

    if not ok:
        return False, data

    if not data:
        return True, "No environment variables set."

    return True, "\n".join(f"{key}={data[key]}" for key in sorted(data))


def unset_variable(name, key):
    ok, data = load_environment(name)

    if not ok:
        return False, data

    if key not in data:
        return False, f"Environment variable '{key}' not found."

    del data[key]

    ok, message = save_environment(name, data)

    if not ok:
        return False, message

    return True, f"Unset {key}"


def reset_environment(name):
    ok, message = save_environment(name, {})

    if not ok:
        return False, message

    return True, f"Environment reset for workspace '{name}'."


def as_dict(name):
    """Environment as a plain dict, empty if unavailable.

    Convenience for callers that want to merge it into os.environ.
    """

    ok, data = load_environment(name)

    return data if ok else {}

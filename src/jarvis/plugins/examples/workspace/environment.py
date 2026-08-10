# src/jarvis/plugins/examples/workspace/environment.py

import json
from pathlib import Path

from jarvis.plugins.examples.workspace.client import (
    workspace_path,
    exists,
)


def environment_path(name: str) -> Path:
    return (
        workspace_path(name)
        / ".jarvis"
        / "environment.json"
    )


def ensure_environment(name: str):
    if not exists(name):
        return (
            False,
            f"Workspace '{name}' does not exist.",
        )

    path = environment_path(name)

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    if not path.exists():
        with path.open(
            "w",
            encoding="utf-8",
        ) as file:
            json.dump(
                {},
                file,
                indent=4,
            )

    return True, path


def load_environment(name: str):
    success, result = ensure_environment(name)

    if not success:
        return False, result

    try:
        with result.open(
            "r",
            encoding="utf-8",
        ) as file:
            data = json.load(file)

        if not isinstance(data, dict):
            return (
                False,
                "Workspace environment must contain an object.",
            )

        return True, data

    except json.JSONDecodeError:
        return (
            False,
            "Workspace environment contains invalid JSON.",
        )


def save_environment(name: str, data: dict):
    if not isinstance(data, dict):
        return (
            False,
            "Workspace environment must be a dictionary.",
        )

    success, result = ensure_environment(name)

    if not success:
        return False, result

    with result.open(
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            data,
            file,
            indent=4,
        )

    return True, "Workspace environment saved."


def set_variable(name: str, key: str, value: str):
    key = key.strip()

    if not key:
        return (
            False,
            "Environment variable name cannot be empty.",
        )

    success, data = load_environment(name)

    if not success:
        return False, data

    data[key] = value

    success, message = save_environment(
        name,
        data,
    )

    if not success:
        return False, message

    return (
        True,
        f"Set {key}={value}",
    )


def get_variable(name: str, key: str):
    success, data = load_environment(name)

    if not success:
        return False, data

    if key not in data:
        return (
            False,
            f"Environment variable '{key}' not found.",
        )

    return True, data[key]


def list_variables(name: str):
    success, data = load_environment(name)

    if not success:
        return False, data

    if not data:
        return True, "No environment variables set."

    lines = []

    for key in sorted(data):
        lines.append(
            f"{key}={data[key]}"
        )

    return True, "\n".join(lines)


def unset_variable(name: str, key: str):
    success, data = load_environment(name)

    if not success:
        return False, data

    if key not in data:
        return (
            False,
            f"Environment variable '{key}' not found.",
        )

    del data[key]

    success, message = save_environment(
        name,
        data,
    )

    if not success:
        return False, message

    return (
        True,
        f"Unset {key}",
    )


def reset_environment(name: str):
    success, message = save_environment(
        name,
        {},
    )

    if not success:
        return False, message

    return (
        True,
        f"Environment reset for workspace '{name}'.",
    )
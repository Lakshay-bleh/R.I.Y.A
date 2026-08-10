
import sys

import json
import re
from pathlib import Path


JARVIS_DIR = Path.home() / ".jarvis"
ENVIRONMENTS_DIR = JARVIS_DIR / "environments"
CURRENT_ENV_FILE = JARVIS_DIR / "current-environment.json"

def get_python():
    """Return the Python executable used by JARVIS."""
    return sys.executable

def _default_current():
    return {"environment": None}


def _environment_path(name):
    return ENVIRONMENTS_DIR / name


def _metadata_path(name):
    return _environment_path(name) / "environment.json"


def _registry_path(name):
    return _environment_path(name) / "packages.json"


def _lock_path(name):
    return _environment_path(name) / "package-lock.json"


def _valid_name(name):
    if not isinstance(name, str):
        return False

    name = name.strip()

    if not name:
        return False

    return re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]*",
        name,
    ) is not None


def ensure_environment_root():
    ENVIRONMENTS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )


def ensure_current_file():
    JARVIS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    if not CURRENT_ENV_FILE.exists():
        CURRENT_ENV_FILE.write_text(
            json.dumps(
                _default_current(),
                indent=4,
            ),
            encoding="utf-8",
        )


def load_current():
    ensure_current_file()

    try:
        data = json.loads(
            CURRENT_ENV_FILE.read_text(
                encoding="utf-8"
            )
        )
    except (
        json.JSONDecodeError,
        OSError,
    ):
        return _default_current()

    if not isinstance(data, dict):
        return _default_current()

    if "environment" not in data:
        data["environment"] = None

    return data


def save_current(name):
    ensure_current_file()

    data = {
        "environment": name,
    }

    CURRENT_ENV_FILE.write_text(
        json.dumps(
            data,
            indent=4,
        ),
        encoding="utf-8",
    )


def environment_exists(name):
    if not _valid_name(name):
        return False

    return _environment_path(
        name
    ).is_dir()


def create_environment(name):
    if not _valid_name(name):
        return (
            False,
            "Invalid environment name.",
        )

    name = name.strip()

    ensure_environment_root()

    path = _environment_path(name)

    if path.exists():
        return (
            False,
            f"Environment '{name}' already exists.",
        )

    path.mkdir(
        parents=True,
        exist_ok=False,
    )

    metadata = {
        "name": name,
        "version": 1,
    }

    _metadata_path(name).write_text(
        json.dumps(
            metadata,
            indent=4,
            sort_keys=True,
        ),
        encoding="utf-8",
    )

    _registry_path(name).write_text(
        json.dumps(
            {"packages": {}},
            indent=4,
            sort_keys=True,
        ),
        encoding="utf-8",
    )

    _lock_path(name).write_text(
        json.dumps(
            {
                "version": 1,
                "packages": {},
            },
            indent=4,
            sort_keys=True,
        ),
        encoding="utf-8",
    )

    return (
        True,
        f"Environment '{name}' created.",
    )


def list_environments():
    ensure_environment_root()

    environments = []

    for path in ENVIRONMENTS_DIR.iterdir():
        if path.is_dir():
            environments.append(path.name)

    return sorted(environments)


def open_environment(name):
    if not _valid_name(name):
        return (
            False,
            "Invalid environment name.",
        )

    name = name.strip()

    if not environment_exists(name):
        return (
            False,
            f"Environment '{name}' does not exist.",
        )

    save_current(name)

    return (
        True,
        f"Environment switched to: {name}",
    )


def close_environment():
    current = get_current_environment()

    if current is None:
        return (
            False,
            "No environment is currently active.",
        )

    save_current(None)

    return (
        True,
        f"Environment '{current}' closed.",
    )


def get_current_environment():
    data = load_current()

    name = data.get("environment")

    if name is None:
        return None

    if not environment_exists(name):
        save_current(None)
        return None

    return name


def get_environment_info(name=None):
    if name is None:
        name = get_current_environment()

    if name is None:
        return None

    if not environment_exists(name):
        return None

    try:
        metadata = json.loads(
            _metadata_path(name).read_text(
                encoding="utf-8"
            )
        )
    except (
        json.JSONDecodeError,
        OSError,
    ):
        metadata = {
            "name": name,
            "version": 1,
        }

    try:
        registry = json.loads(
            _registry_path(name).read_text(
                encoding="utf-8"
            )
        )
    except (
        json.JSONDecodeError,
        OSError,
    ):
        registry = {"packages": {}}

    try:
        lock = json.loads(
            _lock_path(name).read_text(
                encoding="utf-8"
            )
        )
    except (
        json.JSONDecodeError,
        OSError,
    ):
        lock = {
            "version": 1,
            "packages": {},
        }

    packages = registry.get(
        "packages",
        {},
    )

    locked = lock.get(
        "packages",
        {},
    )

    metadata["path"] = str(
        _environment_path(name)
    )

    metadata["active"] = (
        name == get_current_environment()
    )

    metadata["package_count"] = (
        len(packages)
        if isinstance(packages, dict)
        else 0
    )

    metadata["locked_package_count"] = (
        len(locked)
        if isinstance(locked, dict)
        else 0
    )

    return metadata


def delete_environment(
    name,
    force=False,
):
    if not _valid_name(name):
        return (
            False,
            "Invalid environment name.",
        )

    name = name.strip()

    if not environment_exists(name):
        return (
            False,
            f"Environment '{name}' does not exist.",
        )

    current = get_current_environment()

    if current == name and not force:
        return (
            False,
            f"Environment '{name}' is active. "
            "Close it before deleting.",
        )

    import shutil

    shutil.rmtree(
        _environment_path(name)
    )

    if current == name:
        save_current(None)

    return (
        True,
        f"Environment '{name}' deleted.",
    )


def get_environment_paths(name=None):
    if name is None:
        name = get_current_environment()

    if name is None:
        return None

    if not environment_exists(name):
        return None

    return {
        "root": _environment_path(name),
        "metadata": _metadata_path(name),
        "registry": _registry_path(name),
        "lock": _lock_path(name),
    }
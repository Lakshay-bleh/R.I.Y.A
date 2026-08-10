import json
import shutil
from pathlib import Path


JARVIS_DIR = Path.home() / ".jarvis"
ROLLBACK_DIR = JARVIS_DIR / "rollback"
ROLLBACK_INDEX_FILE = ROLLBACK_DIR / "rollback.json"


def _default_registry():
    return {
        "packages": {}
    }


def ensure_rollback_registry():
    ROLLBACK_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    if not ROLLBACK_INDEX_FILE.exists():
        ROLLBACK_INDEX_FILE.write_text(
            json.dumps(
                _default_registry(),
                indent=4,
                sort_keys=True,
            ),
            encoding="utf-8",
        )


def load_rollback_registry():
    ensure_rollback_registry()

    try:
        data = json.loads(
            ROLLBACK_INDEX_FILE.read_text(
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
        data.get("packages"),
        dict,
    ):
        data["packages"] = {}

    return data


def save_rollback_registry(data):
    if not isinstance(data, dict):
        raise TypeError(
            "rollback registry must be a dictionary."
        )

    if not isinstance(
        data.get("packages"),
        dict,
    ):
        data["packages"] = {}

    ROLLBACK_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    ROLLBACK_INDEX_FILE.write_text(
        json.dumps(
            data,
            indent=4,
            sort_keys=True,
        ),
        encoding="utf-8",
    )


def _package_key(name):
    return str(name)


def rollback_exists(name):
    data = load_rollback_registry()

    return (
        _package_key(name)
        in data["packages"]
    )


def get_rollback(name):
    data = load_rollback_registry()

    entry = data["packages"].get(
        _package_key(name)
    )

    if entry is None:
        return None

    return entry.copy()


def list_rollbacks():
    data = load_rollback_registry()

    return {
        name: entry.copy()
        for name, entry
        in data["packages"].items()
        if isinstance(entry, dict)
    }


def backup_package(
    name,
    version,
    package_path,
    metadata=None,
):
    package_path = Path(
        package_path
    ).expanduser()

    if not package_path.exists():
        return (
            False,
            "Package path does not exist.",
        )

    backup_path = (
        ROLLBACK_DIR
        / name
        / version
    )

    if backup_path.exists():
        if backup_path.is_dir():
            shutil.rmtree(
                backup_path
            )
        else:
            backup_path.unlink()

    backup_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    if package_path.is_dir():
        shutil.copytree(
            package_path,
            backup_path,
        )
    else:
        shutil.copy2(
            package_path,
            backup_path,
        )

    data = load_rollback_registry()

    key = _package_key(name)

    data["packages"][key] = {
        "name": name,
        "version": version,
        "path": str(backup_path),
        "metadata": (
            metadata.copy()
            if isinstance(metadata, dict)
            else {}
        ),
    }

    save_rollback_registry(data)

    return (
        True,
        f"Package '{name}' "
        f"version '{version}' backed up.",
    )


def restore_package(
    name,
    package_path,
):
    data = load_rollback_registry()

    key = _package_key(name)

    entry = data["packages"].get(key)

    if entry is None:
        return (
            False,
            f"No rollback available for "
            f"package '{name}'.",
        )

    backup_path = Path(
        entry.get(
            "path",
            "",
        )
    ).expanduser()

    if not backup_path.exists():
        return (
            False,
            f"Rollback backup for "
            f"package '{name}' does not exist.",
        )

    package_path = Path(
        package_path
    ).expanduser()

    try:
        if package_path.exists():
            if package_path.is_dir():
                shutil.rmtree(
                    package_path
                )
            else:
                package_path.unlink()

        package_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        if backup_path.is_dir():
            shutil.copytree(
                backup_path,
                package_path,
            )
        else:
            shutil.copy2(
                backup_path,
                package_path,
            )

    except OSError as error:
        return (
            False,
            f"Could not restore package: {error}",
        )

    return (
        True,
        f"Package '{name}' "
        f"restored to version "
        f"'{entry.get('version', '')}'.",
    )


def remove_rollback(name):
    data = load_rollback_registry()

    key = _package_key(name)

    entry = data["packages"].get(key)

    if entry is None:
        return (
            False,
            f"No rollback available for "
            f"package '{name}'.",
        )

    backup_path = Path(
        entry.get(
            "path",
            "",
        )
    ).expanduser()

    if backup_path.exists():
        try:
            if backup_path.is_dir():
                shutil.rmtree(
                    backup_path
                )
            else:
                backup_path.unlink()
        except OSError as error:
            return (
                False,
                f"Could not remove rollback backup: "
                f"{error}",
            )

    del data["packages"][key]

    save_rollback_registry(data)

    return (
        True,
        f"Rollback for package "
        f"'{name}' removed.",
    )


def clear_rollbacks():
    data = load_rollback_registry()

    for entry in data["packages"].values():

        if not isinstance(
            entry,
            dict,
        ):
            continue

        path = Path(
            entry.get(
                "path",
                "",
            )
        ).expanduser()

        if not path.exists():
            continue

        try:
            if path.is_dir():
                shutil.rmtree(
                    path
                )
            else:
                path.unlink()
        except OSError:
            pass

    save_rollback_registry(
        _default_registry()
    )

    return (
        True,
        "Rollback history cleared.",
    )


def rollback_version(name):
    entry = get_rollback(name)

    if entry is None:
        return None

    return entry.get("version")


def rollback_metadata(name):
    entry = get_rollback(name)

    if entry is None:
        return None

    metadata = entry.get(
        "metadata",
        {},
    )

    if not isinstance(
        metadata,
        dict,
    ):
        return {}

    return metadata.copy()
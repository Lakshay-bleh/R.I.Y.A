import json
from pathlib import Path


JARVIS_DIR = Path.home() / ".jarvis"
LOCK_FILE = JARVIS_DIR / "package-lock.json"


def _default_lock():
    return {
        "version": 1,
        "packages": {},
    }


def ensure_lock():
    JARVIS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    if not LOCK_FILE.exists():
        save_lock(_default_lock())


def load_lock():
    ensure_lock()

    try:
        data = json.loads(
            LOCK_FILE.read_text(
                encoding="utf-8"
            )
        )
    except (
        json.JSONDecodeError,
        OSError,
    ):
        return _default_lock()

    if not isinstance(data, dict):
        return _default_lock()

    if not isinstance(
        data.get("packages"),
        dict,
    ):
        data["packages"] = {}

    if not isinstance(
        data.get("version"),
        int,
    ):
        data["version"] = 1

    return data


def save_lock(data):
    if not isinstance(data, dict):
        raise TypeError(
            "lock data must be a dictionary."
        )

    if not isinstance(
        data.get("packages"),
        dict,
    ):
        data["packages"] = {}

    if not isinstance(
        data.get("version"),
        int,
    ):
        data["version"] = 1

    JARVIS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    LOCK_FILE.write_text(
        json.dumps(
            data,
            indent=4,
            sort_keys=True,
        ),
        encoding="utf-8",
    )


def lock_package(
    name,
    version,
    dependencies=None,
    repository=None,
    metadata=None,
):
    if not isinstance(name, str) or not name.strip():
        return (
            False,
            "Package name cannot be empty.",
        )

    if not isinstance(version, str) or not version.strip():
        return (
            False,
            "Package version cannot be empty.",
        )

    data = load_lock()

    package = {
        "version": version,
        "dependencies": (
            list(dependencies)
            if dependencies is not None
            else []
        ),
        "metadata": (
            dict(metadata)
            if metadata is not None
            else {}
        ),
    }

    if repository is not None:
        package["repository"] = repository

    data["packages"][name] = package

    save_lock(data)

    return (
        True,
        f"Package '{name}' locked at version {version}.",
    )


def unlock_package(name):
    data = load_lock()

    if name not in data["packages"]:
        return (
            False,
            f"Package '{name}' is not locked.",
        )

    del data["packages"][name]

    save_lock(data)

    return (
        True,
        f"Package '{name}' unlocked.",
    )


def is_locked(name):
    data = load_lock()

    return name in data["packages"]


def get_locked_package(name):
    data = load_lock()

    return data["packages"].get(name)


def list_locked_packages():
    data = load_lock()

    return data["packages"].copy()


def remove_from_lock(name):
    return unlock_package(name)


def update_lock(
    name,
    version,
    dependencies=None,
    repository=None,
    metadata=None,
):
    return lock_package(
        name=name,
        version=version,
        dependencies=dependencies,
        repository=repository,
        metadata=metadata,
    )


def create_lock(packages=None):
    data = _default_lock()

    if packages is not None:
        if not isinstance(packages, dict):
            raise TypeError(
                "packages must be a dictionary."
            )

        data["packages"] = packages.copy()

    save_lock(data)

    return data


def validate_lock(data=None):
    if data is None:
        data = load_lock()

    errors = []

    if not isinstance(data, dict):
        return [
            "Lock data must be a dictionary."
        ]

    if not isinstance(
        data.get("version"),
        int,
    ):
        errors.append(
            "Lock version must be an integer."
        )

    packages = data.get("packages")

    if not isinstance(packages, dict):
        errors.append(
            "Lock packages must be a dictionary."
        )
        return errors

    for name, package in packages.items():

        if (
            not isinstance(name, str)
            or not name.strip()
        ):
            errors.append(
                "Lock contains an invalid package name."
            )
            continue

        if not isinstance(package, dict):
            errors.append(
                f"Package '{name}' must be an object."
            )
            continue

        version = package.get("version")

        if (
            not isinstance(version, str)
            or not version.strip()
        ):
            errors.append(
                f"Package '{name}' has an invalid version."
            )

        dependencies = package.get(
            "dependencies",
            [],
        )

        if not isinstance(
            dependencies,
            list,
        ):
            errors.append(
                f"Package '{name}' dependencies "
                "must be a list."
            )

        metadata = package.get(
            "metadata",
            {},
        )

        if not isinstance(
            metadata,
            dict,
        ):
            errors.append(
                f"Package '{name}' metadata "
                "must be a dictionary."
            )

    return errors


def check_lock(packages=None):
    if packages is None:
        packages = {}

    if not isinstance(packages, dict):
        return (
            False,
            ["Installed packages must be a dictionary."],
        )

    lock = load_lock()

    errors = []

    for name, locked in lock["packages"].items():

        if name not in packages:
            errors.append(
                f"Package '{name}' is not installed."
            )
            continue

        installed = packages[name]

        locked_version = locked.get("version")
        installed_version = (
            installed.get("version")
            if isinstance(installed, dict)
            else None
        )

        if locked_version != installed_version:
            errors.append(
                f"Package '{name}' version mismatch: "
                f"locked {locked_version}, "
                f"installed {installed_version}."
            )

    return (
        not errors,
        errors,
    )
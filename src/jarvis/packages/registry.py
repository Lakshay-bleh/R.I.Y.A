# src/jarvis/packages/registry.py

import json
from pathlib import Path


PACKAGE_DIR = Path.home() / ".jarvis"
REGISTRY_FILE = PACKAGE_DIR / "packages.json"


def _default_registry():
    return {
        "packages": {}
    }


def ensure_registry():
    PACKAGE_DIR.mkdir(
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

    if not isinstance(data.get("packages"), dict):
        data["packages"] = {}

    return data


def save_registry(registry):
    if not isinstance(registry, dict):
        raise TypeError(
            "registry must be a dictionary."
        )

    if not isinstance(registry.get("packages"), dict):
        registry["packages"] = {}

    PACKAGE_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    REGISTRY_FILE.write_text(
        json.dumps(
            registry,
            indent=4,
            sort_keys=True,
        ),
        encoding="utf-8",
    )


def is_installed(name: str):
    registry = load_registry()
    return name in registry["packages"]


def get_package(name: str):
    registry = load_registry()
    return registry["packages"].get(name)


def register_package(
    name: str,
    version: str,
    description="",
    dependencies=None,
    metadata=None,
    entry_points=None,
):
    registry = load_registry()

    registry["packages"][name] = {
        "version": version,
        "description": (
            description
            if description is not None
            else ""
        ),
        "dependencies": (
            dependencies
            if dependencies is not None
            else []
        ),
        "metadata": (
            metadata
            if metadata is not None
            else {}
        ),
        "entry_points": (
            entry_points
            if entry_points is not None
            else {}
        ),
    }

    save_registry(registry)


def unregister_package(name: str):
    registry = load_registry()

    if name not in registry["packages"]:
        return False

    del registry["packages"][name]

    save_registry(registry)

    return True


def list_packages():
    registry = load_registry()

    return registry["packages"].copy()
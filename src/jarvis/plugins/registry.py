import json
from pathlib import Path


JARVIS_DIR = Path.home() / ".jarvis"
REGISTRY_FILE = JARVIS_DIR / "plugins.json"


def ensure_registry():
    JARVIS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    if not REGISTRY_FILE.exists():
        REGISTRY_FILE.write_text(
            json.dumps(
                {"plugins": {}},
                indent=4,
            ),
            encoding="utf-8",
        )


def load_registry():
    ensure_registry()

    with open(
        REGISTRY_FILE,
        "r",
        encoding="utf-8",
    ) as file:
        return json.load(file)


def save_registry(data):
    ensure_registry()

    with open(
        REGISTRY_FILE,
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            data,
            file,
            indent=4,
        )


def get_installed_version(name: str):
    data = load_registry()

    plugin = data["plugins"].get(name)

    if plugin is None:
        return None

    return plugin.get("version")


def is_installed(name: str) -> bool:
    registry = load_registry()

    plugin = registry.get(
        "plugins",
        {},
    ).get(name)

    if plugin is None:
        return False

    return plugin.get(
        "installed",
        False,
    )


def is_enabled(name: str) -> bool:
    data = load_registry()

    plugin = data["plugins"].get(name)

    if plugin is None:
        return False

    return plugin.get(
        "enabled",
        False,
    )


def install(name: str, version: str):
    data = load_registry()

    plugin = data["plugins"].get(name)

    if plugin is not None and plugin.get(
        "installed",
        False,
    ):
        return False, (
            f"Plugin '{name}' is already installed."
        )

    if plugin is None:
        plugin = {}
        data["plugins"][name] = plugin

    plugin["installed"] = True
    plugin["enabled"] = True
    plugin["version"] = version

    save_registry(data)

    return True, (
        f"Plugin '{name}' installed."
    )


def uninstall(name: str):
    data = load_registry()

    plugin = data["plugins"].get(name)

    if plugin is None:
        return False, (
            f"Plugin '{name}' is not installed."
        )

    if not plugin.get(
        "installed",
        False,
    ):
        return False, (
            f"Plugin '{name}' is not installed."
        )

    plugin["installed"] = False
    plugin["enabled"] = False

    save_registry(data)

    return True, (
        f"Plugin '{name}' uninstalled."
    )


def set_enabled(name: str, enabled: bool):
    data = load_registry()

    plugin = data["plugins"].get(name)

    if plugin is None:
        return False, (
            f"Plugin '{name}' is not installed."
        )

    if not plugin.get(
        "installed",
        False,
    ):
        return False, (
            f"Plugin '{name}' is not installed."
        )

    plugin["enabled"] = enabled

    save_registry(data)

    return True, (
        f"Plugin '{name}' "
        f"{'enabled' if enabled else 'disabled'}."
    )


def update_version(name: str, version: str):
    data = load_registry()

    plugin = data["plugins"].get(name)

    if plugin is None:
        return False, (
            f"Plugin '{name}' is not installed."
        )

    if not plugin.get(
        "installed",
        False,
    ):
        return False, (
            f"Plugin '{name}' is not installed."
        )

    plugin["version"] = version

    save_registry(data)

    return True, (
        f"Plugin '{name}' updated to v{version}."
    )


def set_installed_version(name: str, version: str):
    data = load_registry()

    plugin = data["plugins"].get(name)

    if plugin is None:
        return False, (
            f"Plugin '{name}' is not installed."
        )

    if not plugin.get(
        "installed",
        False,
    ):
        return False, (
            f"Plugin '{name}' is not installed."
        )

    plugin["version"] = version

    save_registry(data)

    return True, (
        f"Plugin '{name}' rolled back to v{version}."
    )
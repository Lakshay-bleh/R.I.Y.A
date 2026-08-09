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


# Plugins enabled the very first time JARVIS runs.
#
# Without this a brand-new install has an empty registry, so no plugin
# registers any command - including plugin-manager, which owns plugin-install
# and plugin-list. The user would be locked out of the plugin system with no
# in-app way back in.
BOOTSTRAP_PLUGINS = ("plugin-manager",)


def is_first_run() -> bool:
    return not load_registry().get("plugins")


def bootstrap_defaults(available_names=()):
    """Mark the essential plugins installed on a first run.

    Returns the list of names that were bootstrapped.
    """

    if not is_first_run():
        return []

    data = load_registry()
    bootstrapped = []

    for name in BOOTSTRAP_PLUGINS:

        if available_names and name not in available_names:
            continue

        data["plugins"][name] = {
            "installed": True,
            "enabled": True,
        }

        bootstrapped.append(name)

    if bootstrapped:
        save_registry(data)

    return bootstrapped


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
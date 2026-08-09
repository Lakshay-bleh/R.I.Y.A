import importlib
import inspect
import pkgutil
import sys
from pathlib import Path

from jarvis.plugins.api import Plugin


USER_PLUGIN_DIR = Path.home() / ".jarvis" / "plugins"


def _find_plugin_classes(module):
    plugins = []

    for _, obj in inspect.getmembers(
        module,
        inspect.isclass,
    ):
        if (
            issubclass(obj, Plugin)
            and obj is not Plugin
            and not inspect.isabstract(obj)
        ):
            plugins.append(obj)

    return plugins


def discover_plugins(package_name: str):
    plugins = []

    package = importlib.import_module(package_name)

    for module_info in pkgutil.walk_packages(
        package.__path__,
        package.__name__ + ".",
    ):
        module = importlib.import_module(
            module_info.name
        )

        plugins.extend(
            _find_plugin_classes(module)
        )

    return plugins


def ensure_user_plugin_dir():
    USER_PLUGIN_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )


def _load_manifest_plugin(plugin_dir):
    """Build a Plugin class from a plugin.json, or report why it failed."""

    from jarvis.plugins.manifest import (
        build_plugin_class,
        load_manifest,
    )

    data, error = load_manifest(plugin_dir)

    if error:
        print(f"Plugin load failed: {plugin_dir.name}: {error}")
        return None

    try:
        return build_plugin_class(data)

    except Exception as exc:
        print(
            f"Plugin load failed: "
            f"{plugin_dir.name}: {exc}"
        )
        return None


def discover_user_plugins():
    """
    Discover plugins located in:

        ~/.jarvis/plugins/<plugin_name>/plugin.json   (no-code)
        ~/.jarvis/plugins/<plugin_name>/plugin.py     (Python)

    A plugin.json is preferred when both exist, so a user who builds a plugin
    through the wizard never has to think about Python files.
    """

    ensure_user_plugin_dir()

    plugins = []

    plugin_root = str(USER_PLUGIN_DIR)

    if plugin_root not in sys.path:
        sys.path.insert(
            0,
            plugin_root,
        )

    for plugin_dir in USER_PLUGIN_DIR.iterdir():

        if not plugin_dir.is_dir():
            continue

        if plugin_dir.name.startswith("."):
            continue

        manifest_file = plugin_dir / "plugin.json"

        if manifest_file.exists():

            plugin_class = _load_manifest_plugin(plugin_dir)

            if plugin_class is not None:
                plugins.append(plugin_class)

            continue

        plugin_file = plugin_dir / "plugin.py"

        if not plugin_file.exists():
            continue

        module_name = f"{plugin_dir.name}.plugin"

        try:
            module = importlib.import_module(
                module_name
            )

        except Exception as exc:
            print(
                f"Plugin load failed: "
                f"{plugin_dir.name}: {exc}"
            )
            continue

        plugins.extend(
            _find_plugin_classes(module)
        )

    return plugins
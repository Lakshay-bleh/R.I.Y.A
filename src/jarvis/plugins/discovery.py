import importlib
import inspect
import pkgutil
import sys
from pathlib import Path

from jarvis.plugins.api import Plugin


USER_PLUGIN_DIR = Path.home() / ".jarvis" / "plugins"


def discover_plugins(package_name: str):
    plugins = []

    package = importlib.import_module(package_name)

    for module_info in pkgutil.walk_packages(
        package.__path__,
        package.__name__ + ".",
    ):
        module = importlib.import_module(module_info.name)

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


def ensure_user_plugin_dir():
    USER_PLUGIN_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )


def discover_user_plugins():
    """
    Discover plugins from ~/.jarvis/plugins/
    """

    ensure_user_plugin_dir()

    plugins = []

    if str(USER_PLUGIN_DIR) not in sys.path:
        sys.path.insert(
            0,
            str(USER_PLUGIN_DIR),
        )

    for plugin_dir in USER_PLUGIN_DIR.iterdir():

        if not plugin_dir.is_dir():
            continue

        if plugin_dir.name.startswith("."):
            continue

        plugin_file = plugin_dir / "plugin.py"

        if not plugin_file.exists():
            continue

        module_name = f"{plugin_dir.name}.plugin"

        try:
            module = importlib.import_module(
                module_name
            )

        except Exception as e:
            print(
                f"Plugin load failed: "
                f"{plugin_dir.name}: {e}"
            )
            continue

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
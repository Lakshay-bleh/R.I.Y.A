import importlib
import inspect
import pkgutil
import re
import sys
from pathlib import Path

from riya.plugins.api import Plugin


USER_PLUGIN_DIR = Path.home() / ".riya" / "plugins"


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


LEGACY_PACKAGE = "jarvis"

_LEGACY_IMPORT = re.compile(
    rf"(?<![A-Za-z0-9_.]){LEGACY_PACKAGE}(?=\.[A-Za-z_])"
)


def migrate_legacy_imports(plugin_file):
    """Point a pre-rename plugin at the current package.

    Plugins written before the JARVIS -> RIYA rename start with
    `from jarvis.plugins.api import ...` and now fail with
    "No module named 'jarvis'". Rewrite the import in place, keeping a .bak,
    so a user's existing plugins survive the upgrade instead of silently
    disappearing.

    Returns True if the file was changed.
    """

    try:
        source = plugin_file.read_text(encoding="utf-8")

    except OSError:
        return False

    if LEGACY_PACKAGE not in source:
        return False

    migrated = _LEGACY_IMPORT.sub(__package__.split(".")[0], source)

    if migrated == source:
        return False

    try:
        backup = plugin_file.with_suffix(plugin_file.suffix + ".bak")

        if not backup.exists():
            backup.write_text(source, encoding="utf-8")

        plugin_file.write_text(migrated, encoding="utf-8")

    except OSError as exc:
        print(f"Could not migrate {plugin_file}: {exc}")
        return False

    print(
        f"Migrated plugin '{plugin_file.parent.name}' to the new package "
        f"name (original saved as {backup.name})."
    )

    return True


def _load_manifest_plugin(plugin_dir):
    """Build a Plugin class from a plugin.json, or report why it failed."""

    from riya.plugins.manifest import (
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

        ~/.riya/plugins/<plugin_name>/plugin.json   (no-code)
        ~/.riya/plugins/<plugin_name>/plugin.py     (Python)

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

        migrate_legacy_imports(plugin_file)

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
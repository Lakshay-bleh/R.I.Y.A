from pathlib import Path


USER_PLUGIN_DIR = Path.home() / ".jarvis" / "plugins"


PLUGIN_TEMPLATE = '''from jarvis.plugins.api import Plugin, PluginContext, Command


class {class_name}(Plugin):

    @property
    def name(self):
        return "{plugin_name}"

    @property
    def version(self):
        return "1.0.0"

    @property
    def description(self):
        return "A user-created JARVIS plugin."

    def setup(self, context: PluginContext):

        def hello(args=None):
            return "Hello from {plugin_name}!"

        context.register_command(
            Command(
                name="{command_name}",
                description="Say hello.",
                usage="{command_name}",
                handler=hello,
                plugin=self,
            )
        )

    def shutdown(self):
        pass
'''


def ensure_user_plugin_dir():
    USER_PLUGIN_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )


def get_user_plugin_path(name: str):
    return USER_PLUGIN_DIR / name


def create_user_plugin(name: str):

    name = name.strip()

    if not name:
        return False, "Plugin name cannot be empty."

    if "/" in name or "\\" in name:
        return False, "Invalid plugin name."

    if name.startswith("."):
        return False, "Invalid plugin name."

    ensure_user_plugin_dir()

    plugin_dir = get_user_plugin_path(name)

    if plugin_dir.exists():
        return False, f"Plugin '{name}' already exists."

    plugin_dir.mkdir(
        parents=True,
        exist_ok=False,
    )

    init_file = plugin_dir / "__init__.py"
    plugin_file = plugin_dir / "plugin.py"

    class_name = "".join(
        part.capitalize()
        for part in name.replace("-", "_").split("_")
    )

    if not class_name.endswith("Plugin"):
        class_name += "Plugin"

    init_file.write_text(
        "",
        encoding="utf-8",
    )

    plugin_file.write_text(
        PLUGIN_TEMPLATE.format(
            class_name=class_name,
            plugin_name=name,
            command_name=name,
        ),
        encoding="utf-8",
    )

    return (
        True,
        f"Plugin '{name}' created at {plugin_dir}",
    )


def remove_user_plugin(name: str):

    name = name.strip()

    if not name:
        return False, "Plugin name cannot be empty."

    if "/" in name or "\\" in name:
        return False, "Invalid plugin name."

    plugin_dir = get_user_plugin_path(name)

    if not plugin_dir.exists():
        return False, f"Plugin '{name}' does not exist."

    if not plugin_dir.is_dir():
        return False, f"'{name}' is not a plugin directory."

    # Safety check: only remove directories inside
    # ~/.jarvis/plugins.
    try:
        plugin_dir.resolve().relative_to(
            USER_PLUGIN_DIR.resolve()
        )
    except ValueError:
        return False, "Invalid plugin path."

    for path in plugin_dir.rglob("*"):

        if path.is_file() or path.is_symlink():
            path.unlink()

    for path in sorted(
        plugin_dir.rglob("*"),
        reverse=True,
    ):

        if path.is_dir():
            path.rmdir()

    plugin_dir.rmdir()

    return True, f"Plugin '{name}' removed."


def get_plugin_path(name: str):

    name = name.strip()

    if not name:
        return None

    plugin_dir = get_user_plugin_path(name)

    if not plugin_dir.exists():
        return None

    return plugin_dir
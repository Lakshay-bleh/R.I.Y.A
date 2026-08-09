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


def create_user_plugin(name: str):
    name = name.strip()

    if not name:
        return False, "Plugin name cannot be empty."

    if "/" in name or "\\" in name:
        return False, "Invalid plugin name."

    if name.startswith("."):
        return False, "Invalid plugin name."

    plugin_dir = USER_PLUGIN_DIR / name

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

    command_name = name

    init_file.write_text(
        "",
        encoding="utf-8",
    )

    plugin_file.write_text(
        PLUGIN_TEMPLATE.format(
            class_name=class_name,
            plugin_name=name,
            command_name=command_name,
        ),
        encoding="utf-8",
    )

    return (
        True,
        f"Plugin '{name}' created at {plugin_dir}",
    )
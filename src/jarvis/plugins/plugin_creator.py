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
        return "A custom JARVIS plugin."

    def setup(self, context: PluginContext):

        context.register_command(
            Command(
                name="{plugin_name}",
                description="Run {plugin_name}.",
                usage="{plugin_name}",
                handler=self.run,
            ),
            plugin=self,
        )

    def run(self):
        return "Hello from {plugin_name}!"

    def shutdown(self):
        pass
'''


def create_plugin(name: str):

    name = name.strip()

    if not name:
        return False, "Plugin name cannot be empty."

    if not name.replace("_", "").isalnum():
        return False, (
            "Plugin name may contain only "
            "letters, numbers, and underscores."
        )

    plugin_dir = USER_PLUGIN_DIR / name

    if plugin_dir.exists():
        return False, (
            f"Plugin '{name}' already exists."
        )

    plugin_dir.mkdir(
        parents=True,
        exist_ok=False,
    )

    (plugin_dir / "__init__.py").write_text(
        "",
        encoding="utf-8",
    )

    class_name = "".join(
        part.capitalize()
        for part in name.split("_")
    ) + "Plugin"

    plugin_code = PLUGIN_TEMPLATE.format(
        plugin_name=name,
        class_name=class_name,
    )

    (plugin_dir / "plugin.py").write_text(
        plugin_code,
        encoding="utf-8",
    )

    return True, (
        f"Plugin '{name}' created at "
        f"{plugin_dir}"
    )
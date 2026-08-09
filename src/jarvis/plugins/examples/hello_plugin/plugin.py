from jarvis.plugins.api import (
    Plugin,
    PluginContext,
    Command,
)


class HelloPlugin(Plugin):

    @property
    def name(self) -> str:
        return "hello-plugin"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def description(self) -> str:
        return "A simple example JARVIS plugin."

    def setup(self, context: PluginContext):

        def hello(*args):
            return "Hello from my plugin!"

        context.register_command(
            Command(
                name="hello-plugin",
                description="Say hello from the plugin.",
                usage="hello-plugin",
                handler=hello,
            ),
            plugin=self,
        )
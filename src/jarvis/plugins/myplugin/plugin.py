from jarvis.plugins.api import Plugin, PluginContext, Command


class MyPlugin(Plugin):

    @property
    def name(self):
        return "my-plugin"

    @property
    def version(self):
        return "1.0.0"

    @property
    def description(self):
        return "My first JARVIS plugin."

    def setup(self, context: PluginContext):
        self.context = context

        context.register_command(
            Command(
                name="hello",
                description="Say hello.",
                usage="hello",
                handler=self.hello,
            ),
            plugin=self,
        )

    def hello(self):
        return "Hello from my plugin!"
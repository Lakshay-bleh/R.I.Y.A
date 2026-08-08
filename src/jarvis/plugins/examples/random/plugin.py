import random

from jarvis.plugins.api import Plugin, PluginContext, Command


class RandomPlugin(Plugin):

    @property
    def name(self) -> str:
        return "random"

    @property
    def version(self) -> str:
        return "0.3.2"

    @property
    def description(self) -> str:
        return "Generate random numbers."

    def setup(self, context: PluginContext):
        context.register_command(
            Command(
                name="random",
                description="Generate a random number.",
                usage="random <minimum> <maximum>",
                handler=self.generate,
            )
        )

    def generate(self, args):
        if len(args) != 2:
            return "Usage: random <minimum> <maximum>"

        try:
            minimum = int(args[0])
            maximum = int(args[1])
        except ValueError:
            return "Minimum and maximum must be integers."

        if minimum > maximum:
            return "Minimum cannot be greater than maximum."

        return str(random.randint(minimum, maximum))

    def shutdown(self):
        pass
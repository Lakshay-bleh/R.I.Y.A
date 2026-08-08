#Exctract Abstract Plugin class and implementing Calculator Class
from jarvis.plugins.api import Plugin, PluginContext, Command


class CalculatorPlugin(Plugin):

    @property
    def name(self) -> str:
        return "calculator"

    @property
    def version(self) -> str:
        return "0.3.0"

    @property
    def description(self) -> str:
        return "Perform basic mathematical calculations."

    def setup(self, context: PluginContext):
        context.register_command(
            Command(
                name="calc",
                description="Calculate a mathematical expression.",
                usage="calc <expression>",
                handler=self.calculate,
            )
        )

    def calculate(self, args):
        expression = " ".join(args)

        try:
            result = eval(expression)
            return str(result)
        except Exception:
            return "Invalid expression."
from jarvis.plugins.api import Plugin, PluginContext, Command

from jarvis.plugins.examples.weather.client import (
    find_location,
    get_weather,
)

from jarvis.plugins.examples.weather.formatter import (
    format_weather,
)


class WeatherPlugin(Plugin):

    @property
    def name(self) -> str:
        return "weather"

    @property
    def version(self) -> str:
        return "0.3.2"

    @property
    def description(self) -> str:
        return "Get current weather information."

    def setup(self, context: PluginContext):
        context.register_command(
            Command(
                name="weather",
                description="Show current weather for a location.",
                usage="weather <location>",
                handler=self.get_weather,
            )
        )

    def get_weather(self, args):

        if not args:
            return "Usage: weather <location>"

        location_name = " ".join(args)

        try:
            location = find_location(location_name)

            if location is None:
                return f"Location not found: {location_name}"

            weather = get_weather(
                location["latitude"],
                location["longitude"],
            )

            return format_weather(
                location,
                weather,
            )

        except Exception as e:
            return f"Weather error: {e}"

    def shutdown(self):
        pass

    @property
    def dependencies(self) -> list[str]:
        return ["http"]

    
from jarvis.plugins.api import Plugin, PluginContext, Command

from jarvis.plugins.examples.youtube_music.client import (
    search,
    next_track,
    play
)


class YouTubeMusicPlugin(Plugin):

    @property
    def name(self) -> str:
        return "youtube_music"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def description(self) -> str:
        return "Control YouTube Music from JARVIS."

    def setup(self, context: PluginContext):

        context.register_command(
            Command(
                name="yt",
                description="Search YouTube Music.",
                usage="yt <song>",
                handler=self.handle_search,
            )
        )

        context.register_command(
            Command(
                name="musicnext",
                description="Skip to the next track.",
                usage="musicnext",
                handler=self.handle_next,
            )
        )

    def handle_search(self, args):

        if not args:
            return "Usage: yt <song>"

        query = " ".join(args)

        return play(query)

    def handle_next(self, args):
        return next_track()

    def shutdown(self):
        pass
import platform
import sys
import os

from jarvis.plugins.api import Plugin, PluginContext, Command


class SystemInfoPlugin(Plugin):

    @property
    def name(self) -> str:
        return "system_info"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def description(self) -> str:
        return "Display system information."

    def setup(self, context: PluginContext):
        context.register_command(
            Command(
                name="sysinfo",
                description="Display system information.",
                usage="sysinfo",
                handler=self.show_info,
            )
        )

    def show_info(self, args):
        return (
            f"OS: {platform.system()} {platform.release()}\n"
            f"Architecture: {platform.machine()}\n"
            f"Processor: {platform.processor()}\n"
            f"Python: {sys.version.split()[0]}\n"
            f"CPU Cores: {os.cpu_count()}"
        )

    def shutdown(self):
        pass
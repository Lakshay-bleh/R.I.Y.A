from jarvis.plugins.api import Plugin, PluginContext, Command

from jarvis.plugins.examples.archive.client import (
    zip_create,
    zip_extract,
    tar_create,
    tar_extract,
    archive_list,
)


class ArchivePlugin(Plugin):

    @property
    def name(self) -> str:
        return "archive"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def description(self) -> str:
        return "Archive creation and extraction tools."

    def setup(self, context: PluginContext):

        self.context = context

        commands = [

            Command(
                name="zip",
                description="Create a ZIP archive.",
                usage="zip <output.zip> <file> [file...]",
                handler=self.zip,
            ),

            Command(
                name="unzip",
                description="Extract a ZIP archive.",
                usage="unzip <archive.zip> [destination]",
                handler=self.unzip,
            ),

            Command(
                name="tar",
                description="Create a TAR.GZ archive.",
                usage="tar <output.tar.gz> <file> [file...]",
                handler=self.tar,
            ),

            Command(
                name="untar",
                description="Extract a TAR archive.",
                usage="untar <archive.tar.gz> [destination]",
                handler=self.untar,
            ),

            Command(
                name="archive-list",
                description="List files inside an archive.",
                usage="archive-list <archive>",
                handler=self.archive_list,
            ),
        ]

        for command in commands:
            context.register_command(command)

    def shutdown(self):
        pass

    # ========================================================
    # Helper
    # ========================================================

    @staticmethod
    def output(result):

        success, output = result

        if output:
            print(output)

    # ========================================================
    # ZIP
    # ========================================================

    def zip(self, args):

        if len(args) < 2:
            print("Usage: zip <output.zip> <file> [file...]")
            return

        output = args[0]
        files = args[1:]

        self.output(
            zip_create(output, files)
        )

    def unzip(self, args):

        if not args:
            print("Usage: unzip <archive.zip> [destination]")
            return

        archive = args[0]
        destination = args[1] if len(args) > 1 else "."

        self.output(
            zip_extract(
                archive,
                destination,
            )
        )

    # ========================================================
    # TAR
    # ========================================================

    def tar(self, args):

        if len(args) < 2:
            print("Usage: tar <output.tar.gz> <file> [file...]")
            return

        output = args[0]
        files = args[1:]

        self.output(
            tar_create(output, files)
        )

    def untar(self, args):

        if not args:
            print("Usage: untar <archive.tar.gz> [destination]")
            return

        archive = args[0]
        destination = args[1] if len(args) > 1 else "."

        self.output(
            tar_extract(
                archive,
                destination,
            )
        )

    # ========================================================
    # Inspect
    # ========================================================

    def archive_list(self, args):

        if not args:
            print("Usage: archive-list <archive>")
            return

        self.output(
            archive_list(args[0])
        )
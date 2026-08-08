from jarvis.plugins.api import (
    Plugin,
    PluginContext,
    Command,
)

from jarvis.plugins.examples.json.client import (
    format_json,
    minify_json,
    validate_json,
    json_get,
    json_set,
)


class JsonPlugin(Plugin):

    @property
    def name(self) -> str:
        return "json"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def description(self) -> str:
        return "JSON formatting, validation, and manipulation."

    def setup(self, context: PluginContext):

        self.context = context

        commands = [

            Command(
                name="json-format",
                description="Pretty-print a JSON file.",
                usage="json-format <file>",
                handler=self.json_format,
            ),

            Command(
                name="json-minify",
                description="Minify a JSON file.",
                usage="json-minify <file>",
                handler=self.json_minify,
            ),

            Command(
                name="json-validate",
                description="Validate a JSON file.",
                usage="json-validate <file>",
                handler=self.json_validate,
            ),

            Command(
                name="json-get",
                description="Get a value from JSON.",
                usage="json-get <file> <key>",
                handler=self.json_get,
            ),

            Command(
                name="json-set",
                description="Set a value in JSON.",
                usage="json-set <file> <key> <value>",
                handler=self.json_set,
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
    # Format
    # ========================================================

    def json_format(self, args):

        if not args:
            print("Usage: json-format <file>")
            return

        self.output(
            format_json(args[0])
        )

    # ========================================================
    # Minify
    # ========================================================

    def json_minify(self, args):

        if not args:
            print("Usage: json-minify <file>")
            return

        self.output(
            minify_json(args[0])
        )

    # ========================================================
    # Validate
    # ========================================================

    def json_validate(self, args):

        if not args:
            print("Usage: json-validate <file>")
            return

        self.output(
            validate_json(args[0])
        )

    # ========================================================
    # Get
    # ========================================================

    def json_get(self, args):

        if len(args) < 2:
            print(
                "Usage: json-get <file> <key>"
            )
            return

        self.output(
            json_get(
                args[0],
                args[1],
            )
        )

    # ========================================================
    # Set
    # ========================================================

    def json_set(self, args):

        if len(args) < 3:
            print(
                "Usage: json-set <file> <key> <value>"
            )
            return

        self.output(
            json_set(
                args[0],
                args[1],
                " ".join(args[2:]),
            )
        )

    # ==========================================================
    # Exit current
    # ==========================================================
    def clear_current():
        if not STATE_FILE.exists():
            return False, "No active workspace."

        STATE_FILE.unlink()

        return True, "Workspace closed."
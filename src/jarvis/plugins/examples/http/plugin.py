import json

from jarvis.plugins.api import (
    Plugin,
    PluginContext,
    Command,
)

from jarvis.plugins.examples.http.client import (
    get,
    head,
    post,
    put,
    delete,
    download,
)


class HttpPlugin(Plugin):

    @property
    def name(self) -> str:
        return "http"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def description(self) -> str:
        return "HTTP and API tools for JARVIS."

    def setup(self, context: PluginContext):

        self.context = context

        commands = [

            Command(
                name="http-get",
                description="Send an HTTP GET request.",
                usage="http-get <url>",
                handler=self.http_get,
            ),

            Command(
                name="http-head",
                description="Send an HTTP HEAD request.",
                usage="http-head <url>",
                handler=self.http_head,
            ),

            Command(
                name="http-post",
                description="Send an HTTP POST request.",
                usage="http-post <url> <json>",
                handler=self.http_post,
            ),

            Command(
                name="http-put",
                description="Send an HTTP PUT request.",
                usage="http-put <url> <json>",
                handler=self.http_put,
            ),

            Command(
                name="http-delete",
                description="Send an HTTP DELETE request.",
                usage="http-delete <url>",
                handler=self.http_delete,
            ),

            Command(
                name="download",
                description="Download a file.",
                usage="download <url> <output>",
                handler=self.download,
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
    # GET
    # ========================================================

    def http_get(self, args):

        if not args:
            print("Usage: http-get <url>")
            return

        self.output(
            get(args[0])
        )

    # ========================================================
    # HEAD
    # ========================================================

    def http_head(self, args):

        if not args:
            print("Usage: http-head <url>")
            return

        self.output(
            head(args[0])
        )

    # ========================================================
    # POST
    # ========================================================

    def http_post(self, args):

        if len(args) < 2:
            print(
                "Usage: http-post <url> <json>"
            )
            return

        url = args[0]

        data_string = " ".join(args[1:])

        try:
            data = json.loads(data_string)

        except json.JSONDecodeError as e:
            print(f"Invalid JSON: {e}")
            return

        self.output(
            post(
                url,
                data,
            )
        )

    # ========================================================
    # PUT
    # ========================================================

    def http_put(self, args):

        if len(args) < 2:
            print(
                "Usage: http-put <url> <json>"
            )
            return

        url = args[0]

        data_string = " ".join(args[1:])

        try:
            data = json.loads(data_string)

        except json.JSONDecodeError as e:
            print(f"Invalid JSON: {e}")
            return

        self.output(
            put(
                url,
                data,
            )
        )

    # ========================================================
    # DELETE
    # ========================================================

    def http_delete(self, args):

        if not args:
            print(
                "Usage: http-delete <url>"
            )
            return

        self.output(
            delete(args[0])
        )

    # ========================================================
    # Download
    # ========================================================

    def download(self, args):

        if len(args) < 2:
            print(
                "Usage: download <url> <output>"
            )
            return

        url = args[0]
        output = args[1]

        self.output(
            download(
                url,
                output,
            )
        )
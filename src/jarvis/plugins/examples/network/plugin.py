from jarvis.plugins.api import Plugin, PluginContext, Command

from jarvis.plugins.examples.network.client import (
    ping,
    local_ip,
    public_ip,
    dns_lookup,
    network_info,
    routes,
    listening_ports,
    hostname,
)


class NetworkPlugin(Plugin):

    @property
    def name(self) -> str:
        return "network"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def description(self) -> str:
        return "Network utilities for JARVIS."

    def setup(self, context: PluginContext):

        self.context = context

        commands = [

            Command(
                name="ping",
                description="Ping a host.",
                usage="ping <host>",
                handler=self.ping,
            ),

            Command(
                name="ip",
                description="Show local IP address.",
                usage="ip",
                handler=self.ip,
            ),

            Command(
                name="public-ip",
                description="Show public IP address.",
                usage="public-ip",
                handler=self.public_ip,
            ),

            Command(
                name="dns",
                description="Resolve a domain name.",
                usage="dns <domain>",
                handler=self.dns,
            ),

            Command(
                name="network-info",
                description="Show network interfaces.",
                usage="network-info",
                handler=self.network_info,
            ),

            Command(
                name="routes",
                description="Show network routes.",
                usage="routes",
                handler=self.routes,
            ),

            Command(
                name="ports",
                description="Show listening network ports.",
                usage="ports",
                handler=self.ports,
            ),

            Command(
                name="hostname",
                description="Show system hostname.",
                usage="hostname",
                handler=self.hostname,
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
    # Commands
    # ========================================================

    def ping(self, args):

        if not args:
            print("Usage: ping <host>")
            return

        self.output(
            ping(args[0])
        )

    def ip(self, args):

        self.output(
            local_ip()
        )

    def public_ip(self, args):

        self.output(
            public_ip()
        )

    def dns(self, args):

        if not args:
            print("Usage: dns <domain>")
            return

        self.output(
            dns_lookup(args[0])
        )

    def network_info(self, args):

        self.output(
            network_info()
        )

    def routes(self, args):

        self.output(
            routes()
        )

    def ports(self, args):

        self.output(
            listening_ports()
        )

    def hostname(self, args):

        self.output(
            hostname()
        )
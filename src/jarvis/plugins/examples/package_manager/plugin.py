# src/jarvis/plugins/examples/package_manager/plugin.py

from jarvis.plugins.api import (
    Plugin,
    PluginContext,
    Command,
)

from jarvis.plugins.examples.package_manager.client import (
    install,
    uninstall,
    update,
    list_packages,
    show,
    freeze,
    outdated,
    check,
    pip_version,
)

from jarvis.packages.search import (
    search,
    format_results,
)


class PackageManagerPlugin(Plugin):

    @property
    def name(self) -> str:
        return "package-manager"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def description(self) -> str:
        return (
            "Manage Python packages using "
            "the active JARVIS Python environment."
        )

    def setup(self, context: PluginContext):

        self.context = context

        commands = [
            Command(
                name="pkg-install",
                description="Install a Python package.",
                usage="pkg-install <package>",
                handler=self.pkg_install,
            ),

            Command(
                name="pkg-uninstall",
                description="Uninstall a Python package.",
                usage="pkg-uninstall <package>",
                handler=self.pkg_uninstall,
            ),

            Command(
                name="pkg-update",
                description="Update a Python package.",
                usage="pkg-update <package>",
                handler=self.pkg_update,
            ),

            Command(
                name="pkg-list",
                description="List installed Python packages.",
                usage="pkg-list",
                handler=self.pkg_list,
            ),

            Command(
                name="pkg-show",
                description="Show information about a package.",
                usage="pkg-show <package>",
                handler=self.pkg_show,
            ),

            Command(
                name="pkg-search",
                description="Search packages in enabled repositories.",
                usage="pkg-search <query>",
                handler=self.pkg_search,
            ),

            Command(
                name="pkg-freeze",
                description=(
                    "Show installed packages "
                    "in requirements format."
                ),
                usage="pkg-freeze",
                handler=self.pkg_freeze,
            ),

            Command(
                name="pkg-outdated",
                description="List outdated Python packages.",
                usage="pkg-outdated",
                handler=self.pkg_outdated,
            ),

            Command(
                name="pkg-check",
                description=(
                    "Check installed packages "
                    "for dependency conflicts."
                ),
                usage="pkg-check",
                handler=self.pkg_check,
            ),

            Command(
                name="pkg-version",
                description="Show the active pip version.",
                usage="pkg-version",
                handler=self.pkg_version,
            ),
        ]

        for command in commands:
            context.register_command(command)

    def shutdown(self):
        pass

    @staticmethod
    def output(result):

        success, output = result

        if output:
            print(output)

    @staticmethod
    def require_argument(args, usage):

        if not args:
            print(f"Usage: {usage}")
            return None

        return args[0]

    def pkg_install(self, args):

        package = self.require_argument(
            args,
            "pkg-install <package>",
        )

        if package is None:
            return

        self.output(
            install(package)
        )

    def pkg_uninstall(self, args):

        package = self.require_argument(
            args,
            "pkg-uninstall <package>",
        )

        if package is None:
            return

        self.output(
            uninstall(package)
        )

    def pkg_update(self, args):

        package = self.require_argument(
            args,
            "pkg-update <package>",
        )

        if package is None:
            return

        self.output(
            update(package)
        )

    def pkg_list(self, args):

        self.output(
            list_packages()
        )

    def pkg_show(self, args):

        package = self.require_argument(
            args,
            "pkg-show <package>",
        )

        if package is None:
            return

        self.output(
            show(package)
        )

    def pkg_search(self, args):

        if not args:
            print(
                "Usage: pkg-search <query>"
            )
            return

        query = " ".join(args)

        success, results = search(query)

        if not success:
            print(results)
            return

        print(
            format_results(results)
        )

    def pkg_freeze(self, args):

        self.output(
            freeze()
        )

    def pkg_outdated(self, args):

        self.output(
            outdated()
        )

    def pkg_check(self, args):

        self.output(
            check()
        )

    def pkg_version(self, args):

        self.output(
            pip_version()
        )
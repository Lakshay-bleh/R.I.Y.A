from jarvis.plugins.api import (
    Plugin,
    PluginContext,
    Command,
)

from jarvis.plugins.examples.docker.client import (
    status,
    containers,
    images,
    run_container,
    start,
    stop,
    restart,
    remove,
    logs,
    execute,
    pull,
    inspect,
    docker_version,
)


class DockerPlugin(Plugin):

    @property
    def name(self) -> str:
        return "docker"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def description(self) -> str:
        return "Docker container management tools."

    def setup(self, context: PluginContext):

        self.context = context

        commands = [

            Command(
                name="docker-status",
                description="Show Docker information.",
                usage="docker-status",
                handler=self.docker_status,
            ),

            Command(
                name="docker-ps",
                description="List running Docker containers.",
                usage="docker-ps [all]",
                handler=self.docker_ps,
            ),

            Command(
                name="docker-images",
                description="List Docker images.",
                usage="docker-images",
                handler=self.docker_images,
            ),

            Command(
                name="docker-run",
                description="Run a Docker container.",
                usage="docker-run <image> [name]",
                handler=self.docker_run,
            ),

            Command(
                name="docker-start",
                description="Start a container.",
                usage="docker-start <container>",
                handler=self.docker_start,
            ),

            Command(
                name="docker-stop",
                description="Stop a container.",
                usage="docker-stop <container>",
                handler=self.docker_stop,
            ),

            Command(
                name="docker-restart",
                description="Restart a container.",
                usage="docker-restart <container>",
                handler=self.docker_restart,
            ),

            Command(
                name="docker-logs",
                description="Show container logs.",
                usage="docker-logs <container>",
                handler=self.docker_logs,
            ),

            Command(
                name="docker-exec",
                description="Execute a command inside a container.",
                usage="docker-exec <container> <command>",
                handler=self.docker_exec,
            ),

            Command(
                name="docker-remove",
                description="Remove a container.",
                usage="docker-remove <container>",
                handler=self.docker_remove,
            ),

            Command(
                name="docker-pull",
                description="Pull a Docker image.",
                usage="docker-pull <image>",
                handler=self.docker_pull,
            ),

            Command(
                name="docker-inspect",
                description="Inspect a Docker container.",
                usage="docker-inspect <container>",
                handler=self.docker_inspect,
            ),

            Command(
                name="docker-version",
                description="Show Docker version.",
                usage="docker-version",
                handler=self.docker_version,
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

    def docker_status(self, args):
        self.output(status())

    def docker_ps(self, args):

        all_containers = (
            len(args) > 0 and args[0] == "all"
        )

        self.output(
            containers(all_containers)
        )

    def docker_images(self, args):
        self.output(images())

    def docker_run(self, args):

        if not args:
            print("Usage: docker-run <image> [name]")
            return

        image = args[0]
        name = args[1] if len(args) > 1 else None

        self.output(
            run_container(
                image,
                name=name,
            )
        )

    def docker_start(self, args):

        if not args:
            print("Usage: docker-start <container>")
            return

        self.output(
            start(args[0])
        )

    def docker_stop(self, args):

        if not args:
            print("Usage: docker-stop <container>")
            return

        self.output(
            stop(args[0])
        )

    def docker_restart(self, args):

        if not args:
            print("Usage: docker-restart <container>")
            return

        self.output(
            restart(args[0])
        )

    def docker_logs(self, args):

        if not args:
            print("Usage: docker-logs <container>")
            return

        self.output(
            logs(args[0])
        )

    def docker_exec(self, args):

        if len(args) < 2:
            print(
                "Usage: docker-exec <container> <command>"
            )
            return

        container = args[0]
        command = args[1:]

        self.output(
            execute(
                container,
                command,
            )
        )

    def docker_remove(self, args):

        if not args:
            print("Usage: docker-remove <container>")
            return

        self.output(
            remove(args[0])
        )

    def docker_pull(self, args):

        if not args:
            print("Usage: docker-pull <image>")
            return

        self.output(
            pull(args[0])
        )

    def docker_inspect(self, args):

        if not args:
            print("Usage: docker-inspect <container>")
            return

        self.output(
            inspect(args[0])
        )

    def docker_version(self, args):
        self.output(docker_version())
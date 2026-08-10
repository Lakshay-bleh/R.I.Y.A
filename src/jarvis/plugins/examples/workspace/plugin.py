# src/jarvis/plugins/examples/workspace/plugin.py

from jarvis.plugins.api import (
    Plugin,
    PluginContext,
    Command,
)

from jarvis.plugins.examples.workspace.client import (
    clear_current,
    create,
    list_workspaces,
    open_workspace,
    set_current,
    get_current,
    delete,
    info,
)

from jarvis.plugins.examples.workspace.environment import (
    set_variable,
    get_variable,
    list_variables,
    unset_variable,
    reset_environment,
)


class WorkspacePlugin(Plugin):

    @property
    def name(self) -> str:
        return "workspace"

    @property
    def version(self) -> str:
        return "1.2.0"

    @property
    def description(self) -> str:
        return "Manage JARVIS workspaces."

    def setup(self, context: PluginContext):

        self.context = context

        commands = [

            Command(
                name="workspace-create",
                description="Create a workspace.",
                usage="workspace-create <name>",
                handler=self.workspace_create,
            ),

            Command(
                name="workspace-list",
                description="List all workspaces.",
                usage="workspace-list",
                handler=self.workspace_list,
            ),

            Command(
                name="workspace-open",
                description="Switch to a workspace.",
                usage="workspace-open <name>",
                handler=self.workspace_open,
            ),

            Command(
                name="workspace-current",
                description="Show the active workspace.",
                usage="workspace-current",
                handler=self.workspace_current,
            ),

            Command(
                name="workspace-delete",
                description="Delete a workspace.",
                usage="workspace-delete <name>",
                handler=self.workspace_delete,
            ),

            Command(
                name="workspace-info",
                description="Show workspace information.",
                usage="workspace-info <name>",
                handler=self.workspace_info,
            ),

            Command(
                name="workspace-close",
                description="Close the active workspace.",
                usage="workspace-close",
                handler=self.workspace_close,
            ),

            Command(
                name="env-set",
                description="Set a workspace environment variable.",
                usage="env-set <key> <value>",
                handler=self.env_set,
            ),

            Command(
                name="env-get",
                description="Get a workspace environment variable.",
                usage="env-get <key>",
                handler=self.env_get,
            ),

            Command(
                name="env-unset",
                description="Remove a workspace environment variable.",
                usage="env-unset <key>",
                handler=self.env_unset,
            ),

            Command(
                name="env-reset",
                description="Reset workspace environment variables.",
                usage="env-reset",
                handler=self.env_reset,
            ),
        ]

        for command in commands:
            context.register_command(command)

        current = get_current()

        if current:
            self.context.set_workspace(current)

    def shutdown(self):
        pass

    # ========================================================
    # CREATE
    # ========================================================

    def workspace_create(self, args):

        if not args:
            print("Usage: workspace-create <name>")
            return

        success, output = create(args[0])

        print(output)

    # ========================================================
    # LIST
    # ========================================================

    def workspace_list(self, args):

        success, output = list_workspaces()

        print(output)

    # ========================================================
    # OPEN
    # ========================================================

    def workspace_open(self, args):

        if not args:
            print("Usage: workspace-open <name>")
            return

        name = args[0]

        success, output = open_workspace(name)

        if not success:
            print(output)
            return

        success, result = set_current(name)

        if not success:
            print(result)
            return

        self.context.set_workspace(name)

        print(f"Workspace switched to: {name}")
        print(f"Path: {output}")

    # ========================================================
    # CURRENT
    # ========================================================

    def workspace_current(self, args):

        current = get_current()

        if current is None:
            print("No active workspace.")
            return

        print(f"Current workspace: {current}")

    # ========================================================
    # DELETE
    # ========================================================

    def workspace_delete(self, args):

        if not args:
            print("Usage: workspace-delete <name>")
            return

        name = args[0]

        current = get_current()

        if current == name:
            print(
                "Cannot delete the active workspace. "
                "Use workspace-close first."
            )
            return

        success, output = delete(name)

        print(output)

    # ========================================================
    # INFO
    # ========================================================

    def workspace_info(self, args):

        if not args:
            print("Usage: workspace-info <name>")
            return

        success, output = info(args[0])

        print(output)

    # ========================================================
    # CLOSE
    # ========================================================

    def workspace_close(self, args):

        success, output = clear_current()

        if success:
            self.context.clear_workspace()

        print(output)

    # ========================================================
    # ENV HELPERS
    # ========================================================

    def require_workspace(self):

        workspace = self.context.get_workspace()

        if workspace is None:
            print("No active workspace.")
            return None

        return workspace

    # ========================================================
    # ENV SET
    # ========================================================

    def env_set(self, args):

        workspace = self.require_workspace()

        if workspace is None:
            return

        if len(args) < 2:
            print("Usage: env-set <key> <value>")
            return

        key = args[0]
        value = " ".join(args[1:])

        success, output = set_variable(
            workspace,
            key,
            value,
        )

        print(output)

    # ========================================================
    # ENV GET
    # ========================================================

    def env_get(self, args):

        workspace = self.require_workspace()

        if workspace is None:
            return

        if not args:
            print("Usage: env-get <key>")
            return

        success, output = get_variable(
            workspace,
            args[0],
        )

        if success:
            print(f"{args[0]}={output}")
        else:
            print(output)

    # ========================================================
    # ENV LIST
    # ========================================================

    def env(self, args):

        workspace = self.require_workspace()

        if workspace is None:
            return

        success, output = list_variables(
            workspace
        )

        print(output)

    # ========================================================
    # ENV UNSET
    # ========================================================

    def env_unset(self, args):

        workspace = self.require_workspace()

        if workspace is None:
            return

        if not args:
            print("Usage: env-unset <key>")
            return

        success, output = unset_variable(
            workspace,
            args[0],
        )

        print(output)

    # ========================================================
    # ENV RESET
    # ========================================================

    def env_reset(self, args):

        workspace = self.require_workspace()

        if workspace is None:
            return

        success, output = reset_environment(
            workspace
        )

        print(output)
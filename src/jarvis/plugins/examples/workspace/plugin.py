from jarvis.plugins.api import (
    Plugin,
    PluginContext,
    Command,
)

from jarvis.plugins.examples.workspace.client import (
    create,
    list_workspaces,
    open_workspace,
    set_current,
    get_current,
    delete,
    info,
)


class WorkspacePlugin(Plugin):

    @property
    def name(self) -> str:
        return "workspace"

    @property
    def version(self) -> str:
        return "1.1.0"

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
        ]

        for command in commands:
            context.register_command(command)

        # Restore previously selected workspace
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

        success, output = delete(name)

        if success:
            self.context.clear_workspace()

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

    # =========================================================
    # CLOSE
    # =========================================================
    def workspace_close(self, args):

        success, output = clear_current()

        if success:
            self.context.clear_workspace()

        print(output)
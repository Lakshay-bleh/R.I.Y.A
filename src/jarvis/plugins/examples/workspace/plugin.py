import os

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
    workspace_path,
)

from jarvis.plugins.examples.workspace.config import (
    load_config,
    get_config,
    set_config,
    reset_config,
    reset_key,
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

            Command(
                name="workspace-config",
                description="Show or modify workspace configuration.",
                usage="workspace-config [key] [value]",
                handler=self.workspace_config,
            ),

            Command(
                name="workspace-config-reset",
                description="Reset workspace configuration.",
                usage="workspace-config-reset [key]",
                handler=self.workspace_config_reset,
            ),
            Command(
                name="workspace-close",
                description="Close the active workspace.",
                usage="workspace-close",
                handler=self.workspace_close,
            ),
            Command(
                name="workspace-path",
                description="Show the path of the active workspace.",
                usage="workspace-path",
                handler=self.workspace_path,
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
        
        os.chdir(output)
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

    # ========================================================
    # CONFIG
    # ========================================================

    def workspace_config(self, args):

        current = get_current()

        if current is None:
            print("No active workspace.")
            return

        # Show all configuration
        if not args:

            success, data = load_config(current)

            if not success:
                print(data)
                return

            if not data:
                print("Workspace configuration is empty.")
                return

            print("Workspace configuration")
            print()

            for key, value in data.items():
                print(f"{key:<20} = {value}")

            return

        key = args[0]

        # Show one configuration value
        if len(args) == 1:

            success, value = get_config(
                current,
                key,
            )

            if not success:
                print(value)
                return

            print(f"{key} = {value}")
            return

        # Set configuration value
        value = " ".join(args[1:])

        success, message = set_config(
            current,
            key,
            value,
        )

        if success:
            print(f"Updated '{key}'")
        else:
            print(message)


    # ========================================================
    # CONFIG RESET
    # ========================================================

    def workspace_config_reset(self, args):

        current = get_current()

        if current is None:
            print("No active workspace.")
            return

        # Reset all
        if not args:

            success, message = reset_config(
                current
            )

            if success:
                print("Workspace configuration reset.")
            else:
                print(message)

            return

        # Reset one key
        key = args[0]

        success, message = reset_key(
            current,
            key,
        )

        if success:
            print(f"Reset '{key}'")
        else:
            print(message)

    def workspace_path(self, args):

        current = get_current()

        if current is None:
            print("No active workspace.")
            return

        print(workspace_path(current))
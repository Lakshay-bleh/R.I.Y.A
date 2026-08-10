from riya.workspace import (
    WorkspaceManager,
    Workspace,
    config as workspace_config,
    environment as workspace_environment,
    packages as workspace_packages,
)
from riya.workspace.registry import get_current_name


manager = WorkspaceManager()


def _target(args, index):
    """Workspace named on the command line, else the open one."""

    if len(args) > index:
        return args[index]

    return get_current_name()


def workspace_command(args):
    """
    Manage RIYA workspaces.

    Usage:
        workspace create <name> <path>
        workspace open <name>
        workspace close
        workspace current
        workspace list
        workspace info <name>
        workspace delete <name>
    """

    if not args:
        _show_usage()
        return

    command = args[0].lower()

    # --------------------------------------------------
    # CREATE
    # --------------------------------------------------

    if command == "create":

        if len(args) < 3:
            print("Usage: workspace create <name> <path>")
            return

        name = args[1]
        path = args[2]

        description = ""
        if len(args) > 3:
            description = " ".join(args[3:])

        workspace = Workspace(
            name=name,
            path=path,
            description=description,
        )

        success, message = manager.create(
            workspace
        )

        print(message)
        return

    # --------------------------------------------------
    # OPEN
    # --------------------------------------------------

    if command == "open":

        if len(args) != 2:
            print("Usage: workspace open <name>")
            return

        success, message = manager.open(
            args[1]
        )

        print(message)
        return

    # --------------------------------------------------
    # CLOSE
    # --------------------------------------------------

    if command == "close":

        if len(args) != 1:
            print("Usage: workspace close")
            return

        success, message = manager.close()

        print(message)
        return

    # --------------------------------------------------
    # CURRENT
    # --------------------------------------------------

    if command == "current":

        if len(args) != 1:
            print("Usage: workspace current")
            return

        workspace = manager.current()

        if workspace is None:
            print("No workspace is currently open.")
            return

        print(f"Name: {workspace.name}")
        print(f"Path: {workspace.root}")

        if workspace.description:
            print(
                f"Description: "
                f"{workspace.description}"
            )

        return

    # --------------------------------------------------
    # LIST
    # --------------------------------------------------

    if command == "list":

        if len(args) != 1:
            print("Usage: workspace list")
            return

        workspaces = manager.list()

        if not workspaces:
            print("No workspaces found.")
            return

        current = manager.current()

        current_name = (
            current.name
            if current is not None
            else None
        )

        for name, data in workspaces.items():

            marker = "* " if name == current_name else "  "

            print(
                f"{marker}{name} "
                f"-> {data['path']}"
            )

        return

    # --------------------------------------------------
    # INFO
    # --------------------------------------------------

    if command == "info":

        if len(args) != 2:
            print("Usage: workspace info <name>")
            return

        workspace = manager.info(
            args[1]
        )

        if workspace is None:
            print(
                f"Workspace '{args[1]}' "
                f"does not exist."
            )
            return

        print(f"Name: {workspace.name}")
        print(f"Path: {workspace.root}")

        print(
            f"Description: "
            f"{workspace.description}"
        )

        print(
            f"Metadata: "
            f"{workspace.metadata}"
        )

        print(
            f"Config: "
            f"{workspace.config}"
        )

        return

    # --------------------------------------------------
    # DELETE
    # --------------------------------------------------

    if command == "delete":

        if len(args) not in (2, 3):
            print(
                "Usage: workspace delete "
                "<name> [--files]"
            )
            return

        name = args[1]

        remove_files = (
            len(args) == 3
            and args[2] == "--files"
        )

        if len(args) == 3 and not remove_files:
            print(
                "Usage: workspace delete "
                "<name> [--files]"
            )
            return

        success, message = manager.delete(
            name,
            remove_files=remove_files,
        )

        print(message)
        return

    # --------------------------------------------------
    # INIT  (adopt an existing directory)
    # --------------------------------------------------

    if command == "init":

        if len(args) not in (2, 3):
            print("Usage: workspace init <name> [path]")
            return

        path = args[2] if len(args) == 3 else None

        success, message = manager.init(args[1], path=path)

        print(message)
        return

    # --------------------------------------------------
    # CONFIG
    # --------------------------------------------------

    if command == "config":

        name = get_current_name()

        if name is None:
            print("No workspace is open. Use 'workspace open <name>'.")
            return

        if len(args) == 1:
            ok, data = workspace_config.load_config(name)

            if not ok:
                print(data)
                return

            if not data:
                print("No workspace configuration set.")
                return

            for key in sorted(data):
                print(f"{key}={data[key]}")

            return

        if len(args) == 2:
            ok, value = workspace_config.get_config(name, args[1])
            print(value)
            return

        if len(args) == 3:
            ok, message = workspace_config.set_config(
                name, args[1], args[2]
            )
            print(message)
            return

        print("Usage: workspace config [key] [value]")
        return

    # --------------------------------------------------
    # ENV
    # --------------------------------------------------

    if command == "env":

        name = get_current_name()

        if name is None:
            print("No workspace is open. Use 'workspace open <name>'.")
            return

        if len(args) == 1:
            ok, message = workspace_environment.list_variables(name)
            print(message)
            return

        action = args[1].lower()

        if action == "reset" and len(args) == 2:
            ok, message = workspace_environment.reset_environment(name)
            print(message)
            return

        if action == "unset" and len(args) == 3:
            ok, message = workspace_environment.unset_variable(name, args[2])
            print(message)
            return

        if len(args) == 2:
            ok, value = workspace_environment.get_variable(name, args[1])
            print(value)
            return

        if len(args) == 3:
            ok, message = workspace_environment.set_variable(
                name, args[1], args[2]
            )
            print(message)
            return

        print("Usage: workspace env [name] [value] | unset <name> | reset")
        return

    # --------------------------------------------------
    # PACKAGES
    # --------------------------------------------------

    if command == "packages":

        name = _target(args, 2)

        if name is None:
            print("No workspace is open. Use 'workspace open <name>'.")
            return

        action = args[1].lower() if len(args) > 1 else "status"

        if action == "status":
            ok, message = workspace_packages.status(name)

        elif action == "init":
            ok, message = workspace_packages.ensure_environment(name)

        elif action == "activate":
            ok, message = workspace_packages.activate(name)

        elif action == "deactivate":
            ok, message = workspace_packages.deactivate()

        else:
            print(
                "Usage: workspace packages "
                "[status|init|activate|deactivate]"
            )
            return

        print(message)
        return

    # --------------------------------------------------
    # UNKNOWN
    # --------------------------------------------------

    print(
        f"workspace: unknown command "
        f"'{command}'"
    )

    _show_usage()


def _show_usage():

    print(
        """
Workspace commands:

  workspace create <name> <path>     Create a new workspace
  workspace init <name> [path]       Turn an existing directory into one
  workspace open <name>              Open a workspace
  workspace close                    Close the open workspace
  workspace current                  Show the open workspace
  workspace list                     List all workspaces
  workspace info <name>              Show details of a workspace
  workspace delete <name> [--files]  Delete a workspace

  workspace config [key] [value]     Workspace-local configuration
  workspace env [key] [value]        Workspace-local environment variables
  workspace env unset <key>
  workspace env reset
  workspace packages [status|init|activate|deactivate]
"""
    )
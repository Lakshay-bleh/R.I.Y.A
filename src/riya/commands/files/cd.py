from pathlib import Path
import os


def cd(args):

    if not args:
        print("Usage: cd <directory>")
        return

    destination = Path(
        args[0]
    ).expanduser()

    if not destination.is_absolute():
        destination = (
            Path.cwd() / destination
        )

    destination = destination.resolve()

    if not destination.exists():
        print(
            f"cd: no such file or directory: "
            f"{destination}"
        )
        return

    if not destination.is_dir():
        print(
            f"cd: not a directory: "
            f"{destination}"
        )
        return

    # If we're inside an active workspace,
    # persist the new directory.
    try:

        from riya.workspace.registry import (
            get_current_name as get_current,
            get_workspace,
            set_workspace_directory,
        )

        def workspace_path(name):
            data = get_workspace(name)
            return Path(data["path"]) if data else Path.cwd()

        current_workspace = get_current()

        if current_workspace:

            workspace_root = (
                workspace_path(
                    current_workspace
                ).resolve()
            )

            try:
                destination.relative_to(
                    workspace_root
                )

            except ValueError:
                print(
                    "cd: cannot leave the active "
                    "workspace."
                )
                return

            success, message = (
                set_workspace_directory(
                    current_workspace,
                    destination,
                )
            )

            if not success:
                print(
                    f"cd: {message}"
                )
                return

    except ImportError:
        pass

    os.chdir(destination)
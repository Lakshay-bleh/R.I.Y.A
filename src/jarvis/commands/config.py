from jarvis.core.config import (
    get_all_config,
    get_config,
    set_config,
    reset_config,
    reset_key,
)

from jarvis.core.config_resolver import (
    resolve_config,
    resolve_all_config,
)


def config_command(args, workspace=None):

    # ========================================================
    # Show all effective configuration
    # ========================================================

    if not args:

        print("\nConfiguration\n")

        values = resolve_all_config(workspace)

        for key, value in values.items():
            print(f"{key:<20} = {value}")

        print()
        return

    # ========================================================
    # Reset
    # ========================================================

    if args[0].lower() == "reset":

        # Reset all global configuration
        if len(args) == 1:
            reset_config()
            print("Configuration reset.")
            return

        key = args[1]

        if reset_key(key):
            print(f"Reset '{key}'")
        else:
            print(f"config: '{key}' not found")

        return

    # ========================================================
    # Show one value
    # ========================================================

    if len(args) == 1:

        key = args[0]

        value = resolve_config(
            key,
            workspace,
        )

        if value is None:
            print(f"config: '{key}' not found")
            return

        print(f"{key} = {value}")
        return

    # ========================================================
    # Update value
    # ========================================================

    key = args[0]
    value = " ".join(args[1:])

    current = resolve_config(
        key,
        workspace,
    )

    if current is None:
        print(f"config: '{key}' not found")
        return

    # Preserve bool/int types
    if isinstance(current, bool):

        value = value.lower() == "true"

    elif isinstance(current, int):

        try:
            value = int(value)

        except ValueError:
            print("config: expected an integer")
            return

    # If a workspace is active, write to workspace config.
    if workspace:

        from jarvis.plugins.examples.workspace.config import (
            set_config as set_workspace_config,
        )

        success, message = set_workspace_config(
            workspace,
            key,
            value,
        )

        if not success:
            print(message)
            return

        print(
            f"Updated '{key}' in workspace '{workspace}'"
        )
        return

    # Otherwise write to global config.
    if set_config(key, value):
        print(f"Updated '{key}'")
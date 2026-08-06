from jarvis.core.config import (
    get_all_config,
    get_config,
    set_config,
    reset_config,
    reset_key,
)

def config_command(args):

    # Show all config
    if not args:
        print("\nConfiguration\n")

        for key, value in get_all_config().items():
            print(f"{key:<20} = {value}")

        print()
        return

    # config reset
    if args[0].lower() == "reset":

        # Reset all configuration
        if len(args) == 1:
            reset_config()
            print("Configuration reset.")
            return

        # Reset one configuration key
        if reset_key(args[1]):
            print(f"Reset '{args[1]}'")
        else:
            print(f"config: '{args[1]}' not found")

        return
    
    # Show one value
    if len(args) == 1:
        key = args[0]

        value = get_config(key)

        if value is None:
            print(f"config: '{key}' not found")
            return

        print(f"{key} = {value}")
        return

    # Update value
    key = args[0]
    value = " ".join(args[1:])

    # Preserve bool/int types
    current = get_config(key)

    if current is None:
        print(f"config: '{key}' not found")
        return

    if isinstance(current, bool):
        value = value.lower() == "true"

    elif isinstance(current, int):
        try:
            value = int(value)
        except ValueError:
            print("config: expected an integer")
            return

    set_config(key, value)

    print(f"Updated '{key}'")
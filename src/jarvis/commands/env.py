from jarvis.core.environment import (
    get_all_env,
    get_env,
    set_env,
    unset_env,
    reset_environment,
)


def environment_commands(args):

    # env
    if not args:
        env = get_all_env()

        if not env:
            print("No environment variables.")
            return

        print("\nEnvironment Variables\n")

        for key, value in env.items():
            print(f"{key:<20} = {value}")

        print()
        return

    # env reset
    if args[0].lower() == "reset":
        reset_environment()
        print("Environment reset.")
        return

    # env unset NAME
    if args[0].lower() == "unset":

        if len(args) != 2:
            print("Usage: env unset <name>")
            return

        if unset_env(args[1]):
            print(f"Removed '{args[1]}'")
        else:
            print(f"Environment variable '{args[1]}' not found")

        return

    # env NAME
    if len(args) == 1:

        value = get_env(args[0])

        if value is None:
            print(f"Environment variable '{args[0]}' not found")
            return

        print(f"{args[0]} = {value}")
        return

    # env NAME VALUE
    key = args[0]
    value = " ".join(args[1:])

    set_env(key, value)

    print(f"Updated '{key}'")
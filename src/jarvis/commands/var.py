from jarvis.core.variables import (
    get_all_vars,
    get_var,
    set_var,
    unset_var,
    reset_vars,
)


def var_command(args):

    # var
    if not args:

        print("\nSession Variables\n")

        variables = get_all_vars()

        if not variables:
            print("No session variables.\n")
            return

        for key, value in variables.items():
            print(f"{key:<20} = {value}")

        print()
        return

    # var reset
    if args[0].lower() == "reset":
        reset_vars()
        print("All session variables cleared.")
        return

    # var unset NAME
    if args[0].lower() == "unset":

        if len(args) != 2:
            print("Usage: var unset <name>")
            return

        if unset_var(args[1]):
            print(f"Removed '{args[1]}'")
        else:
            print(f"Variable '{args[1]}' not found")

        return

    # var NAME
    if len(args) == 1:

        value = get_var(args[0])

        if value is None:
            print(f"Variable '{args[0]}' not found")
            return

        print(f"{args[0]} = {value}")
        return

    # var NAME VALUE

    key = args[0]
    value = " ".join(args[1:])

    set_var(key, value)

    print(f"Updated '{key}'")
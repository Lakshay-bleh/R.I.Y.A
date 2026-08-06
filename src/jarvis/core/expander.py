# Replace special syntax with real values.
from jarvis.core.environment import get_env
from jarvis.core.variables import get_var


def expand(parsed):
    """
    Expand $VARIABLES inside command arguments.
    Session variables take priority over environment variables.
    """

    expanded_args = []

    for arg in parsed.args:

        if not arg.startswith("$"):
            expanded_args.append(arg)
            continue

        name = arg[1:]

        value = get_var(name)

        if value is None:
            value = get_env(name)

        if value is None:
            value = arg

        expanded_args.append(str(value))

    parsed.args = expanded_args

    return parsed

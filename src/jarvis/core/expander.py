from jarvis.core.environment import get_env
from jarvis.core.variables import get_var

from jarvis.core.ast import (
    ProgramNode,
    CommandNode,
)


def expand(node):
    """
    Expand variables inside the AST.
    """

    if isinstance(node, ProgramNode):

        for child in node.body:
            expand(child)

        return node

    if isinstance(node, CommandNode):

        node.args = [
            expand_argument(arg)
            for arg in node.args
        ]

        return node

    return node


def expand_argument(arg):

    if not arg.startswith("$"):
        return arg

    name = arg[1:]

    value = get_var(name)

    if value is None:
        value = get_env(name)

    if value is None:
        return arg

    return str(value)
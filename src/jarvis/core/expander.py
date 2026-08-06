from jarvis.core.environment import get_env
from jarvis.core.variables import get_var

from jarvis.core.ast import (
    ProgramNode,
    CommandNode,
    SequenceNode,
    AndNode,
    OrNode,
    PipeNode,
    RedirectNode,
    GroupNode,
    BackgroundNode,
)


# =====================================================
# AST Expander
# =====================================================

def expand(node):
    """
    Expand variables inside the AST.
    """

    # ---------------- Program ----------------

    if isinstance(node, ProgramNode):

        for child in node.body:
            expand(child)

        return node

    # ---------------- Command ----------------

    if isinstance(node, CommandNode):

        # Expand command name
        node.command = expand_argument(node.command)

        # Expand arguments
        node.args = [
            expand_argument(arg)
            for arg in node.args
        ]

        return node

    # ---------------- Sequence ----------------

    if isinstance(node, SequenceNode):

        for child in node.commands:
            expand(child)

        return node

    # ---------------- Logical ----------------

    if isinstance(node, AndNode):

        expand(node.left)
        expand(node.right)

        return node

    if isinstance(node, OrNode):

        expand(node.left)
        expand(node.right)

        return node

    # ---------------- Pipe ----------------

    if isinstance(node, PipeNode):

        expand(node.left)
        expand(node.right)

        return node

    # ---------------- Redirect ----------------

    if isinstance(node, RedirectNode):

        expand(node.command)

        node.target = expand_argument(node.target)

        return node

    # ---------------- Group ----------------

    if isinstance(node, GroupNode):

        expand(node.command)

        return node

    # ---------------- Background ----------------

    if isinstance(node, BackgroundNode):

        expand(node.command)

        return node

    return node


# =====================================================
# Argument Expansion
# =====================================================

def expand_argument(arg: str) -> str:
    """
    Expand a single variable.

    Priority:
        1. Session variables
        2. Environment variables

    Unknown variables are returned unchanged.
    """

    if not arg.startswith("$"):
        return arg

    name = arg[1:]

    # Session variables
    value = get_var(name)

    # Environment variables
    if value is None:
        value = get_env(name)

    # Unknown variable
    if value is None:
        return arg

    return str(value)
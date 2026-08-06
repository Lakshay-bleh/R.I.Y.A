from jarvis.core.aliases import aliases
from jarvis.core.registry import commands
from jarvis.core.expander import expand

from jarvis.core.ast import (
    ProgramNode,
    CommandNode,
)


def wrong_command(command):
    print(f"Unknown command: {command}")
    print("Type 'help' to see available commands.\n")


def execute(node):
    """
    Execute an AST.
    """

    node = expand(node)

    if isinstance(node, ProgramNode):
        execute_program(node)
        return

    raise RuntimeError("Unknown AST root")


# --------------------------------------------------
# Program
# --------------------------------------------------

def execute_program(program):

    for node in program.body:
        execute_node(node)


# --------------------------------------------------
# Nodes
# --------------------------------------------------

def execute_node(node):

    if isinstance(node, CommandNode):
        execute_command(node)
        return

    raise RuntimeError(
        f"Unsupported node '{type(node).__name__}'"
    )


# --------------------------------------------------
# Commands
# --------------------------------------------------

def execute_command(node):

    resolved = aliases.get(node.command, node.command)

    command = commands.get(resolved)

    if command:
        command(node.args)
    else:
        wrong_command(node.command)
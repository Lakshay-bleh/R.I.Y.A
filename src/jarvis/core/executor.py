import sys
import threading

from jarvis.core.aliases import aliases
from jarvis.core.registry import commands
from jarvis.core.expander import expand

from jarvis.core.ast import (
    ProgramNode,
    CommandNode,
    SequenceNode,
    AndNode,
    OrNode,
    PipeNode,
    RedirectNode,
    RedirectType,
    GroupNode,
    BackgroundNode,
)


# =====================================================
# Helpers
# =====================================================

def wrong_command(command):
    print(f"Unknown command: {command}")
    print("Type 'help' to see available commands.\n")
    return False


# =====================================================
# Entry
# =====================================================

def execute(node):
    """
    Execute a parsed AST.
    """

    node = expand(node)

    if not isinstance(node, ProgramNode):
        raise RuntimeError("Expected ProgramNode")

    return execute_program(node)


# =====================================================
# Program
# =====================================================

def execute_program(program):
    """
    Execute every top-level statement.
    """

    result = True

    for node in program.body:
        result = execute_node(node)

    return result


# =====================================================
# Dispatcher
# =====================================================

def execute_node(node):

    if isinstance(node, CommandNode):
        return execute_command(node)

    if isinstance(node, SequenceNode):
        return execute_sequence(node)

    if isinstance(node, AndNode):
        return execute_and(node)

    if isinstance(node, OrNode):
        return execute_or(node)

    if isinstance(node, PipeNode):
        return execute_pipe(node)

    if isinstance(node, RedirectNode):
        return execute_redirect(node)

    if isinstance(node, GroupNode):
        return execute_group(node)

    if isinstance(node, BackgroundNode):
        return execute_background(node)

    raise RuntimeError(
        f"Unsupported node '{type(node).__name__}'"
    )


# =====================================================
# Commands
# =====================================================

def execute_command(node):

    resolved = aliases.get(
        node.command,
        node.command,
    )

    command = commands.get(resolved)

    if command is None:
        return wrong_command(node.command)

    try:
        result = command(node.args)

        if result is not None:
            print(result)

        return True

    except Exception as e:
        print(f"Error: {e}")
        return False


# =====================================================
# Sequence (;)
# =====================================================

def execute_sequence(node):

    result = True

    for command in node.commands:
        result = execute_node(command)

    return result


# =====================================================
# Logical &&
# =====================================================

def execute_and(node):

    if execute_node(node.left):
        return execute_node(node.right)

    return False


# =====================================================
# Logical ||
# =====================================================

def execute_or(node):

    if execute_node(node.left):
        return True

    return execute_node(node.right)

# =====================================================
# Group (...)
# =====================================================

def execute_group(node):
    """
    Execute a grouped expression.
    """

    return execute_node(node.command)


# =====================================================
# Background (&)
# =====================================================

def execute_background(node):
    """
    Execute a command in the background.
    """

    thread = threading.Thread(
        target=execute_node,
        args=(node.command,),
        daemon=True,
    )

    thread.start()

    print("[Started in background]")

    return True


# =====================================================
# Pipe (|)
# =====================================================

def execute_pipe(node):
    """
    Execute a pipe.

    (Implemented in a future version.)
    """

    print("Pipe execution is not implemented yet.")

    return False


# =====================================================
# Redirection
# =====================================================

def execute_redirect(node):
    """
    Execute a command with redirected stdin/stdout.
    """

    original_stdout = sys.stdout
    original_stdin = sys.stdin

    result = False

    try:

        if node.operator == RedirectType.OUTPUT:

            with open(node.target, "w") as file:

                sys.stdout = file

                result = execute_node(node.command)

        elif node.operator == RedirectType.APPEND:

            with open(node.target, "a") as file:

                sys.stdout = file

                result = execute_node(node.command)

        elif node.operator == RedirectType.INPUT:

            with open(node.target, "r") as file:

                sys.stdin = file

                result = execute_node(node.command)

        else:

            raise RuntimeError(
                f"Unknown redirect type: {node.operator}"
            )

    finally:

        sys.stdout = original_stdout
        sys.stdin = original_stdin

    return result
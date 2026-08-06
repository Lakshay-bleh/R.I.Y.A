from dataclasses import dataclass, field
from enum import Enum


# ============================================================
# Base Node
# ============================================================

class ASTNode:
    """Base class for every AST node."""
    pass


# ============================================================
# Root Node
# ============================================================

@dataclass
class ProgramNode(ASTNode):
    """
    Root of every parsed program.

    Example:
        help
        pwd ; ls
        cat file | grep txt
    """

    body: list[ASTNode] = field(default_factory=list)


# ============================================================
# Commands
# ============================================================

@dataclass
class CommandNode(ASTNode):
    """
    ls -la
    echo hello world
    """

    command: str
    args: list[str] = field(default_factory=list)


# ============================================================
# Sequences
# ============================================================

@dataclass
class SequenceNode(ASTNode):
    """
    pwd ; ls ; clear
    """

    commands: list[ASTNode] = field(default_factory=list)


# ============================================================
# Logical Operators
# ============================================================

@dataclass
class AndNode(ASTNode):
    """
    cmd1 && cmd2
    """

    left: ASTNode
    right: ASTNode


@dataclass
class OrNode(ASTNode):
    """
    cmd1 || cmd2
    """

    left: ASTNode
    right: ASTNode


# ============================================================
# Pipes
# ============================================================

@dataclass
class PipeNode(ASTNode):
    """
    cmd1 | cmd2
    """

    left: ASTNode
    right: ASTNode


# ============================================================
# Redirection
# ============================================================

class RedirectType(Enum):
    INPUT = "<"
    OUTPUT = ">"
    APPEND = ">>"


@dataclass
class RedirectNode(ASTNode):
    """
    cmd > file
    cmd >> file
    cmd < file
    """

    command: ASTNode
    operator: RedirectType
    target: str


# ============================================================
# Grouping
# ============================================================

@dataclass
class GroupNode(ASTNode):
    """
    ( command )
    """

    command: ASTNode


# ============================================================
# Background Execution
# ============================================================

@dataclass
class BackgroundNode(ASTNode):
    """
    sleep 5 &
    """

    command: ASTNode


# ============================================================
# Command Substitution
# ============================================================

@dataclass
class SubshellNode(ASTNode):
    """
    $(pwd)
    """

    command: ASTNode
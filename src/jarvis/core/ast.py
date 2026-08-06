from dataclasses import dataclass, field
from enum import Enum


# ============================================================
# Base Node
# ============================================================

class ASTNode:
    """Base class for every AST node."""
    pass


# ============================================================
# Root
# ============================================================

@dataclass(slots=True)
class ProgramNode(ASTNode):
    """
    Root of every parsed program.
    """

    body: list[ASTNode] = field(default_factory=list)


# ============================================================
# Commands
# ============================================================

@dataclass(slots=True)
class CommandNode(ASTNode):
    """
    ls -la
    echo hello world
    """

    command: str
    args: list[str] = field(default_factory=list)


# ============================================================
# Sequences (;)
# ============================================================

@dataclass(slots=True)
class SequenceNode(ASTNode):
    """
    pwd ; ls ; clear
    """

    commands: list[ASTNode] = field(default_factory=list)


# ============================================================
# Logical Operators
# ============================================================

@dataclass(slots=True)
class AndNode(ASTNode):
    """
    cmd1 && cmd2
    """

    left: ASTNode
    right: ASTNode


@dataclass(slots=True)
class OrNode(ASTNode):
    """
    cmd1 || cmd2
    """

    left: ASTNode
    right: ASTNode


# ============================================================
# Pipes
# ============================================================

@dataclass(slots=True)
class PipeNode(ASTNode):
    """
    cmd1 | cmd2
    """

    left: ASTNode
    right: ASTNode


# ============================================================
# Redirection
# ============================================================

class RedirectType(str, Enum):
    INPUT = "<"
    OUTPUT = ">"
    APPEND = ">>"


@dataclass(slots=True)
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

@dataclass(slots=True)
class GroupNode(ASTNode):
    """
    ( command )
    """

    command: ASTNode


# ============================================================
# Background
# ============================================================

@dataclass(slots=True)
class BackgroundNode(ASTNode):
    """
    command &
    """

    command: ASTNode


# ============================================================
# Subshell
# ============================================================

@dataclass(slots=True)
class SubshellNode(ASTNode):
    """
    $(command)
    """

    command: ASTNode
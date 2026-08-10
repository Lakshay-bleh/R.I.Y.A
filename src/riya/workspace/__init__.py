"""RIYA workspaces.

A workspace is a project: a root directory, a standard layout, its own
configuration, its own environment variables, and its own package
environment.

This is a first-class subsystem, not a plugin. Core code (the prompt, config
resolution, file commands) depends on it, so it cannot live somewhere a user
can uninstall.

Boundaries:
  riya.workspace  owns projects and their local state
  riya.packages   owns package management; workspace only binds to one
                  of its environments (see workspace.packages)
  riya.plugins    owns the plugin system and nothing else
"""

from . import config, environment, layout, packages

from .api import (
    Workspace,
    validate_workspace,
)

from .manager import (
    WorkspaceManager,
)

from .registry import (
    register_workspace,
    unregister_workspace,
    workspace_exists,
    get_workspace,
    list_workspaces,
    set_current_workspace,
    get_current_workspace,
    clear_current_workspace,
)


def current_workspace():
    """The open workspace as a Workspace, or None.

    Convenience for core code that only needs the active project.
    """

    return WorkspaceManager().current()


def current_root():
    """Root path of the open workspace, or None."""

    workspace = current_workspace()

    return workspace.root if workspace is not None else None


__all__ = [
    "Workspace",
    "validate_workspace",

    "WorkspaceManager",

    "register_workspace",
    "unregister_workspace",
    "workspace_exists",
    "get_workspace",
    "list_workspaces",
    "set_current_workspace",
    "get_current_workspace",
    "clear_current_workspace",

    "current_workspace",
    "current_root",

    "config",
    "environment",
    "layout",
    "packages",
]

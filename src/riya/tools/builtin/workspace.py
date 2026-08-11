"""
RIYA built-in workspace tools.

v0.8.26

The workspace tool is an adapter around RIYA's existing workspace
subsystem. It does not implement workspace storage itself.

Workspace ownership remains with:

    riya.workspace
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from riya.tools.definition import Tool
from riya.workspace import Workspace, WorkspaceManager


class WorkspaceTool:
    """
    Tool-facing interface to RIYA's workspace subsystem.

    The actual workspace lifecycle remains implemented by
    riya.workspace.WorkspaceManager.
    """

    def __init__(
        self,
        manager: WorkspaceManager | None = None,
    ):
        self.manager = (
            manager
            if manager is not None
            else WorkspaceManager()
        )

    # ========================================================
    # CURRENT
    # ========================================================

    def current(self) -> dict[str, Any] | None:
        """
        Return the currently active workspace.

        Returns None when no workspace is active.
        """

        workspace = self.manager.current()

        if workspace is None:
            return None

        return self._serialize_workspace(
            workspace
        )

    # ========================================================
    # ROOT
    # ========================================================

    def root(self) -> str | None:
        """
        Return the root path of the current workspace.
        """

        workspace = self.manager.current()

        if workspace is None:
            return None

        return str(workspace.root)

    # ========================================================
    # LIST
    # ========================================================

    def list(self) -> dict[str, Any]:
        """
        Return all registered workspaces.

        The existing workspace manager returns the registry mapping,
        so this tool preserves that information while normalizing
        values into plain dictionaries.
        """

        workspaces = self.manager.list()

        result = {}

        for name, data in workspaces.items():
            if isinstance(data, dict):
                result[name] = dict(data)

            else:
                result[name] = self._serialize_workspace(
                    data
                )

        return result

    # ========================================================
    # EXISTS
    # ========================================================

    def exists(
        self,
        name: str,
    ) -> bool:
        """
        Check whether a workspace is registered.
        """

        self._validate_name(name)

        return self.manager.exists(name)

    # ========================================================
    # CREATE
    # ========================================================

    def create(
        self,
        name: str,
        path: str,
        description: str = "",
        metadata: dict[str, Any] | None = None,
        config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Create and register a new workspace.
        """

        self._validate_name(name)

        if not isinstance(path, str):
            raise TypeError(
                "path must be a string."
            )

        path = path.strip()

        if not path:
            raise ValueError(
                "path cannot be empty."
            )

        if not isinstance(description, str):
            raise TypeError(
                "description must be a string."
            )

        if metadata is not None and not isinstance(
            metadata,
            dict,
        ):
            raise TypeError(
                "metadata must be a dictionary."
            )

        if config is not None and not isinstance(
            config,
            dict,
        ):
            raise TypeError(
                "config must be a dictionary."
            )

        workspace = Workspace(
            name=name,
            path=path,
            description=description,
            metadata=dict(metadata or {}),
            config=dict(config or {}),
        )

        success, message = self.manager.create(
            workspace
        )

        if not success:
            raise RuntimeError(message)

        created = self.manager.info(name)

        if created is None:
            raise RuntimeError(
                f"Workspace '{name}' was created but "
                "could not be inspected."
            )

        return self._serialize_workspace(
            created
        )

    # ========================================================
    # OPEN
    # ========================================================

    def open(
        self,
        name: str,
    ) -> dict[str, Any]:
        """
        Make a registered workspace the active workspace.
        """

        self._validate_name(name)

        success, result = self.manager.open(
            name
        )

        if not success:
            raise RuntimeError(result)

        workspace = self.manager.current()

        if workspace is None:
            raise RuntimeError(
                f"Workspace '{name}' was opened but "
                "is not the current workspace."
            )

        return self._serialize_workspace(
            workspace
        )

    # ========================================================
    # INTERNAL
    # ========================================================

    @staticmethod
    def _validate_name(name: str) -> None:
        if not isinstance(name, str):
            raise TypeError(
                "workspace name must be a string."
            )

        if not name.strip():
            raise ValueError(
                "workspace name cannot be empty."
            )

    @staticmethod
    def _serialize_workspace(
        workspace,
    ) -> dict[str, Any]:
        """
        Convert a Workspace object into a plain dictionary.

        This keeps ToolResult values easy for agents and callers
        to consume.
        """

        return {
            "name": workspace.name,
            "path": str(workspace.root),
            "description": workspace.description,
            "metadata": dict(workspace.metadata),
            "config": dict(workspace.config),
        }


def create_workspace_tools() -> list[Tool]:
    """
    Create all built-in RIYA workspace tools.
    """

    workspace = WorkspaceTool()

    return [
        Tool(
            name="workspace.current",
            description=(
                "Return information about the currently active "
                "RIYA workspace."
            ),
            handler=workspace.current,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "workspace",
                "tags": [
                    "builtin",
                    "workspace",
                    "inspect",
                ],
                "capabilities": [
                    "read",
                    "inspect",
                ],
                "input_description": (
                    "No arguments."
                ),
                "output_description": (
                    "Current workspace information or None."
                ),
                "risk": "safe",
            },
        ),
        Tool(
            name="workspace.root",
            description=(
                "Return the root path of the current workspace."
            ),
            handler=workspace.root,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "workspace",
                "tags": [
                    "builtin",
                    "workspace",
                    "path",
                ],
                "capabilities": [
                    "read",
                    "inspect",
                ],
                "input_description": (
                    "No arguments."
                ),
                "output_description": (
                    "Workspace root path or None."
                ),
                "risk": "safe",
            },
        ),
        Tool(
            name="workspace.list",
            description=(
                "List all registered RIYA workspaces."
            ),
            handler=workspace.list,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "workspace",
                "tags": [
                    "builtin",
                    "workspace",
                    "list",
                ],
                "capabilities": [
                    "read",
                    "list",
                ],
                "input_description": (
                    "No arguments."
                ),
                "output_description": (
                    "Mapping of workspace names to workspace information."
                ),
                "risk": "safe",
            },
        ),
        Tool(
            name="workspace.exists",
            description=(
                "Check whether a RIYA workspace is registered."
            ),
            handler=workspace.exists,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "workspace",
                "tags": [
                    "builtin",
                    "workspace",
                    "inspect",
                ],
                "capabilities": [
                    "read",
                    "inspect",
                ],
                "input_description": (
                    "Workspace name."
                ),
                "output_description": (
                    "Boolean indicating whether the workspace exists."
                ),
                "risk": "safe",
            },
        ),
        Tool(
            name="workspace.create",
            description=(
                "Create a new RIYA workspace."
            ),
            handler=workspace.create,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "workspace",
                "tags": [
                    "builtin",
                    "workspace",
                    "create",
                ],
                "capabilities": [
                    "write",
                    "create",
                ],
                "input_description": (
                    "Workspace name, filesystem path, optional description, "
                    "metadata and configuration."
                ),
                "output_description": (
                    "Information about the created workspace."
                ),
                "risk": "dangerous",
            },
        ),
        Tool(
            name="workspace.open",
            description=(
                "Make a registered RIYA workspace the active workspace."
            ),
            handler=workspace.open,
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "workspace",
                "tags": [
                    "builtin",
                    "workspace",
                    "open",
                ],
                "capabilities": [
                    "workspace",
                    "switch",
                ],
                "input_description": (
                    "Workspace name."
                ),
                "output_description": (
                    "Information about the newly active workspace."
                ),
                "risk": "low",
            },
        ),
    ]
from pathlib import Path
import json
import shutil

from riya.workspace.api import (
    Workspace,
    validate_workspace,
)

from riya.workspace.registry import (
    register_workspace,
    unregister_workspace,
    workspace_exists,
    get_workspace,
    list_workspaces,
    set_current_workspace,
    get_current_workspace,
    clear_current_workspace,
)

WORKSPACE_DIR = (
    Path.home()
    / ".riya"
    / "workspaces"
)

class WorkspaceManager:

    def __init__(self):
        pass

    def create(self, workspace: Workspace):

        errors = validate_workspace(workspace)

        if errors:
            return False, "; ".join(errors)

        if workspace_exists(workspace.name):
            return (
                False,
                f"Workspace '{workspace.name}' already exists.",
            )

        root = workspace.root

        try:
            root.mkdir(
                parents=True,
                exist_ok=False,
            )

            (root / ".riya").mkdir()
            (root / "src").mkdir()
            (root / "tests").mkdir()
            (root / "data").mkdir()

            workspace_file = (
                root / ".riya-workspace.json"
            )

            workspace_file.write_text(
                json.dumps(
                    {
                        "name": workspace.name,
                        "path": str(root),
                        "description": workspace.description,
                        "metadata": workspace.metadata,
                        "config": workspace.config,
                    },
                    indent=4,
                    sort_keys=True,
                ),
                encoding="utf-8",
            )

        except Exception as error:

            if root.exists():
                shutil.rmtree(
                    root,
                    ignore_errors=True,
                )

            return (
                False,
                f"Failed to create workspace "
                f"'{workspace.name}': {error}",
            )

        try:
            register_workspace(
                name=workspace.name,
                path=str(root),
                description=workspace.description,
                metadata=workspace.metadata,
                config=workspace.config,
            )

        except Exception as error:

            if root.exists():
                shutil.rmtree(
                    root,
                    ignore_errors=True,
                )

            return (
                False,
                f"Failed to register workspace "
                f"'{workspace.name}': {error}",
            )

        # IMPORTANT:
        # Never report success unless the workspace actually exists.
        if not root.exists() or not root.is_dir():
            return (
                False,
                f"Workspace '{workspace.name}' was not created.",
            )

        return (
            True,
            f"Workspace '{workspace.name}' created.",
        )
    
    def delete(
        self,
        name: str,
        remove_files=False,
    ):

        data = get_workspace(name)

        if data is None:
            return (
                False,
                f"Workspace '{name}' does not exist.",
            )

        path = Path(
            data["path"]
        ).expanduser()

        try:

            if get_current_workspace() is not None:
                current = get_current_workspace()

                if current.get("name") == name:
                    clear_current_workspace()

            unregister_workspace(name)

            if remove_files and path.exists():
                shutil.rmtree(path)

        except Exception as error:

            return (
                False,
                f"Failed to delete workspace "
                f"'{name}': {error}",
            )

        return (
            True,
            f"Workspace '{name}' deleted.",
        )

    def open(self, name: str):

        data = get_workspace(name)

        if data is None:
            return (
                False,
                f"Workspace '{name}' does not exist.",
            )

        path = Path(
            data["path"]
        ).expanduser()

        if not path.exists():
            return (
                False,
                f"Workspace path does not exist: {path}",
            )

        if not path.is_dir():
            return (
                False,
                f"Workspace path is not a directory: {path}",
            )

        if not set_current_workspace(name):
            return (
                False,
                f"Could not open workspace '{name}'.",
            )

        return (
            True,
            f"Workspace '{name}' opened.",
        )

    def close(self):

        current = get_current_workspace()

        if current is None:
            return (
                False,
                "No workspace is currently open.",
            )

        name = current.get(
            "name",
            "workspace",
        )

        clear_current_workspace()

        return (
            True,
            f"Workspace '{name}' closed.",
        )

    def current(self):

        data = get_current_workspace()

        if data is None:
            return None

        return self._to_workspace(data)

    def info(self, name: str):

        data = get_workspace(name)

        if data is None:
            return None

        return self._to_workspace(data)

    def list(self):

        return list_workspaces()

    def exists(self, name: str):

        return workspace_exists(name)

    def detect(self, path):

        path = Path(path).expanduser().resolve()

        workspaces = list_workspaces()

        for data in workspaces.values():

            root = Path(
                data["path"]
            ).expanduser().resolve()

            try:
                path.relative_to(root)
            except ValueError:
                continue

            return self._to_workspace(data)

        return None

    def update_config(
        self,
        name: str,
        config: dict,
    ):

        if not isinstance(config, dict):
            return (
                False,
                "Workspace config must be a dictionary.",
            )

        data = get_workspace(name)

        if data is None:
            return (
                False,
                f"Workspace '{name}' does not exist.",
            )

        from riya.workspace import registry

        registry_data = registry.load_registry()

        workspace_data = registry_data[
            "workspaces"
        ][name]

        workspace_data["config"] = dict(
            config
        )

        registry.save_registry(
            registry_data
        )

        return (
            True,
            f"Workspace '{name}' configuration updated.",
        )

    @staticmethod
    def _to_workspace(data):

        if isinstance(
            data,
            Workspace,
        ):
            return data

        return Workspace(
            name=data.get(
                "name",
                "",
            ),
            path=data.get(
                "path",
                "",
            ),
            description=data.get(
                "description",
                "",
            ),
            metadata=dict(
                data.get(
                    "metadata",
                    {},
                )
            ),
            config=dict(
                data.get(
                    "config",
                    {},
                )
            ),
        )
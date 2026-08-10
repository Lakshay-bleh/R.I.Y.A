from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Workspace:
    name: str
    path: str
    description: str = ""
    metadata: dict = field(default_factory=dict)
    config: dict = field(default_factory=dict)

    @property
    def root(self) -> Path:
        return Path(self.path).expanduser().resolve()


def validate_workspace(workspace: Workspace):
    errors = []

    if not isinstance(workspace, Workspace):
        return [
            "workspace must be a Workspace instance."
        ]

    if (
        not isinstance(workspace.name, str)
        or not workspace.name.strip()
    ):
        errors.append(
            "Workspace name must be a non-empty string."
        )

    if (
        not isinstance(workspace.path, str)
        or not workspace.path.strip()
    ):
        errors.append(
            "Workspace path must be a non-empty string."
        )

    if not isinstance(
        workspace.description,
        str,
    ):
        errors.append(
            "Workspace description must be a string."
        )

    if not isinstance(
        workspace.metadata,
        dict,
    ):
        errors.append(
            "Workspace metadata must be a dictionary."
        )

    if not isinstance(
        workspace.config,
        dict,
    ):
        errors.append(
            "Workspace config must be a dictionary."
        )

    return errors
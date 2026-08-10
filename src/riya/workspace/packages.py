"""Workspace-local packages.

The workspace subsystem does not implement package management. It binds a
workspace to a named environment owned by `riya.packages`, so there is exactly
one package manager and the workspace only says which environment is its own.

That boundary is deliberate: package logic changes in riya.packages only, and
workspace code never reaches into a package registry.

Every function returns (ok, message).
"""

from riya.packages import environments
from riya.workspace.registry import get_workspace


# Environment names are derived, not stored, so a workspace and its
# environment can never drift out of sync.
ENVIRONMENT_PREFIX = "workspace-"


def environment_name(workspace_name):
    """The package environment belonging to a workspace."""

    return f"{ENVIRONMENT_PREFIX}{workspace_name}"


def _require_workspace(workspace_name):
    if get_workspace(workspace_name) is None:
        return False, f"Workspace '{workspace_name}' does not exist."

    return True, None


def ensure_environment(workspace_name):
    """Create the workspace's package environment if it is missing."""

    ok, message = _require_workspace(workspace_name)

    if not ok:
        return False, message

    name = environment_name(workspace_name)

    if environments.environment_exists(name):
        return True, f"Package environment '{name}' already exists."

    return environments.create_environment(name)


def activate(workspace_name):
    """Make the workspace's package environment the active one."""

    ok, message = _require_workspace(workspace_name)

    if not ok:
        return False, message

    name = environment_name(workspace_name)

    if not environments.environment_exists(name):

        ok, message = environments.create_environment(name)

        if not ok:
            return False, message

    return environments.open_environment(name)


def deactivate():
    """Leave the workspace's package environment."""

    return environments.close_environment()


def is_active(workspace_name):
    return (
        environments.get_current_environment()
        == environment_name(workspace_name)
    )


def status(workspace_name):
    """Human-readable state of a workspace's package environment."""

    ok, message = _require_workspace(workspace_name)

    if not ok:
        return False, message

    name = environment_name(workspace_name)

    if not environments.environment_exists(name):
        return True, (
            f"No package environment yet for '{workspace_name}'. "
            f"Run 'workspace packages init'."
        )

    state = "active" if is_active(workspace_name) else "inactive"

    return True, f"Package environment '{name}' ({state})."

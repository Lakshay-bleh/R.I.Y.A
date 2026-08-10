"""Where things live inside a workspace.

Single source of truth for the on-disk shape of a workspace, so the manager,
config, environment and package code cannot drift apart.

    <root>/
        .riya-workspace.json   marker + metadata, identifies the root
        .riya/
            config.json        workspace-local configuration
            environment.json   workspace-local environment variables
            packages/          workspace-local package environment
        src/
        tests/
        data/
"""

from pathlib import Path


# Directories created by `workspace create`.
STANDARD_DIRS = ("src", "tests", "data")

# Marker file at the workspace root. Its presence is what makes a directory
# a workspace, which is how detection works without consulting the registry.
MARKER = ".riya-workspace.json"

# Per-workspace state directory.
STATE_DIR = ".riya"

CONFIG_FILE = "config.json"
ENVIRONMENT_FILE = "environment.json"
PACKAGES_DIR = "packages"


def state_dir(root) -> Path:
    return Path(root) / STATE_DIR


def marker_file(root) -> Path:
    return Path(root) / MARKER


def config_file(root) -> Path:
    return state_dir(root) / CONFIG_FILE


def environment_file(root) -> Path:
    return state_dir(root) / ENVIRONMENT_FILE


def packages_dir(root) -> Path:
    return state_dir(root) / PACKAGES_DIR


def resource_path(root, *parts) -> Path:
    """Resolve a path inside a workspace, refusing to escape its root.

    Guards against `workspace-relative` paths like ``../../etc/passwd``.
    """

    root = Path(root).expanduser().resolve()

    target = root.joinpath(*parts).expanduser()

    # resolve() after joining so symlinks and .. are collapsed before the check
    try:
        resolved = target.resolve()

    except OSError:
        raise ValueError(f"Invalid workspace path: {target}")

    try:
        resolved.relative_to(root)

    except ValueError:
        raise ValueError(
            f"Path escapes the workspace root: {target}"
        )

    return resolved


def is_workspace_root(path) -> bool:
    """True if `path` is the root of a workspace."""

    return marker_file(path).is_file()


def find_workspace_root(start=None):
    """Walk upwards looking for a workspace marker.

    Lets RIYA know it is "inside" a workspace from any subdirectory, without
    the workspace having to be registered or open.
    """

    current = Path(start or Path.cwd()).expanduser().resolve()

    for candidate in (current, *current.parents):

        if is_workspace_root(candidate):
            return candidate

    return None


def create_structure(root):
    """Create the standard directory layout. Returns the root."""

    root = Path(root)

    state_dir(root).mkdir(parents=True, exist_ok=True)
    packages_dir(root).mkdir(parents=True, exist_ok=True)

    for name in STANDARD_DIRS:
        (root / name).mkdir(parents=True, exist_ok=True)

    return root

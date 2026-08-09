from jarvis.core.config import (
    DEFAULT_CONFIG,
    get_config as get_global_config,
)

from jarvis.plugins.examples.workspace.config import (
    get_config as get_workspace_config,
)


def resolve_config(key: str, workspace=None):
    """
    Resolve a configuration value.

    Priority:
        1. Workspace configuration
        2. Global configuration
        3. Default configuration
    """

    # Workspace override
    if workspace:
        success, value = get_workspace_config(
            workspace,
            key,
        )

        if success:
            return value

    # Global configuration
    value = get_global_config(key)

    if value is not None:
        return value

    # Default configuration
    return DEFAULT_CONFIG.get(key)


def resolve_all_config(workspace=None):
    """
    Return the effective configuration.

    Workspace values override global values.
    """

    result = dict(DEFAULT_CONFIG)

    # Global configuration
    for key in result:
        value = get_global_config(key)

        if value is not None:
            result[key] = value

    # Workspace configuration
    if workspace:
        from jarvis.plugins.examples.workspace.config import (
            load_config,
        )

        success, workspace_config = load_config(
            workspace
        )

        if success:
            result.update(workspace_config)

    return result
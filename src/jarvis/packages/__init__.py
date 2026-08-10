# src/jarvis/packages/__init__.py

from .api import (
    Package,
    validate_package,
)

from .manager import (
    PackageManager,
)

from .dependencies import (
    get_dependencies,
    find_missing_dependencies,
    find_missing_dependencies_recursive,
    dependency_exists,
    dependency_graph,
    resolve_dependencies,
)

from .repositories import (
    ensure_repository_registry,
    load_repositories,
    save_repositories,
    validate_repository_url,
    add_repository,
    remove_repository,
    repository_exists,
    get_repository,
    list_repositories,
    set_repository_enabled,
    enable_repository,
    disable_repository,
    get_enabled_repositories,
    load_repository,
    search_repository,
    find_package,
    search_packages,
)

from .search import (
    search,
    format_results,
)

from .versions import (
    parse_version,
    is_valid_version,
    compare_versions,
    is_newer_version,
    is_older_version,
    same_version,
    get_version_status,
)

from .upgrades import (
    get_available_version,
    check_update,
    check_updates,
    should_update,
)


__all__ = [
    "Package",
    "validate_package",
    "PackageManager",

    "get_dependencies",
    "find_missing_dependencies",
    "find_missing_dependencies_recursive",
    "dependency_exists",
    "dependency_graph",
    "resolve_dependencies",

    "ensure_repository_registry",
    "load_repositories",
    "save_repositories",
    "validate_repository_url",
    "add_repository",
    "remove_repository",
    "repository_exists",
    "get_repository",
    "list_repositories",
    "set_repository_enabled",
    "enable_repository",
    "disable_repository",
    "get_enabled_repositories",
    "load_repository",
    "search_repository",
    "find_package",
    "search_packages",

    "search",
    "format_results",

    "parse_version",
    "is_valid_version",
    "compare_versions",
    "is_newer_version",
    "is_older_version",
    "same_version",
    "get_version_status",

    "get_available_version",
    "check_update",
    "check_updates",
    "should_update",
]
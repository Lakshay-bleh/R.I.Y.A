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
]
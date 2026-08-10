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
    enable_repository,
    disable_repository,
    get_enabled_repositories,
    load_repository,
    search_repository,
    find_package,
    search_packages,
)

from .search import (
    search_packages,
)

from .lock import (
    create_lock,
    load_lock,
    save_lock,
    update_lock,
    lock_package,
    unlock_package,
    remove_from_lock,
    is_locked,
    get_locked_package,
    list_locked_packages,
    validate_lock,
    check_lock,
)

from .freeze import (
    freeze_packages,
    freeze_text,
    save_freeze,
)

from .environments import (
    create_environment,
    delete_environment,
    open_environment,
    close_environment,
    get_current_environment,
    list_environments,
    environment_exists,
    get_environment_info,
    get_environment_paths,
)

from .environment_manager import (
    EnvironmentManager,
)

from .executables import (
    register_entry_point,
    unregister_entry_point,
    entry_point_exists,
    get_entry_point,
    list_entry_points,
    resolve_entry_point,
    run_entry_point,
)

from .cache import (
    ensure_cache,
    load_cache,
    save_cache,
    cache_path,
    cache_exists,
    get_cached_package,
    cache_package,
    remove_cached_package,
    clear_cache,
    list_cached_packages,
    cache_size,
    package_checksum,
)

from .rollback import (
    ensure_rollback_registry,
    load_rollback_registry,
    save_rollback_registry,
    rollback_exists,
    get_rollback,
    list_rollbacks,
    backup_package,
    restore_package,
    remove_rollback,
    clear_rollbacks,
    rollback_version,
    rollback_metadata,
)

from .help import (
    get_package_help,
    package_help_exists,
    format_package_help,
    package_manager_help,
)

from .integration import (
    PackageStatus,
    get_package_status,
    validate_package_state,
    package_is_ready,
    package_summary,
    verify_package_manager,
    package_from_data,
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
    "enable_repository",
    "disable_repository",
    "get_enabled_repositories",
    "load_repository",
    "search_repository",
    "find_package",
    "search_packages",

    "create_lock",
    "load_lock",
    "save_lock",
    "update_lock",
    "lock_package",
    "unlock_package",
    "remove_from_lock",
    "is_locked",
    "get_locked_package",
    "list_locked_packages",
    "validate_lock",
    "check_lock",

    "freeze_packages",
    "freeze_text",
    "save_freeze",

    "create_environment",
    "delete_environment",
    "open_environment",
    "close_environment",
    "get_current_environment",
    "list_environments",
    "environment_exists",
    "get_environment_info",
    "get_environment_paths",
    "EnvironmentManager",

    "register_entry_point",
    "unregister_entry_point",
    "entry_point_exists",
    "get_entry_point",
    "list_entry_points",
    "resolve_entry_point",
    "run_entry_point",

    "ensure_cache",
    "load_cache",
    "save_cache",
    "cache_path",
    "cache_exists",
    "get_cached_package",
    "cache_package",
    "remove_cached_package",
    "clear_cache",
    "list_cached_packages",
    "cache_size",
    "package_checksum",

    "ensure_rollback_registry",
    "load_rollback_registry",
    "save_rollback_registry",
    "rollback_exists",
    "get_rollback",
    "list_rollbacks",
    "backup_package",
    "restore_package",
    "remove_rollback",
    "clear_rollbacks",
    "rollback_version",
    "rollback_metadata",

    "get_package_help",
    "package_help_exists",
    "format_package_help",
    "package_manager_help",

    "PackageStatus",
    "get_package_status",
    "validate_package_state",
    "package_is_ready",
    "package_summary",
    "verify_package_manager",
    "package_from_data",
]



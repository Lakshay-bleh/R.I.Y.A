"""
RIYA built-in Package Tool.

Exposes the public RIYA package-management subsystem through
the RIYA Tool Framework.

The package subsystem itself remains responsible for package logic.
This module is only the Tool Framework adapter.
"""

from __future__ import annotations

from typing import Any

from riya.tools.definition import Tool

from riya.packages.api import (
    Package,
    validate_package,
)

from riya.packages.manager import (
    PackageManager,
)

from riya.packages import cache
from riya.packages import dependencies
from riya.packages import environments
from riya.packages import executables
from riya.packages import freeze
from riya.packages import help as package_help
from riya.packages import integration
from riya.packages import lock
from riya.packages import manifest
from riya.packages import registry
from riya.packages import repositories
from riya.packages import rollback
from riya.packages import search
from riya.packages import upgrades
from riya.packages import versions


class PackageTool:
    """
    Public tool interface for the RIYA package subsystem.

    No package-management logic is duplicated here. Each method
    delegates to the corresponding riya.packages implementation.
    """

    def __init__(
        self,
        manager: PackageManager | None = None,
    ):
        self.manager = (
            manager
            if manager is not None
            else PackageManager()
        )

    # ============================================================
    # PACKAGE MANAGER
    # ============================================================

    def install(
        self,
        package: Package | dict,
        check_dependencies: bool = False,
    ):
        """
        Install a Package object or package dictionary.
        """

        if isinstance(package, dict):
            package = integration.package_from_data(
                package
            )

        if not isinstance(package, Package):
            return (
                False,
                "package must be a Package instance "
                "or package dictionary.",
            )

        return self.manager.install(
            package,
            check_dependencies=check_dependencies,
        )

    def install_data(
        self,
        name: str,
        version: str,
        description: str = "",
        dependencies: list[str] | None = None,
        metadata: dict | None = None,
        entry_points: dict | None = None,
        check_dependencies: bool = False,
    ):
        package = Package(
            name=name,
            version=version,
            description=description,
            dependencies=(
                list(dependencies)
                if dependencies is not None
                else []
            ),
            metadata=(
                dict(metadata)
                if metadata is not None
                else {}
            ),
            entry_points=(
                dict(entry_points)
                if entry_points is not None
                else {}
            ),
        )

        return self.manager.install(
            package,
            check_dependencies=check_dependencies,
        )

    def uninstall(
        self,
        name: str,
    ):
        return self.manager.uninstall(name)

    def info(
        self,
        name: str,
    ):
        return self.manager.info(name)

    def list(self):
        """
        List installed packages.

        The registry API returns a dictionary.
        """
        return registry.list_packages()

    # ============================================================
    # PACKAGE API / VALIDATION
    # ============================================================

    def validate(
        self,
        package: Package | dict,
    ):
        if isinstance(package, dict):
            package = integration.package_from_data(
                package
            )

        return validate_package(package)

    def from_data(
        self,
        data: dict,
    ):
        return integration.package_from_data(
            data
        )

    # ============================================================
    # REGISTRY
    # ============================================================

    def registry_ensure(self):
        return registry.ensure_registry()

    def registry_load(self):
        return registry.load_registry()

    def registry_save(
        self,
        data: dict,
    ):
        return registry.save_registry(data)

    def is_installed(
        self,
        name: str,
    ):
        if not isinstance(name, str):
            raise TypeError(
                "Package name must be a string."
            )

        name = name.strip()

        if not name:
            raise ValueError(
                "Package name cannot be empty."
            )

        return registry.is_installed(name)

    def get(
        self,
        name: str,
    ):
        if not isinstance(name, str):
            raise TypeError(
                "Package name must be a string."
            )

        name = name.strip()

        if not name:
            raise ValueError(
                "Package name cannot be empty."
            )

        return registry.get_package(name)

    def register(
        self,
        name: str,
        version: str,
        description: str = "",
        dependencies: list[str] | None = None,
        metadata: dict | None = None,
        entry_points: dict | None = None,
    ):
        return registry.register_package(
            name=name,
            version=version,
            description=description,
            dependencies=dependencies,
            metadata=metadata,
            entry_points=entry_points,
        )

    def unregister(
        self,
        name: str,
    ):
        return registry.unregister_package(name)

    # ============================================================
    # DEPENDENCIES
    # ============================================================

    def dependencies(
        self,
        name: str,
    ):
        return dependencies.get_dependencies(
            name
        )

    def missing_dependencies(
        self,
        name: str,
    ):
        return dependencies.find_missing_dependencies(
            name
        )

    def dependency_exists(
        self,
        package_name: str,
        dependency_name: str,
    ):
        return dependencies.dependency_exists(
            package_name,
            dependency_name,
        )

    def missing_dependencies_recursive(
        self,
        name: str,
    ):
        return dependencies.find_missing_dependencies_recursive(
            name
        )

    def dependency_graph(
        self,
        name: str,
    ):
        return dependencies.dependency_graph(
            name
        )

    def resolve_dependencies(
        self,
        name: str,
    ):
        return dependencies.resolve_dependencies(
            name
        )

    # ============================================================
    # REPOSITORIES
    # ============================================================

    def repository_ensure(self):
        return repositories.ensure_repository_registry()

    def repository_load_all(self):
        return repositories.load_repositories()

    def repository_save(
        self,
        data: dict,
    ):
        return repositories.save_repositories(
            data
        )

    def repository_url_valid(
        self,
        url: str,
    ):
        return repositories.validate_repository_url(
            url
        )

    def repository_add(
        self,
        name: str,
        url: str,
        enabled: bool = True,
    ):
        return repositories.add_repository(
            name,
            url,
            enabled=enabled,
        )

    def repository_remove(
        self,
        name: str,
    ):
        return repositories.remove_repository(
            name
        )

    def repository_exists(
        self,
        name: str,
    ):
        return repositories.repository_exists(
            name
        )

    def repository_get(
        self,
        name: str,
    ):
        return repositories.get_repository(
            name
        )

    def repository_list(self):
        return repositories.list_repositories()

    def repository_set_enabled(
        self,
        name: str,
        enabled: bool,
    ):
        return repositories.set_repository_enabled(
            name,
            enabled,
        )

    def repository_enable(
        self,
        name: str,
    ):
        return repositories.enable_repository(
            name
        )

    def repository_disable(
        self,
        name: str,
    ):
        return repositories.disable_repository(
            name
        )

    def repository_enabled(self):
        return repositories.get_enabled_repositories()

    def repository_load(
        self,
        name: str,
    ):
        return repositories.load_repository(
            name
        )

    def repository_search(
        self,
        repository_name: str,
        query: str,
    ):
        return repositories.search_repository(
            repository_name,
            query,
        )

    def repository_find_package(
        self,
        name: str,
        repository_name: str | None = None,
    ):
        return repositories.find_package(
            name,
            repository_name,
        )

    def repository_search_packages(
        self,
        query: str,
    ):
        return repositories.search_packages(
            query
        )

    # ============================================================
    # PACKAGE SEARCH
    # ============================================================

    def search(
        self,
        query: str,
    ):
        if not isinstance(query, str):
            raise TypeError(
                "Search query must be a string."
            )

        query = query.strip()

        if not query:
            raise ValueError(
                "Search query cannot be empty."
            )

        return search.search(query)

    def search_format(
        self,
        results,
    ):
        return search.format_results(results)

    # ============================================================
    # UPGRADES
    # ============================================================

    def available_version(
        self,
        name: str,
        repository_name: str | None = None,
    ):
        return upgrades.get_available_version(
            name,
            repository_name,
        )

    def check_update(
        self,
        name: str,
        repository_name: str | None = None,
    ):
        return upgrades.check_update(
            name,
            repository_name,
        )

    def check_updates(
        self,
        repository_name: str | None = None,
    ):
        return upgrades.check_updates(
            repository_name
        )

    def should_update(
        self,
        current,
        available,
    ):
        return upgrades.should_update(
            current,
            available,
        )

    # ============================================================
    # VERSIONS
    # ============================================================

    def parse_version(
        self,
        version,
    ):
        return versions.parse_version(
            version
        )

    def valid_version(
        self,
        version,
    ):
        return versions.is_valid_version(
            version
        )

    def compare_versions(
        self,
        current,
        available,
    ):
        return versions.compare_versions(
            current,
            available,
        )

    def newer_version(
        self,
        current,
        available,
    ):
        return versions.is_newer_version(
            current,
            available,
        )

    def older_version(
        self,
        current,
        available,
    ):
        return versions.is_older_version(
            current,
            available,
        )

    def same_version(
        self,
        current,
        available,
    ):
        return versions.same_version(
            current,
            available,
        )

    def version_status(
        self,
        current,
        available,
    ):
        return versions.get_version_status(
            current,
            available,
        )

    # ============================================================
    # LOCK FILE
    # ============================================================

    def lock_ensure(self):
        return lock.ensure_lock()

    def lock_load(self):
        return lock.load_lock()

    def lock_save(
        self,
        data: dict,
    ):
        return lock.save_lock(data)

    def lock_create(
        self,
        packages: dict | None = None,
    ):
        return lock.create_lock(packages)

    def lock_package(
        self,
        name,
        version,
        dependencies=None,
        repository=None,
        metadata=None,
    ):
        return lock.lock_package(
            name=name,
            version=version,
            dependencies=dependencies,
            repository=repository,
            metadata=metadata,
        )

    def lock_unlock(
        self,
        name,
    ):
        return lock.unlock_package(name)

    def lock_remove(
        self,
        name,
    ):
        return lock.remove_from_lock(name)

    def lock_update(
        self,
        name,
        version,
        dependencies=None,
        repository=None,
        metadata=None,
    ):
        return lock.update_lock(
            name=name,
            version=version,
            dependencies=dependencies,
            repository=repository,
            metadata=metadata,
        )

    def lock_is_locked(
        self,
        name,
    ):
        return lock.is_locked(name)

    def lock_get(
        self,
        name,
    ):
        return lock.get_locked_package(name)

    def lock_list(self):
        return lock.list_locked_packages()

    def lock_validate(
        self,
        data=None,
    ):
        return lock.validate_lock(data)

    def lock_check(
        self,
        packages=None,
    ):
        return lock.check_lock(packages)

    # ============================================================
    # FREEZE
    # ============================================================

    def freeze(self):
        return freeze.freeze_packages()

    def freeze_text(self):
        return freeze.freeze_text()

    def freeze_save(
        self,
        path,
    ):
        return freeze.save_freeze(path)

    # ============================================================
    # ENVIRONMENTS
    # ============================================================

    def environment_python(self):
        return environments.get_python()

    def environment_ensure_root(self):
        return environments.ensure_environment_root()

    def environment_ensure_current(self):
        return environments.ensure_current_file()

    def environment_load_current(self):
        return environments.load_current()

    def environment_save_current(
        self,
        name,
    ):
        return environments.save_current(name)

    def environment_create(
        self,
        name,
    ):
        return environments.create_environment(
            name
        )

    def environment_delete(
        self,
        name,
        force: bool = False,
    ):
        return environments.delete_environment(
            name,
            force=force,
        )

    def environment_open(
        self,
        name,
    ):
        return environments.open_environment(
            name
        )

    def environment_close(self):
        return environments.close_environment()

    def environment_current(self):
        return environments.get_current_environment()

    def environment_list(self):
        return environments.list_environments()

    def environment_exists(
        self,
        name,
    ):
        return environments.environment_exists(
            name
        )

    def environment_info(
        self,
        name=None,
    ):
        return environments.get_environment_info(
            name
        )

    def environment_paths(
        self,
        name=None,
    ):
        return environments.get_environment_paths(
            name
        )

    # ============================================================
    # ENVIRONMENT MANAGER
    # ============================================================

    def environment_manager_create(
        self,
        name,
    ):
        manager = environments.EnvironmentManager()
        return manager.create(name)

    def environment_manager_delete(
        self,
        name,
        force: bool = False,
    ):
        manager = environments.EnvironmentManager()
        return manager.delete(
            name,
            force=force,
        )

    def environment_manager_open(
        self,
        name,
    ):
        manager = environments.EnvironmentManager()
        return manager.open(name)

    def environment_manager_close(self):
        manager = environments.EnvironmentManager()
        return manager.close()

    def environment_manager_current(self):
        manager = environments.EnvironmentManager()
        return manager.current()

    def environment_manager_list(self):
        manager = environments.EnvironmentManager()
        return manager.list()

    def environment_manager_info(
        self,
        name=None,
    ):
        manager = environments.EnvironmentManager()
        return manager.info(name)

    def environment_manager_exists(
        self,
        name,
    ):
        manager = environments.EnvironmentManager()
        return manager.exists(name)

    def environment_manager_paths(
        self,
        name=None,
    ):
        manager = environments.EnvironmentManager()
        return manager.paths(name)

    # ============================================================
    # EXECUTABLES / ENTRY POINTS
    # ============================================================

    def entry_point_register(
        self,
        package_name,
        name,
        command,
    ):
        return executables.register_entry_point(
            package_name,
            name,
            command,
        )

    def entry_point_unregister(
        self,
        package_name,
        name,
    ):
        return executables.unregister_entry_point(
            package_name,
            name,
        )

    def entry_point_exists(
        self,
        package_name,
        name,
    ):
        return executables.entry_point_exists(
            package_name,
            name,
        )

    def entry_point_get(
        self,
        package_name,
        name,
    ):
        return executables.get_entry_point(
            package_name,
            name,
        )

    def entry_point_list(
        self,
        package_name,
    ):
        return executables.list_entry_points(
            package_name
        )

    def entry_point_resolve(
        self,
        package_name,
        name,
    ):
        return executables.resolve_entry_point(
            package_name,
            name,
        )

    def entry_point_run(
        self,
        package_name,
        name,
        args=None,
        timeout=120,
    ):
        return executables.run_entry_point(
            package_name,
            name,
            args=args,
            timeout=timeout,
        )

    # ============================================================
    # CACHE
    # ============================================================

    def cache_ensure(self):
        return cache.ensure_cache()

    def cache_load(self):
        return cache.load_cache()

    def cache_save(
        self,
        data: dict,
    ):
        return cache.save_cache(data)

    def cache_path(
        self,
        name,
        version,
    ):
        return cache.cache_path(
            name,
            version,
        )

    def cache_exists(
        self,
        name,
        version,
    ):
        return cache.cache_exists(
            name,
            version,
        )

    def cache_get(
        self,
        name,
        version,
    ):
        return cache.get_cached_package(
            name,
            version,
        )

    def cache_package(
        self,
        name,
        version,
        source,
        metadata=None,
    ):
        return cache.cache_package(
            name=name,
            version=version,
            source=source,
            metadata=metadata,
        )

    def cache_remove(
        self,
        name,
        version,
    ):
        return cache.remove_cached_package(
            name,
            version,
        )

    def cache_clear(self):
        return cache.clear_cache()

    def cache_list(self):
        return cache.list_cached_packages()

    def cache_size(self):
        return cache.cache_size()

    def cache_checksum(
        self,
        path,
    ):
        return cache.package_checksum(path)

    # ============================================================
    # ROLLBACK
    # ============================================================

    def rollback_ensure(self):
        return rollback.ensure_rollback_registry()

    def rollback_load(self):
        return rollback.load_rollback_registry()

    def rollback_save(
        self,
        data: dict,
    ):
        return rollback.save_rollback_registry(
            data
        )

    def rollback_exists(
        self,
        name,
    ):
        return rollback.rollback_exists(name)

    def rollback_get(
        self,
        name,
    ):
        return rollback.get_rollback(name)

    def rollback_list(self):
        return rollback.list_rollbacks()

    def rollback_backup(
        self,
        name,
        version,
        package_path,
        metadata=None,
    ):
        return rollback.backup_package(
            name=name,
            version=version,
            package_path=package_path,
            metadata=metadata,
        )

    def rollback_restore(
        self,
        name,
        package_path,
    ):
        return rollback.restore_package(
            name,
            package_path,
        )

    def rollback_remove(
        self,
        name,
    ):
        return rollback.remove_rollback(name)

    def rollback_clear(self):
        return rollback.clear_rollbacks()

    def rollback_version(
        self,
        name,
    ):
        return rollback.rollback_version(name)

    def rollback_metadata(
        self,
        name,
    ):
        return rollback.rollback_metadata(name)

    # ============================================================
    # MANIFEST
    # ============================================================

    def manifest_path(
        self,
        name,
    ):
        return manifest.manifest_path(name)

    def manifest_create(
        self,
        package: Package | dict,
    ):
        if isinstance(package, dict):
            package = integration.package_from_data(
                package
            )

        return manifest.create_manifest(
            package
        )

    def manifest_load(
        self,
        name,
    ):
        return manifest.load_manifest(name)

    def manifest_delete(
        self,
        name,
    ):
        return manifest.delete_manifest(name)

    # ============================================================
    # HELP
    # ============================================================

    def help(
        self,
        command=None,
    ):
        return package_help.get_package_help(
            command
        )

    def help_exists(
        self,
        command,
    ):
        return package_help.package_help_exists(
            command
        )

    def help_format(
        self,
        command=None,
    ):
        return package_help.format_package_help(
            command
        )

    def manager_help(self):
        return package_help.package_manager_help()

    # ============================================================
    # INTEGRATION / STATUS
    # ============================================================

    def status(
        self,
        name: str,
        environment: str | None = None,
    ):
        return integration.get_package_status(
            name,
            environment,
        )

    def validate_state(
        self,
        name: str,
        environment: str | None = None,
    ):
        return integration.validate_package_state(
            name,
            environment,
        )

    def ready(
        self,
        name: str,
        environment: str | None = None,
    ):
        return integration.package_is_ready(
            name,
            environment,
        )

    def summary(
        self,
        name: str,
        environment: str | None = None,
    ):
        return integration.package_summary(
            name,
            environment,
        )

    def verify_manager(self):
        return integration.verify_package_manager(
            self.manager
        )


# ======================================================================
# TOOL METADATA
# ======================================================================


def _make_tool(
    name: str,
    description: str,
    handler,
    capabilities: list[str],
    tags: list[str],
    risk: str = "safe",
):
    """
    Construct one RIYA Tool with consistent package metadata.
    """

    return Tool(
        name=name,
        description=description,
        handler=handler,
        metadata={
            "version": "1.0.0",
            "author": "RIYA",
            "category": "package",
            "tags": [
                "builtin",
                "package",
                *tags,
            ],
            "capabilities": capabilities,
            "risk": risk,
        },
    )


# ======================================================================
# TOOL FACTORY
# ======================================================================


def create_package_tools(
    manager: PackageManager | None = None,
) -> list[Tool]:
    """
    Create the complete public Package Tool surface.
    """

    package = PackageTool(
        manager=manager
    )

    tools = [

        # --------------------------------------------------------------
        # PACKAGE MANAGER
        # --------------------------------------------------------------

        _make_tool(
            "package.install",
            "Install a RIYA package.",
            package.install_data,
            ["install", "write"],
            ["install"],
            "dangerous",
        ),

        _make_tool(
            "package.install_data",
            "Install a package from explicit package fields.",
            package.install_data,
            ["install", "write"],
            ["install"],
            "dangerous",
        ),

        _make_tool(
            "package.uninstall",
            "Uninstall an installed RIYA package.",
            package.uninstall,
            ["delete", "write"],
            ["uninstall"],
            "dangerous",
        ),

        _make_tool(
            "package.info",
            "Get information about an installed package.",
            package.info,
            ["read", "inspect"],
            ["inspect"],
        ),

        _make_tool(
            "package.list",
            "List installed RIYA packages.",
            package.list,
            ["read", "list"],
            ["list"],
        ),

        _make_tool(
            "package.validate",
            "Validate a RIYA package definition.",
            package.validate,
            ["read", "inspect"],
            ["validation"],
        ),

        _make_tool(
            "package.from_data",
            "Create a Package object from package data.",
            package.from_data,
            ["read"],
            ["conversion"],
        ),

        # --------------------------------------------------------------
        # REGISTRY
        # --------------------------------------------------------------

        _make_tool(
            "package.registry.ensure",
            "Initialize the package registry.",
            package.registry_ensure,
            ["write"],
            ["registry"],
            "moderate",
        ),

        _make_tool(
            "package.registry.load",
            "Load the package registry.",
            package.registry_load,
            ["read"],
            ["registry"],
        ),

        _make_tool(
            "package.registry.save",
            "Save the package registry.",
            package.registry_save,
            ["write"],
            ["registry"],
            "dangerous",
        ),

        _make_tool(
            "package.registry.is_installed",
            "Check whether a package is installed.",
            package.is_installed,
            ["read"],
            ["registry"],
        ),

        _make_tool(
            "package.registry.get",
            "Get a package from the registry.",
            package.get,
            ["read", "inspect"],
            ["registry"],
        ),

        _make_tool(
            "package.registry.register",
            "Register a package.",
            package.register,
            ["write"],
            ["registry"],
            "dangerous",
        ),

        _make_tool(
            "package.registry.unregister",
            "Unregister a package.",
            package.unregister,
            ["delete", "write"],
            ["registry"],
            "dangerous",
        ),

        # --------------------------------------------------------------
        # DEPENDENCIES
        # --------------------------------------------------------------

        _make_tool(
            "package.dependencies",
            "Get direct package dependencies.",
            package.dependencies,
            ["read"],
            ["dependencies"],
        ),

        _make_tool(
            "package.dependencies.missing",
            "Find missing direct dependencies.",
            package.missing_dependencies,
            ["read", "inspect"],
            ["dependencies"],
        ),

        _make_tool(
            "package.dependencies.exists",
            "Check whether a package declares a dependency.",
            package.dependency_exists,
            ["read", "inspect"],
            ["dependencies"],
        ),

        _make_tool(
            "package.dependencies.missing_recursive",
            "Find missing dependencies recursively.",
            package.missing_dependencies_recursive,
            ["read", "inspect"],
            ["dependencies"],
        ),

        _make_tool(
            "package.dependencies.graph",
            "Build a recursive package dependency graph.",
            package.dependency_graph,
            ["read", "inspect"],
            ["dependencies"],
        ),

        _make_tool(
            "package.dependencies.resolve",
            "Resolve dependencies in dependency-first order.",
            package.resolve_dependencies,
            ["read", "inspect"],
            ["dependencies"],
        ),

        # --------------------------------------------------------------
        # REPOSITORIES
        # --------------------------------------------------------------

        _make_tool(
            "package.repository.ensure",
            "Initialize the repository registry.",
            package.repository_ensure,
            ["write"],
            ["repository"],
            "moderate",
        ),

        _make_tool(
            "package.repository.load_all",
            "Load configured repositories.",
            package.repository_load_all,
            ["read"],
            ["repository"],
        ),

        _make_tool(
            "package.repository.save",
            "Save repository configuration.",
            package.repository_save,
            ["write"],
            ["repository"],
            "dangerous",
        ),

        _make_tool(
            "package.repository.validate_url",
            "Validate a package repository URL.",
            package.repository_url_valid,
            ["read"],
            ["repository"],
        ),

        _make_tool(
            "package.repository.add",
            "Add a package repository.",
            package.repository_add,
            ["write", "network"],
            ["repository"],
            "dangerous",
        ),

        _make_tool(
            "package.repository.remove",
            "Remove a package repository.",
            package.repository_remove,
            ["delete", "write"],
            ["repository"],
            "dangerous",
        ),

        _make_tool(
            "package.repository.exists",
            "Check whether a repository exists.",
            package.repository_exists,
            ["read"],
            ["repository"],
        ),

        _make_tool(
            "package.repository.get",
            "Get repository information.",
            package.repository_get,
            ["read", "inspect"],
            ["repository"],
        ),

        _make_tool(
            "package.repository.list",
            "List configured repositories.",
            package.repository_list,
            ["read", "list"],
            ["repository"],
        ),

        _make_tool(
            "package.repository.set_enabled",
            "Enable or disable a repository.",
            package.repository_set_enabled,
            ["write"],
            ["repository"],
            "moderate",
        ),

        _make_tool(
            "package.repository.enable",
            "Enable a package repository.",
            package.repository_enable,
            ["write"],
            ["repository"],
            "moderate",
        ),

        _make_tool(
            "package.repository.disable",
            "Disable a package repository.",
            package.repository_disable,
            ["write"],
            ["repository"],
            "moderate",
        ),

        _make_tool(
            "package.repository.enabled",
            "List enabled package repositories.",
            package.repository_enabled,
            ["read", "list"],
            ["repository"],
        ),

        _make_tool(
            "package.repository.load",
            "Load packages from a repository.",
            package.repository_load,
            ["read", "network"],
            ["repository", "network"],
            "moderate",
        ),

        _make_tool(
            "package.repository.search",
            "Search a specific package repository.",
            package.repository_search,
            ["read", "network"],
            ["repository", "search"],
            "moderate",
        ),

        _make_tool(
            "package.repository.find",
            "Find a package in repositories.",
            package.repository_find_package,
            ["read", "network"],
            ["repository", "search"],
            "moderate",
        ),

        _make_tool(
            "package.repository.search_packages",
            "Search packages across enabled repositories.",
            package.repository_search_packages,
            ["read", "network"],
            ["repository", "search"],
            "moderate",
        ),

        # --------------------------------------------------------------
        # SEARCH
        # --------------------------------------------------------------

        _make_tool(
            "package.search",
            "Search configured package repositories.",
            package.search,
            ["read", "network"],
            ["search"],
            "moderate",
        ),

        _make_tool(
            "package.search.format",
            "Format package search results.",
            package.search_format,
            ["read"],
            ["search"],
        ),

        # --------------------------------------------------------------
        # UPGRADES
        # --------------------------------------------------------------

        _make_tool(
            "package.upgrade.available",
            "Get the available version of a package.",
            package.available_version,
            ["read", "network"],
            ["upgrade"],
            "moderate",
        ),

        _make_tool(
            "package.upgrade.check",
            "Check one package for an available update.",
            package.check_update,
            ["read", "network"],
            ["upgrade"],
            "moderate",
        ),

        _make_tool(
            "package.upgrade.check_all",
            "Check installed packages for updates.",
            package.check_updates,
            ["read", "network"],
            ["upgrade"],
            "moderate",
        ),

        _make_tool(
            "package.upgrade.should_update",
            "Determine whether a package should be updated.",
            package.should_update,
            ["read"],
            ["upgrade"],
        ),

        # --------------------------------------------------------------
        # VERSION
        # --------------------------------------------------------------

        _make_tool(
            "package.version.parse",
            "Parse a package version.",
            package.parse_version,
            ["read"],
            ["version"],
        ),

        _make_tool(
            "package.version.valid",
            "Check whether a package version is valid.",
            package.valid_version,
            ["read"],
            ["version"],
        ),

        _make_tool(
            "package.version.compare",
            "Compare two package versions.",
            package.compare_versions,
            ["read"],
            ["version"],
        ),

        _make_tool(
            "package.version.newer",
            "Check whether the available version is newer.",
            package.newer_version,
            ["read"],
            ["version"],
        ),

        _make_tool(
            "package.version.older",
            "Check whether the available version is older.",
            package.older_version,
            ["read"],
            ["version"],
        ),

        _make_tool(
            "package.version.same",
            "Check whether two package versions are equal.",
            package.same_version,
            ["read"],
            ["version"],
        ),

        _make_tool(
            "package.version.status",
            "Get the relationship between package versions.",
            package.version_status,
            ["read"],
            ["version"],
        ),

        # --------------------------------------------------------------
        # LOCK
        # --------------------------------------------------------------

        _make_tool(
            "package.lock.ensure",
            "Initialize the package lock.",
            package.lock_ensure,
            ["write"],
            ["lock"],
            "moderate",
        ),

        _make_tool(
            "package.lock.load",
            "Load the package lock.",
            package.lock_load,
            ["read"],
            ["lock"],
        ),

        _make_tool(
            "package.lock.save",
            "Save the package lock.",
            package.lock_save,
            ["write"],
            ["lock"],
            "dangerous",
        ),

        _make_tool(
            "package.lock.create",
            "Create or replace the package lock.",
            package.lock_create,
            ["write"],
            ["lock"],
            "dangerous",
        ),

        _make_tool(
            "package.lock.package",
            "Lock a package to a specific version.",
            package.lock_package,
            ["write"],
            ["lock"],
            "moderate",
        ),

        _make_tool(
            "package.lock.unlock",
            "Unlock a package.",
            package.lock_unlock,
            ["write"],
            ["lock"],
            "moderate",
        ),

        _make_tool(
            "package.lock.remove",
            "Remove a package from the lock.",
            package.lock_remove,
            ["write"],
            ["lock"],
            "moderate",
        ),

        _make_tool(
            "package.lock.update",
            "Update a locked package.",
            package.lock_update,
            ["write"],
            ["lock"],
            "moderate",
        ),

        _make_tool(
            "package.lock.is_locked",
            "Check whether a package is locked.",
            package.lock_is_locked,
            ["read"],
            ["lock"],
        ),

        _make_tool(
            "package.lock.get",
            "Get a locked package.",
            package.lock_get,
            ["read", "inspect"],
            ["lock"],
        ),

        _make_tool(
            "package.lock.list",
            "List locked packages.",
            package.lock_list,
            ["read", "list"],
            ["lock"],
        ),

        _make_tool(
            "package.lock.validate",
            "Validate package lock data.",
            package.lock_validate,
            ["read", "inspect"],
            ["lock"],
        ),

        _make_tool(
            "package.lock.check",
            "Check installed packages against the lock.",
            package.lock_check,
            ["read", "inspect"],
            ["lock"],
        ),

        # --------------------------------------------------------------
        # FREEZE
        # --------------------------------------------------------------

        _make_tool(
            "package.freeze",
            "Return installed packages in freeze format.",
            package.freeze,
            ["read"],
            ["freeze"],
        ),

        _make_tool(
            "package.freeze.text",
            "Return the package freeze as text.",
            package.freeze_text,
            ["read"],
            ["freeze"],
        ),

        _make_tool(
            "package.freeze.save",
            "Write the package freeze to a file.",
            package.freeze_save,
            ["write"],
            ["freeze"],
            "moderate",
        ),

        # --------------------------------------------------------------
        # ENVIRONMENTS
        # --------------------------------------------------------------

        _make_tool(
            "package.environment.python",
            "Get the Python executable used by RIYA.",
            package.environment_python,
            ["read"],
            ["environment"],
        ),

        _make_tool(
            "package.environment.ensure_root",
            "Initialize the environment root.",
            package.environment_ensure_root,
            ["write"],
            ["environment"],
            "moderate",
        ),

        _make_tool(
            "package.environment.ensure_current",
            "Initialize the current environment file.",
            package.environment_ensure_current,
            ["write"],
            ["environment"],
            "moderate",
        ),

        _make_tool(
            "package.environment.load_current",
            "Load current environment information.",
            package.environment_load_current,
            ["read"],
            ["environment"],
        ),

        _make_tool(
            "package.environment.save_current",
            "Set the current environment.",
            package.environment_save_current,
            ["write"],
            ["environment"],
            "moderate",
        ),

        _make_tool(
            "package.environment.create",
            "Create a package environment.",
            package.environment_create,
            ["write"],
            ["environment"],
            "moderate",
        ),

        _make_tool(
            "package.environment.delete",
            "Delete a package environment.",
            package.environment_delete,
            ["delete", "write"],
            ["environment"],
            "dangerous",
        ),

        _make_tool(
            "package.environment.open",
            "Open a package environment.",
            package.environment_open,
            ["write"],
            ["environment"],
            "moderate",
        ),

        _make_tool(
            "package.environment.close",
            "Close the active package environment.",
            package.environment_close,
            ["write"],
            ["environment"],
            "moderate",
        ),

        _make_tool(
            "package.environment.current",
            "Get the active package environment.",
            package.environment_current,
            ["read"],
            ["environment"],
        ),

        _make_tool(
            "package.environment.list",
            "List package environments.",
            package.environment_list,
            ["read", "list"],
            ["environment"],
        ),

        _make_tool(
            "package.environment.exists",
            "Check whether an environment exists.",
            package.environment_exists,
            ["read"],
            ["environment"],
        ),

        _make_tool(
            "package.environment.info",
            "Get package environment information.",
            package.environment_info,
            ["read", "inspect"],
            ["environment"],
        ),

        _make_tool(
            "package.environment.paths",
            "Get paths belonging to an environment.",
            package.environment_paths,
            ["read"],
            ["environment"],
        ),

        # --------------------------------------------------------------
        # ENVIRONMENT MANAGER
        # --------------------------------------------------------------

        _make_tool(
            "package.environment_manager.create",
            "Create an environment through EnvironmentManager.",
            package.environment_manager_create,
            ["write"],
            ["environment"],
            "moderate",
        ),

        _make_tool(
            "package.environment_manager.delete",
            "Delete an environment through EnvironmentManager.",
            package.environment_manager_delete,
            ["delete", "write"],
            ["environment"],
            "dangerous",
        ),

        _make_tool(
            "package.environment_manager.open",
            "Open an environment through EnvironmentManager.",
            package.environment_manager_open,
            ["write"],
            ["environment"],
            "moderate",
        ),

        _make_tool(
            "package.environment_manager.close",
            "Close an environment through EnvironmentManager.",
            package.environment_manager_close,
            ["write"],
            ["environment"],
            "moderate",
        ),

        _make_tool(
            "package.environment_manager.current",
            "Get the current environment through EnvironmentManager.",
            package.environment_manager_current,
            ["read"],
            ["environment"],
        ),

        _make_tool(
            "package.environment_manager.list",
            "List environments through EnvironmentManager.",
            package.environment_manager_list,
            ["read", "list"],
            ["environment"],
        ),

        _make_tool(
            "package.environment_manager.info",
            "Get environment information through EnvironmentManager.",
            package.environment_manager_info,
            ["read", "inspect"],
            ["environment"],
        ),

        _make_tool(
            "package.environment_manager.exists",
            "Check an environment through EnvironmentManager.",
            package.environment_manager_exists,
            ["read"],
            ["environment"],
        ),

        _make_tool(
            "package.environment_manager.paths",
            "Get environment paths through EnvironmentManager.",
            package.environment_manager_paths,
            ["read"],
            ["environment"],
        ),

        # --------------------------------------------------------------
        # ENTRY POINTS
        # --------------------------------------------------------------

        _make_tool(
            "package.entry_point.register",
            "Register a package entry point.",
            package.entry_point_register,
            ["write", "execute"],
            ["entry-point"],
            "dangerous",
        ),

        _make_tool(
            "package.entry_point.unregister",
            "Remove a package entry point.",
            package.entry_point_unregister,
            ["delete", "write"],
            ["entry-point"],
            "dangerous",
        ),

        _make_tool(
            "package.entry_point.exists",
            "Check whether an entry point exists.",
            package.entry_point_exists,
            ["read"],
            ["entry-point"],
        ),

        _make_tool(
            "package.entry_point.get",
            "Get a package entry point.",
            package.entry_point_get,
            ["read", "inspect"],
            ["entry-point"],
        ),

        _make_tool(
            "package.entry_point.list",
            "List package entry points.",
            package.entry_point_list,
            ["read", "list"],
            ["entry-point"],
        ),

        _make_tool(
            "package.entry_point.resolve",
            "Resolve a package entry point command.",
            package.entry_point_resolve,
            ["read", "inspect"],
            ["entry-point"],
        ),

        _make_tool(
            "package.entry_point.run",
            "Execute a package entry point.",
            package.entry_point_run,
            ["execute"],
            ["entry-point", "execute"],
            "dangerous",
        ),

        # --------------------------------------------------------------
        # CACHE
        # --------------------------------------------------------------

        _make_tool(
            "package.cache.ensure",
            "Initialize the package cache.",
            package.cache_ensure,
            ["write"],
            ["cache"],
            "moderate",
        ),

        _make_tool(
            "package.cache.load",
            "Load the package cache.",
            package.cache_load,
            ["read"],
            ["cache"],
        ),

        _make_tool(
            "package.cache.save",
            "Save package cache data.",
            package.cache_save,
            ["write"],
            ["cache"],
            "dangerous",
        ),

        _make_tool(
            "package.cache.path",
            "Get a package cache path.",
            package.cache_path,
            ["read"],
            ["cache"],
        ),

        _make_tool(
            "package.cache.exists",
            "Check whether a package is cached.",
            package.cache_exists,
            ["read"],
            ["cache"],
        ),

        _make_tool(
            "package.cache.get",
            "Get cached package information.",
            package.cache_get,
            ["read", "inspect"],
            ["cache"],
        ),

        _make_tool(
            "package.cache.package",
            "Cache a package.",
            package.cache_package,
            ["write"],
            ["cache"],
            "moderate",
        ),

        _make_tool(
            "package.cache.remove",
            "Remove a package from cache.",
            package.cache_remove,
            ["delete", "write"],
            ["cache"],
            "dangerous",
        ),

        _make_tool(
            "package.cache.clear",
            "Clear the package cache.",
            package.cache_clear,
            ["delete", "write"],
            ["cache"],
            "dangerous",
        ),

        _make_tool(
            "package.cache.list",
            "List cached packages.",
            package.cache_list,
            ["read", "list"],
            ["cache"],
        ),

        _make_tool(
            "package.cache.size",
            "Get total package cache size.",
            package.cache_size,
            ["read"],
            ["cache"],
        ),

        _make_tool(
            "package.cache.checksum",
            "Calculate a package checksum.",
            package.cache_checksum,
            ["read"],
            ["cache", "integrity"],
        ),

        # --------------------------------------------------------------
        # ROLLBACK
        # --------------------------------------------------------------

        _make_tool(
            "package.rollback.ensure",
            "Initialize the rollback registry.",
            package.rollback_ensure,
            ["write"],
            ["rollback"],
            "moderate",
        ),

        _make_tool(
            "package.rollback.load",
            "Load rollback registry data.",
            package.rollback_load,
            ["read"],
            ["rollback"],
        ),

        _make_tool(
            "package.rollback.save",
            "Save rollback registry data.",
            package.rollback_save,
            ["write"],
            ["rollback"],
            "dangerous",
        ),

        _make_tool(
            "package.rollback.exists",
            "Check whether a rollback exists.",
            package.rollback_exists,
            ["read"],
            ["rollback"],
        ),

        _make_tool(
            "package.rollback.get",
            "Get rollback information.",
            package.rollback_get,
            ["read", "inspect"],
            ["rollback"],
        ),

        _make_tool(
            "package.rollback.list",
            "List package rollbacks.",
            package.rollback_list,
            ["read", "list"],
            ["rollback"],
        ),

        _make_tool(
            "package.rollback.backup",
            "Create a package rollback backup.",
            package.rollback_backup,
            ["write"],
            ["rollback"],
            "dangerous",
        ),

        _make_tool(
            "package.rollback.restore",
            "Restore a package from rollback.",
            package.rollback_restore,
            ["write", "delete"],
            ["rollback"],
            "dangerous",
        ),

        _make_tool(
            "package.rollback.remove",
            "Remove a rollback backup.",
            package.rollback_remove,
            ["delete", "write"],
            ["rollback"],
            "dangerous",
        ),

        _make_tool(
            "package.rollback.clear",
            "Clear all rollback backups.",
            package.rollback_clear,
            ["delete", "write"],
            ["rollback"],
            "dangerous",
        ),

        _make_tool(
            "package.rollback.version",
            "Get the rollback version.",
            package.rollback_version,
            ["read"],
            ["rollback"],
        ),

        _make_tool(
            "package.rollback.metadata",
            "Get rollback metadata.",
            package.rollback_metadata,
            ["read", "inspect"],
            ["rollback"],
        ),

        # --------------------------------------------------------------
        # MANIFEST
        # --------------------------------------------------------------

        _make_tool(
            "package.manifest.path",
            "Get the package manifest path.",
            package.manifest_path,
            ["read"],
            ["manifest"],
        ),

        _make_tool(
            "package.manifest.create",
            "Create a package manifest.",
            package.manifest_create,
            ["write"],
            ["manifest"],
            "moderate",
        ),

        _make_tool(
            "package.manifest.load",
            "Load a package manifest.",
            package.manifest_load,
            ["read", "inspect"],
            ["manifest"],
        ),

        _make_tool(
            "package.manifest.delete",
            "Delete a package manifest.",
            package.manifest_delete,
            ["delete", "write"],
            ["manifest"],
            "dangerous",
        ),

        # --------------------------------------------------------------
        # HELP
        # --------------------------------------------------------------

        _make_tool(
            "package.help",
            "Get package manager help.",
            package.help,
            ["read"],
            ["help"],
        ),

        _make_tool(
            "package.help.exists",
            "Check whether package help exists.",
            package.help_exists,
            ["read"],
            ["help"],
        ),

        _make_tool(
            "package.help.format",
            "Format package manager help.",
            package.help_format,
            ["read"],
            ["help"],
        ),

        _make_tool(
            "package.help.manager",
            "Get complete package manager help.",
            package.manager_help,
            ["read"],
            ["help"],
        ),

        # --------------------------------------------------------------
        # INTEGRATION / STATUS
        # --------------------------------------------------------------

        _make_tool(
            "package.status",
            "Get package status.",
            package.status,
            ["read", "inspect"],
            ["status"],
        ),

        _make_tool(
            "package.validate_state",
            "Validate installed package state.",
            package.validate_state,
            ["read", "inspect"],
            ["status"],
        ),

        _make_tool(
            "package.ready",
            "Check whether a package is ready.",
            package.ready,
            ["read", "inspect"],
            ["status"],
        ),

        _make_tool(
            "package.summary",
            "Get a complete package summary.",
            package.summary,
            ["read", "inspect"],
            ["status"],
        ),

        _make_tool(
            "package.verify_manager",
            "Verify the PackageManager instance.",
            package.verify_manager,
            ["read", "inspect"],
            ["status"],
        ),
    ]

    return tools
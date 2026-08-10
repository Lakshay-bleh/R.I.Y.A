from jarvis.packages.registry import (
    get_package,
    is_installed,
)


def get_dependencies(name: str):
    """
    Return the direct dependencies of a package.

    Returns None if the package does not exist.
    """

    package = get_package(name)

    if package is None:
        return None

    return package.get(
        "dependencies",
        [],
    )


def find_missing_dependencies(name: str):
    """
    Return direct dependencies of a package
    that are not installed.
    """

    dependencies = get_dependencies(name)

    if dependencies is None:
        return None

    return [
        dependency
        for dependency in dependencies
        if not is_installed(dependency)
    ]


def dependency_exists(
    package_name: str,
    dependency_name: str,
) -> bool:
    """
    Check whether a package declares a dependency.
    """

    dependencies = get_dependencies(package_name)

    if dependencies is None:
        return False

    return dependency_name in dependencies


def find_missing_dependencies_recursive(name: str):
    """
    Find all missing dependencies recursively.
    """

    if get_package(name) is None:
        return None

    missing = []
    visited = set()

    def visit(package_name):

        if package_name in visited:
            return

        visited.add(package_name)

        dependencies = get_dependencies(
            package_name
        )

        if dependencies is None:
            return

        for dependency in dependencies:

            if not is_installed(dependency):

                if dependency not in missing:
                    missing.append(dependency)

                continue

            visit(dependency)

    visit(name)

    return missing


def dependency_graph(name: str):
    """
    Build a dependency graph recursively.
    """

    if get_package(name) is None:
        return None

    graph = {}
    visited = set()

    def visit(package_name):

        if package_name in visited:
            return

        visited.add(package_name)

        dependencies = get_dependencies(
            package_name
        )

        if dependencies is None:
            return

        graph[package_name] = list(
            dependencies
        )

        for dependency in dependencies:

            if is_installed(dependency):
                visit(dependency)

    visit(name)

    return graph


def resolve_dependencies(name: str):
    """
    Resolve dependencies in dependency-first order.

    Returns:
        (True, resolved_dependencies)

    or:

        (False, error_message)
    """

    if get_package(name) is None:
        return (
            False,
            f"Package '{name}' is not installed.",
        )

    resolved = []
    visiting = set()
    visited = set()

    def visit(package_name):

        if package_name in visiting:
            raise RuntimeError(
                f"Dependency cycle detected involving "
                f"'{package_name}'."
            )

        if package_name in visited:
            return

        visiting.add(package_name)

        dependencies = get_dependencies(
            package_name
        )

        if dependencies is None:
            visiting.remove(package_name)
            return

        for dependency in dependencies:

            if not is_installed(dependency):
                raise LookupError(
                    f"Missing dependency: "
                    f"'{dependency}'"
                )

            visit(dependency)

        visiting.remove(package_name)
        visited.add(package_name)

        resolved.append(package_name)

    try:
        visit(name)

    except RuntimeError as error:
        return (
            False,
            str(error),
        )

    except LookupError as error:
        return (
            False,
            str(error),
        )

    return (
        True,
        resolved,
    )
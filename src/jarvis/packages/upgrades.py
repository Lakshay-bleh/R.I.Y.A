# src/jarvis/packages/upgrades.py

from jarvis.packages.repositories import find_package
from jarvis.packages.registry import get_package

from jarvis.packages.versions import (
    compare_versions,
    get_version_status,
)


def get_available_version(
    name,
    repository_name=None,
):
    success, package = find_package(
        name,
        repository_name,
    )

    if not success:
        return False, package

    version = package.get("version")

    if not version:
        return (
            False,
            f"Package '{name}' has no version.",
        )

    return True, version


def check_update(
    name,
    repository_name=None,
):
    installed = get_package(name)

    if installed is None:
        return (
            False,
            f"Package '{name}' is not installed.",
        )

    current_version = installed.get(
        "version"
    )

    success, available = (
        get_available_version(
            name,
            repository_name,
        )
    )

    if not success:
        return False, available

    status = get_version_status(
        current_version,
        available,
    )

    return True, {
        "name": name,
        "current": current_version,
        "available": available,
        "status": status,
    }


def check_updates(
    repository_name=None,
):
    from jarvis.packages.registry import (
        list_packages,
    )

    installed = list_packages()

    results = []

    for name, package in installed.items():
        success, result = check_update(
            name,
            repository_name,
        )

        if not success:
            continue

        if result["status"] == "update-available":
            results.append(result)

    return results


def should_update(
    current,
    available,
):
    return (
        compare_versions(
            current,
            available,
        )
        == -1
    )
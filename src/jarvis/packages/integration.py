from dataclasses import dataclass
from typing import Any

from jarvis.packages.api import Package
from jarvis.packages.manager import PackageManager
from jarvis.packages.registry import (
    is_installed,
    get_package,
)
from jarvis.packages.dependencies import (
    find_missing_dependencies,
)
from jarvis.packages.lock import (
    is_locked,
)
from jarvis.packages.environments import (
    environment_exists,
)
from jarvis.packages.executables import (
    entry_point_exists,
)


@dataclass
class PackageStatus:
    name: str
    installed: bool
    locked: bool
    missing_dependencies: list[str]
    environment_exists: bool
    entry_points: list[str]


def get_package_status(
    name: str,
    environment: str | None = None,
) -> PackageStatus:

    installed = is_installed(name)

    missing = []

    if installed:
        result = find_missing_dependencies(name)

        if result is not None:
            missing = list(result)

    locked = is_locked(name)

    environment_available = False

    if environment is not None:
        environment_available = environment_exists(
            environment
        )

    package = get_package(name)

    entry_points = []

    if package is not None:

        raw_entry_points = (
            package.get("entry_points", {})
            if isinstance(package, dict)
            else getattr(
                package,
                "entry_points",
                {},
            )
        )

        if isinstance(
            raw_entry_points,
            dict,
        ):
            entry_points = list(
                raw_entry_points.keys()
            )

    return PackageStatus(
        name=name,
        installed=installed,
        locked=locked,
        missing_dependencies=missing,
        environment_exists=environment_available,
        entry_points=entry_points,
    )


def validate_package_state(
    name: str,
    environment: str | None = None,
) -> list[str]:

    errors = []

    if not is_installed(name):
        errors.append(
            f"Package '{name}' is not installed."
        )
        return errors

    missing = find_missing_dependencies(name)

    if missing:
        errors.append(
            "Missing dependencies: "
            + ", ".join(missing)
        )

    if environment is not None:
        if not environment_exists(environment):
            errors.append(
                f"Environment '{environment}' "
                "does not exist."
            )

    return errors


def package_is_ready(
    name: str,
    environment: str | None = None,
) -> bool:

    errors = validate_package_state(
        name,
        environment,
    )

    return not errors


def package_summary(
    name: str,
    environment: str | None = None,
) -> dict[str, Any]:

    status = get_package_status(
        name,
        environment,
    )

    return {
        "name": status.name,
        "installed": status.installed,
        "locked": status.locked,
        "missing_dependencies": (
            status.missing_dependencies
        ),
        "environment_exists": (
            status.environment_exists
        ),
        "entry_points": (
            status.entry_points
        ),
        "ready": package_is_ready(
            name,
            environment,
        ),
    }


def verify_package_manager(
    manager: PackageManager,
) -> list[str]:

    errors = []

    if not isinstance(
        manager,
        PackageManager,
    ):
        errors.append(
            "manager must be a PackageManager instance."
        )

    return errors


def package_from_data(
    data: dict,
) -> Package:

    if not isinstance(data, dict):
        raise TypeError(
            "Package data must be a dictionary."
        )

    return Package(
        name=data.get(
            "name",
            "",
        ),
        version=data.get(
            "version",
            "",
        ),
        description=data.get(
            "description",
            "",
        ),
        dependencies=list(
            data.get(
                "dependencies",
                [],
            )
        ),
        metadata=dict(
            data.get(
                "metadata",
                {},
            )
        ),
        entry_points=dict(
            data.get(
                "entry_points",
                {},
            )
        ),
    )
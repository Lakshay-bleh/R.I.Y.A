from dataclasses import dataclass, field


@dataclass
class Package:
    name: str
    version: str
    description: str = ""

    dependencies: list[str] = field(
        default_factory=list
    )

    metadata: dict = field(
        default_factory=dict
    )

    entry_points: dict = field(
        default_factory=dict
    )


def validate_package(package: Package):
    errors = []

    if not isinstance(
        package,
        Package,
    ):
        return [
            "package must be a Package instance."
        ]

    if (
        not isinstance(
            package.name,
            str,
        )
        or not package.name
    ):
        errors.append(
            "Package name must be a non-empty string."
        )

    if (
        not isinstance(
            package.version,
            str,
        )
        or not package.version
    ):
        errors.append(
            "Package version must be a non-empty string."
        )

    if not isinstance(
        package.description,
        str,
    ):
        errors.append(
            "Package description must be a string."
        )

    if not isinstance(
        package.dependencies,
        list,
    ):
        errors.append(
            "Package dependencies must be a list."
        )
    else:
        for dependency in package.dependencies:
            if (
                not isinstance(
                    dependency,
                    str,
                )
                or not dependency
            ):
                errors.append(
                    "Package dependencies must contain "
                    "non-empty strings."
                )

    if not isinstance(
        package.metadata,
        dict,
    ):
        errors.append(
            "Package metadata must be a dictionary."
        )

    if not isinstance(
        package.entry_points,
        dict,
    ):
        errors.append(
            "Package entry points must be a dictionary."
        )

    return errors
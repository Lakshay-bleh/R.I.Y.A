from dataclasses import dataclass, field
import re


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


# v0.5.10 package validation
_NAME_PATTERN = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]*$"
)

_VERSION_PATTERN = re.compile(
    r"^\d+\.\d+\.\d+$"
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

    # -------------------------
    # Name validation
    # -------------------------

    if (
        not isinstance(
            package.name,
            str,
        )
        or not package.name.strip()
    ):
        errors.append(
            "Package name must be a non-empty string."
        )

    elif not _NAME_PATTERN.match(
        package.name
    ):
        errors.append(
            "Package name may contain only "
            "letters, numbers, '.', '_' and '-'."
        )

    # -------------------------
    # Version validation
    # -------------------------

    if (
        not isinstance(
            package.version,
            str,
        )
        or not package.version.strip()
    ):
        errors.append(
            "Package version must be a non-empty string."
        )

    elif not _VERSION_PATTERN.match(
        package.version
    ):
        errors.append(
            "Package version must use "
            "MAJOR.MINOR.PATCH format."
        )

    # -------------------------
    # Description validation
    # -------------------------

    if not isinstance(
        package.description,
        str,
    ):
        errors.append(
            "Package description must be a string."
        )

    # -------------------------
    # Dependencies validation
    # -------------------------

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
                or not dependency.strip()
            ):
                errors.append(
                    "Package dependencies must contain "
                    "non-empty strings."
                )
                break

            if not _NAME_PATTERN.match(
                dependency
            ):
                errors.append(
                    "Package dependency names may contain "
                    "only letters, numbers, '.', '_' and '-'."
                )
                break

    # -------------------------
    # Metadata validation
    # -------------------------

    if not isinstance(
        package.metadata,
        dict,
    ):
        errors.append(
            "Package metadata must be a dictionary."
        )

    # -------------------------
    # Entry points validation
    # -------------------------

    if not isinstance(
        package.entry_points,
        dict,
    ):
        errors.append(
            "Package entry points must be a dictionary."
        )

    return errors
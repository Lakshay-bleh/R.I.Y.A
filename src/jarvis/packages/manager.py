from pathlib import Path
import shutil

from jarvis.packages.api import (
    Package,
    validate_package,
)

from jarvis.packages.registry import (
    is_installed,
    get_package,
    register_package,
    unregister_package,
    list_packages,
)

PACKAGE_DIR = (
    Path.home()
    / ".jarvis"
    / "packages"
)


class PackageManager:

    def __init__(self):
        PACKAGE_DIR.mkdir(
            parents=True,
            exist_ok=True,
        )

    def install(
        self,
        package: Package,
        check_dependencies=False,
    ):
        errors = validate_package(package)

        if errors:
            return False, "; ".join(errors)

        if is_installed(package.name):
            return (
                False,
                f"Package '{package.name}' "
                "is already installed.",
            )

        # Only check dependencies when explicitly requested.
        if check_dependencies:
            missing = [
                dependency
                for dependency in package.dependencies
                if not is_installed(dependency)
            ]

            if missing:
                return (
                    False,
                    "Missing dependencies: "
                    + ", ".join(missing),
                )

        package_path = PACKAGE_DIR / package.name

        try:
            package_path.mkdir(
                parents=True,
                exist_ok=False,
            )

            register_package(
                name=package.name,
                version=package.version,
                description=package.description,
                dependencies=package.dependencies,
                metadata=package.metadata,
                entry_points=package.entry_points,
            )

        except Exception as error:
            # Roll back the package directory if registration fails.
            if package_path.exists():
                shutil.rmtree(
                    package_path,
                    ignore_errors=True,
                )

            return (
                False,
                f"Failed to install "
                f"'{package.name}': {error}",
            )

        return (
            True,
            f"Package '{package.name}' installed.",
        )

    def uninstall(self, name: str):

        if not is_installed(name):
            return (
                False,
                f"Package '{name}' is not installed.",
            )

        package_path = (
            PACKAGE_DIR / name
        )

        try:
            if package_path.exists():
                shutil.rmtree(package_path)

            unregister_package(name)

        except Exception as error:
            return (
                False,
                f"Failed to uninstall "
                f"'{name}': {error}",
            )

        return (
            True,
            f"Package '{name}' uninstalled.",
        )

    def info(self, name: str):

        package = get_package(name)

        if package is None:
            return None

        return package

    def list(self):
        return list_packages()
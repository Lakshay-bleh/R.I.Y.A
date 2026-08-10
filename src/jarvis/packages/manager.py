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
        try:
            PACKAGE_DIR.mkdir(
                parents=True,
                exist_ok=True,
            )
        except OSError as error:
            raise RuntimeError(
                f"Could not initialize package directory: "
                f"{error}"
            ) from error

    def install(
        self,
        package: Package,
        check_dependencies=False,
    ):
        # Validate input safely.
        try:
            errors = validate_package(package)
        except Exception as error:
            return (
                False,
                f"Package validation failed: {error}",
            )

        if errors:
            return (
                False,
                "; ".join(errors),
            )

        try:
            if is_installed(package.name):
                return (
                    False,
                    f"Package '{package.name}' "
                    "is already installed.",
                )
        except Exception as error:
            return (
                False,
                f"Could not check whether "
                f"'{package.name}' is installed: {error}",
            )

        # Dependency checking is optional.
        if check_dependencies:
            try:
                missing = [
                    dependency
                    for dependency
                    in package.dependencies
                    if not is_installed(dependency)
                ]
            except Exception as error:
                return (
                    False,
                    f"Could not check dependencies "
                    f"for '{package.name}': {error}",
                )

            if missing:
                return (
                    False,
                    "Missing dependencies: "
                    + ", ".join(missing),
                )

        package_path = (
            PACKAGE_DIR / package.name
        )

        try:
            package_path.mkdir(
                parents=True,
                exist_ok=False,
            )
        except FileExistsError:
            return (
                False,
                f"Package directory for "
                f"'{package.name}' already exists.",
            )
        except OSError as error:
            return (
                False,
                f"Could not create package directory "
                f"for '{package.name}': {error}",
            )

        try:
            register_package(
                name=package.name,
                version=package.version,
                description=package.description,
                dependencies=package.dependencies,
                metadata=package.metadata,
                entry_points=package.entry_points,
            )

        except Exception as error:
            # Roll back the filesystem change.
            try:
                if package_path.exists():
                    shutil.rmtree(
                        package_path,
                        ignore_errors=True,
                    )
            except OSError:
                pass

            return (
                False,
                f"Failed to register "
                f"'{package.name}': {error}",
            )

        return (
            True,
            f"Package '{package.name}' installed.",
        )

    def uninstall(self, name: str):

        if not isinstance(name, str):
            return (
                False,
                "Package name must be a string.",
            )

        name = name.strip()

        if not name:
            return (
                False,
                "Package name cannot be empty.",
            )

        try:
            installed = is_installed(name)
        except Exception as error:
            return (
                False,
                f"Could not check package "
                f"'{name}': {error}",
            )

        if not installed:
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

        except OSError as error:
            return (
                False,
                f"Could not remove package "
                f"'{name}': {error}",
            )

        try:
            unregister_package(name)

        except Exception as error:
            return (
                False,
                f"Could not unregister "
                f"'{name}': {error}",
            )

        return (
            True,
            f"Package '{name}' uninstalled.",
        )

    def info(self, name: str):

        if not isinstance(name, str):
            return None

        name = name.strip()

        if not name:
            return None

        try:
            data = get_package(name)
        except Exception:
            return None

        if data is None:
            return None

        if isinstance(data, Package):
            return data

        if not isinstance(data, dict):
            return None

        if (
            "package" in data
            and isinstance(
                data["package"],
                dict,
            )
        ):
            data = data["package"]

        return Package(
            name=data.get("name") or name,
            version=data.get(
                "version",
                "",
            ),
            description=data.get(
                "description",
                "",
            ),
            dependencies=data.get(
                "dependencies",
                [],
            ),
            metadata=data.get(
                "metadata",
                {},
            ),
            entry_points=data.get(
                "entry_points",
                {},
            ),
        )

    def list(self):

        try:
            return list_packages()
        except Exception:
            return {}
from pathlib import Path
import shutil

from jarvis.packages.api import Package, validate_package
from jarvis.packages.registry import (
    is_installed,
    get_package,
    register_package,
    unregister_package,
    list_packages,
)

from jarvis.packages.manifest import (
    create_manifest,
    load_manifest,
)

PACKAGE_DIR = Path.home() / ".jarvis" / "packages"


class PackageManager:

    def __init__(self):
        PACKAGE_DIR.mkdir(
            parents=True,
            exist_ok=True,
        )

    def install(self, package: Package):

        errors = validate_package(package)

        if errors:
            return False, "; ".join(errors)

        if is_installed(package.name):
            return (
                False,
                f"Package '{package.name}' is already installed.",
            )

        package_path = PACKAGE_DIR / package.name

        package_path.mkdir(
            parents=True,
            exist_ok=False,
        )

        create_manifest(package)

        register_package(
            name=package.name,
            version=package.version,
            dependencies=package.dependencies,
            metadata=package.metadata,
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

        package_path = PACKAGE_DIR / name

        if package_path.exists():
            shutil.rmtree(package_path)

        unregister_package(name)

        return (
            True,
            f"Package '{name}' uninstalled.",
        )

    def info(self, name: str):

        return load_manifest(name)
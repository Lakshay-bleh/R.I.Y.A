import subprocess

from jarvis.packages.environments import (
    environment_exists,
    get_python,
)
from jarvis.packages.registry import (
    get_package,
    is_installed,
)


def _valid_name(name):
    if not isinstance(name, str):
        return False

    name = name.strip()

    if not name:
        return False

    if any(
        character in name
        for character in (
            "/",
            "\\",
            " ",
            "\t",
            "\n",
            ":",
        )
    ):
        return False

    return True


def _get_entry_points(package):
    if not isinstance(package, dict):
        return {}

    entry_points = package.get(
        "entry_points",
        {},
    )

    if not isinstance(entry_points, dict):
        return {}

    return entry_points


def register_entry_point(
    package_name,
    name,
    command,
):
    if not _valid_name(package_name):
        return (
            False,
            "Invalid package name.",
        )

    if not _valid_name(name):
        return (
            False,
            "Invalid entry point name.",
        )

    if not isinstance(command, str):
        return (
            False,
            "Entry point command must be a string.",
        )

    command = command.strip()

    if not command:
        return (
            False,
            "Entry point command cannot be empty.",
        )

    package = get_package(package_name)

    if package is None:
        return (
            False,
            f"Package '{package_name}' is not installed.",
        )

    entry_points = _get_entry_points(package)

    if name in entry_points:
        return (
            False,
            f"Entry point '{name}' already exists.",
        )

    entry_points[name] = {
        "command": command,
    }

    package["entry_points"] = entry_points

    from jarvis.packages.registry import (
        register_package,
    )

    register_package(
        name=package_name,
        version=package.get(
            "version",
            "",
        ),
        description=package.get(
            "description",
            "",
        ),
        dependencies=package.get(
            "dependencies",
            [],
        ),
        metadata=package.get(
            "metadata",
            {},
        ),
        entry_points=entry_points,
    )

    return (
        True,
        f"Entry point '{name}' registered.",
    )


def unregister_entry_point(
    package_name,
    name,
):
    package = get_package(package_name)

    if package is None:
        return (
            False,
            f"Package '{package_name}' is not installed.",
        )

    entry_points = _get_entry_points(package)

    if name not in entry_points:
        return (
            False,
            f"Entry point '{name}' does not exist.",
        )

    del entry_points[name]

    from jarvis.packages.registry import (
        register_package,
    )

    register_package(
        name=package_name,
        version=package.get(
            "version",
            "",
        ),
        description=package.get(
            "description",
            "",
        ),
        dependencies=package.get(
            "dependencies",
            [],
        ),
        metadata=package.get(
            "metadata",
            {},
        ),
        entry_points=entry_points,
    )

    return (
        True,
        f"Entry point '{name}' removed.",
    )


def entry_point_exists(
    package_name,
    name,
):
    package = get_package(package_name)

    if package is None:
        return False

    entry_points = _get_entry_points(package)

    return name in entry_points


def get_entry_point(
    package_name,
    name,
):
    package = get_package(package_name)

    if package is None:
        return None

    entry_points = _get_entry_points(package)

    return entry_points.get(name)


def list_entry_points(package_name):
    package = get_package(package_name)

    if package is None:
        return None

    entry_points = _get_entry_points(package)

    return entry_points.copy()


def resolve_entry_point(
    package_name,
    name,
):
    entry_point = get_entry_point(
        package_name,
        name,
    )

    if entry_point is None:
        return None

    if isinstance(entry_point, dict):
        return entry_point.get("command")

    if isinstance(entry_point, str):
        return entry_point

    return None


def run_entry_point(
    package_name,
    name,
    args=None,
    timeout=120,
):
    if not is_installed(package_name):
        return (
            False,
            f"Package '{package_name}' is not installed.",
        )

    if not environment_exists(package_name):
        return (
            False,
            f"Environment '{package_name}' does not exist.",
        )

    command = resolve_entry_point(
        package_name,
        name,
    )

    if command is None:
        return (
            False,
            f"Entry point '{name}' does not exist.",
        )

    python = get_python(package_name)

    if not python.exists():
        return (
            False,
            f"Environment '{package_name}' is missing its Python executable.",
        )

    if args is None:
        args = []

    if not isinstance(args, (list, tuple)):
        return (
            False,
            "Entry point arguments must be a list.",
        )

    command_parts = command.split()

    try:
        result = subprocess.run(
            [
                str(python),
                "-m",
                *command_parts,
                *list(args),
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    except subprocess.TimeoutExpired:
        return (
            False,
            "Entry point execution timed out.",
        )

    except OSError as error:
        return (
            False,
            f"Could not execute entry point: {error}",
        )

    output = (
        result.stdout.strip()
        or result.stderr.strip()
    )

    if result.returncode != 0:
        return (
            False,
            output or "Entry point failed.",
        )

    return True, output
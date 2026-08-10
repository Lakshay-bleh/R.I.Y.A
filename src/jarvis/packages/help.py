from jarvis.packages.api import Package


PACKAGE_HELP = {
    "install": {
        "description": (
            "Install a package into the JARVIS package environment."
        ),
        "usage": (
            "install(package, check_dependencies=False)"
        ),
        "examples": [
            "manager.install(package)",
            "manager.install(package, check_dependencies=True)",
        ],
    },

    "uninstall": {
        "description": (
            "Uninstall an installed JARVIS package."
        ),
        "usage": "uninstall(name)",
        "examples": [
            'manager.uninstall("my-package")',
        ],
    },

    "info": {
        "description": (
            "Return information about an installed package."
        ),
        "usage": "info(name)",
        "examples": [
            'manager.info("my-package")',
        ],
    },

    "list": {
        "description": (
            "List all installed packages."
        ),
        "usage": "list()",
        "examples": [
            "manager.list()",
        ],
    },
}


def get_package_help(command=None):
    if command is None:
        return PACKAGE_HELP.copy()

    if not isinstance(command, str):
        return None

    return PACKAGE_HELP.get(command.strip())


def package_help_exists(command):
    if not isinstance(command, str):
        return False

    return command.strip() in PACKAGE_HELP


def format_package_help(command=None):
    if command is None:
        lines = [
            "JARVIS Package Manager",
            "",
            "Available commands:",
        ]

        for name, data in PACKAGE_HELP.items():
            lines.append(
                f"  {name:<12} "
                f"{data['description']}"
            )

        return "\n".join(lines)

    data = get_package_help(command)

    if data is None:
        return (
            f"No help available for "
            f"'{command}'."
        )

    lines = [
        f"Command: {command}",
        "",
        f"Description: {data['description']}",
        f"Usage: {data['usage']}",
        "",
        "Examples:",
    ]

    for example in data["examples"]:
        lines.append(f"  {example}")

    return "\n".join(lines)


def package_manager_help():
    return format_package_help()
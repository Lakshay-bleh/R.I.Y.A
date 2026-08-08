# DEPENEDENCY CHECKER
 
from jarvis.plugins.registry import is_installed


def check_dependencies(plugin) -> tuple[bool, list[str]]:
    missing = []

    for dependency in plugin.dependencies:

        if not is_installed(dependency):
            missing.append(dependency)

    return len(missing) == 0, missing
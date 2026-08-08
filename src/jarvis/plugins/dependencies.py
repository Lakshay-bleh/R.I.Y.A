# DEPENDENCY CHECKER

from jarvis.plugins.registry import is_installed, install


def check_dependencies(plugin) -> tuple[bool, list[str]]:
    missing = []

    for dependency in plugin.dependencies:
        if not is_installed(dependency):
            missing.append(dependency)

    return len(missing) == 0, missing

def find_dependents(name: str, available_plugins) -> list[str]:
    dependents = []

    for plugin_name, plugin_class in available_plugins.items():
        if plugin_name == name:
            continue

        if not is_installed(plugin_name):
            continue

        plugin = plugin_class()

        if name in plugin.dependencies:
            dependents.append(plugin_name)

    return dependents

def install_dependencies(
    plugin,
    available_plugins,
    installing=None,
    installed=None,
):
    if installing is None:
        installing = set()

    if installed is None:
        installed = []

    name = plugin.name

    if name in installing:
        raise RuntimeError(
            f"Circular dependency detected involving '{name}'."
        )

    installing.add(name)

    for dependency in plugin.dependencies:

        if is_installed(dependency):
            continue

        dependency_class = available_plugins.get(dependency)

        if dependency_class is None:
            installing.remove(name)
            return False, installed

        dependency_plugin = dependency_class()

        success, installed = install_dependencies(
            dependency_plugin,
            available_plugins,
            installing,
            installed,
        )

        if not success:
            installing.remove(name)
            return False, installed

        success, _ = install(dependency)

        if not success:
            installing.remove(name)
            return False, installed

        installed.append(dependency)

    installing.remove(name)

    return True, installed
from jarvis.plugins.registry import is_installed


def check_dependencies(plugin) -> tuple[bool, list[str]]:

    missing = []

    for dependency in plugin.dependencies:

        if not is_installed(dependency):
            missing.append(dependency)

    return len(missing) == 0, missing


def find_dependents(name, available_plugins):

    dependents = []

    for plugin_name, plugin_class in available_plugins.items():

        plugin = plugin_class()

        if name in plugin.dependencies:
            dependents.append(plugin_name)

    return dependents
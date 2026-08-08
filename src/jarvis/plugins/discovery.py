import importlib
import inspect
import pkgutil

from jarvis.plugins.api import Plugin


def discover_plugins(package_name: str):
    plugins = []

    package = importlib.import_module(package_name)

    for module_info in pkgutil.walk_packages(
        package.__path__,
        package.__name__ + "."
    ):
        module = importlib.import_module(module_info.name)

        for _, obj in inspect.getmembers(module, inspect.isclass):

            if (
                issubclass(obj, Plugin)
                and obj is not Plugin
                and not inspect.isabstract(obj)
            ):
                plugins.append(obj)

    return plugins
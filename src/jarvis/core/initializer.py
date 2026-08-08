# Intialize JARVIS before starting
from jarvis.core.config import initialize_config
from jarvis.core.environment import initialize_environment
from jarvis.core.history_store import initialize_storage
from jarvis.plugins.loader import PluginLoader
# from jarvis.core.autocomplete import initialize_autocomplete

plugin_loader = None

def initialize():
    """
    Initialize all JARVIS core services.
    """

    global plugin_loader

    initialize_config()
    initialize_storage()
    initialize_environment()

    plugin_loader = PluginLoader()

    plugin_loader.load(
        "jarvis.plugins.examples.calculator.plugin",
        "CalculatorPlugin"
    )

    plugin_loader.load(
        "jarvis.plugins.examples.system_info.plugin",
        "SystemInfoPlugin"
    )

    plugin_loader.load(
        "jarvis.plugins.examples.random.plugin",
        "RandomPlugin"
    )
# Intialize JARVIS before starting
from jarvis.core.config import initialize_config
from jarvis.core.environment import initialize_environment
from jarvis.core.history_store import initialize_storage


def initialize():
    """
    Initialize all JARVIS core services.
    """

    initialize_config()
    initialize_storage()
    initialize_environment()
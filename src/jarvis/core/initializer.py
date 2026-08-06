# Intialize JARVIS before starting
from jarvis.core.config import initialize_config
from jarvis.core.environment import initialize_environment
from jarvis.core.history_store import initialize_storage
# from jarvis.core.autocomplete import initialize_autocomplete

def initialize():
    """
    Initialize all JARVIS core services.
    """

    initialize_config()
    initialize_storage()
    initialize_environment()
    # initialize_autocomplete()
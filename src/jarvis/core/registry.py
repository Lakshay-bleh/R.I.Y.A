from jarvis.commands.hello import hello
from jarvis.commands.help import help_menu
from jarvis.commands.clear import clear_terminal
from jarvis.commands.exit import exit_jarvis
from jarvis.commands.version import get_version

commands = {
    "hello": hello,
    "help": help_menu,
    "clear": clear_terminal,
    "version": get_version,
    "exit": exit_jarvis,
}
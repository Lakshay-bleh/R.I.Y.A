from jarvis.commands.hello import hello
from jarvis.commands.help import help_menu
from jarvis.commands.clear import clear_terminal
from jarvis.commands.exit import exit_jarvis

commands = {
    "hello": hello,
    "help": help_menu,
    "clear": clear_terminal,
    "exit": exit_jarvis,
}
from jarvis.commands.touch import touch
from jarvis.commands.mkdir import mkdir
from jarvis.commands.cd import cd
from jarvis.commands.ls import ls
from jarvis.commands.pwd import get_curr_dir
from jarvis.commands.speak import speak
from jarvis.commands.date import show_date
from jarvis.commands.hello import hello
from jarvis.commands.help import help_menu
from jarvis.commands.clear import clear_terminal
from jarvis.commands.exit import exit_jarvis
from jarvis.commands.history import show_history
from jarvis.commands.time import show_time
from jarvis.commands.version import get_version

commands = {
    "hello": hello,
    "help": help_menu,
    "clear": clear_terminal,
    "version": get_version,
    "speak" : speak,
    "time" : show_time,
    "date" : show_date,
    "history" : show_history,
    "pwd" : get_curr_dir,
    "cd" : cd,
    "ls" : ls,
    "mkdir" : mkdir,
    "touch": touch,
    "exit": exit_jarvis,
}

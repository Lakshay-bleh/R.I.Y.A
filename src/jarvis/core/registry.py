from jarvis.commands.files.write import write
from jarvis.commands.files.read import read
from jarvis.commands.files.append import append
from jarvis.commands.files.cd import cd
from jarvis.commands.files.pwd import get_curr_dir
from jarvis.commands.files.ls import ls
from jarvis.commands.files.mkdir import mkdir
from jarvis.commands.files.touch import touch
from jarvis.commands.files.cat import cat
from jarvis.commands.files.rm import rm
from jarvis.commands.files.rmdir import rmdir
from jarvis.commands.files.cp import cp
from jarvis.commands.files.mv import mv
from jarvis.commands.files.find import find
from jarvis.commands.files.tree import tree

from jarvis.commands.speak import speak
from jarvis.commands.date import show_date
from jarvis.commands.hello import hello
from jarvis.commands.help import help_menu
from jarvis.commands.clear import clear_terminal
from jarvis.commands.exit import exit_jarvis
from jarvis.commands.history import show_history
from jarvis.commands.time import show_time
from jarvis.commands.version import get_version
from jarvis.commands.note import note_command

from jarvis.commands.config import config_command
from jarvis.commands.env import environment_commands
from jarvis.commands.var import var_command

commands = {
    "hello": hello,
    "help": help_menu,
    "clear": clear_terminal,
    "version": get_version,
    "history": show_history,
    "time": show_time,
    "date": show_date,
    "speak": speak,

    # File System
    "pwd": get_curr_dir,
    "cd": cd,
    "ls": ls,
    "mkdir": mkdir,
    "touch": touch,
    "cat": cat,
    "rm": rm,
    "rmdir": rmdir,
    "cp": cp,
    "mv": mv,
    "find": find,
    "tree": tree,

    "write": write,
    "read": read,
    "append": append,

    "config": config_command,
    "env": environment_commands, 
    "var": var_command,

    "note": note_command,

    "exit": exit_jarvis,
}


# Description and usage for commands registered at runtime by plugins.
#
# commands{} only maps a name to its handler, so a plugin's description and
# usage used to be thrown away and `help` could not see plugin commands at
# all. PluginContext fills this in as it registers them.
#
#   name -> {"description": str, "usage": str, "plugin": str}
command_info = {}

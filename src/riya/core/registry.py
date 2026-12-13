from riya.commands.files.write import write
from riya.commands.files.read import read
from riya.commands.files.append import append
from riya.commands.files.cd import cd
from riya.commands.files.pwd import get_curr_dir
from riya.commands.files.ls import ls
from riya.commands.files.mkdir import mkdir
from riya.commands.files.touch import touch
from riya.commands.files.cat import cat
from riya.commands.files.rm import rm
from riya.commands.files.rmdir import rmdir
from riya.commands.files.cp import cp
from riya.commands.files.mv import mv
from riya.commands.files.find import find
from riya.commands.files.tree import tree

from riya.cli_ext import shell_command
from riya.commands.speak import speak
from riya.commands.date import show_date
from riya.commands.hello import hello
from riya.commands.help import help_menu
from riya.commands.clear import clear_terminal
from riya.commands.exit import exit_riya
from riya.commands.history import show_history
from riya.commands.time import show_time
from riya.commands.version import get_version
from riya.commands.note import note_command
from riya.commands.workspace import workspace_command
from riya.commands.memory import memory_command

from riya.commands.config import config_command
from riya.commands.env import environment_commands
from riya.commands.var import var_command

from riya.commands.chat import chat_command
from riya.commands.model import model_command
from riya.commands.ai import ai_command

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

    "memory": memory_command,

    "workspace": workspace_command,

    "model": model_command,
    "ai": ai_command,

    "exit": exit_riya,

    "chat" : chat_command,

    "do": shell_command("do"),
    "voice": shell_command("voice"),
    "connect": shell_command("connect"),
    "daemon": shell_command("daemon"),
    "autostart": shell_command("autostart"),
    "schedule": shell_command("schedule"),
    "brain": shell_command("brain"),
    "audit": shell_command("audit"),
    "setup": shell_command("setup"),
    "models": shell_command("models"),
    "index": shell_command("index"),
    "ask": shell_command("ask"),
    "skill": shell_command("skill"),
    "tools": shell_command("tools"),
    "secrets": shell_command("secrets"),
    "approvals": shell_command("approvals"),
    "changes": shell_command("changes"),
    "auto": shell_command("auto"),
    "devices": shell_command("devices"),
    "mcp": shell_command("mcp"),
    "ui": shell_command("ui"),
    "phone": shell_command("phone"),
    "reach": shell_command("reach"),
    "vault": shell_command("vault"),
    "wake": shell_command("wake"),
    "popup": shell_command("popup"),
}


# Description and usage for commands registered at runtime by plugins.
#
# commands{} only maps a name to its handler, so a plugin's description and
# usage used to be thrown away and `help` could not see plugin commands at
# all. PluginContext fills this in as it registers them.
#
#   name -> {"description": str, "usage": str, "plugin": str}
command_info = {}

#GENERATES THE PROMPT STRING
from pathlib import Path
from jarvis.core.config import get_config

# Shell name
def shell_name():
    return get_config("prompt")

# Current working dir
def curr_work_dir():
    return str(Path.cwd())

# Git Branch
def git_branch():
    return 

# Last command status
def last_status():
    return 

# AI mode
def ai_mode():
    return

def build_prompt():
    shell = shell_name()
    cwd = curr_work_dir()
    # git = git_branch()
    # status = last_status()

    # return f"{status} {shell} {cwd} {git} > "
    return f"{shell} {cwd} > "
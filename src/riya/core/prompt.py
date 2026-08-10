# GENERATES THE PROMPT STRING

from pathlib import Path

from riya.core.config import get_config
from riya.workspace.registry import get_current_name as get_current


# Shell name

def shell_name():
    return get_config("prompt")


# Current working dir

def curr_work_dir():
    return str(Path.cwd())


# Workspace

def workspace_name():
    return get_current()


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
    workspace = workspace_name()

    if workspace:
        workspace_text = f" [{workspace}]"
    else:
        workspace_text = ""

    return f"{shell} {cwd}{workspace_text} > "
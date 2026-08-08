import subprocess


def run_git(args):
    """Run a Git command."""

    try:
        result = subprocess.run(
            ["git", *args],
            capture_output=True,
            text=True,
        )

    except FileNotFoundError:
        return False, "Git is not installed."

    except Exception as e:
        return False, f"Git error: {e}"

    output = result.stdout.strip()
    error = result.stderr.strip()

    if result.returncode != 0:
        return False, error or output or "Git command failed."

    return True, output


# ============================================================
# Repository
# ============================================================

def init():
    return run_git(["init"])


def clone(url, destination=None):
    args = ["clone", url]

    if destination:
        args.append(destination)

    return run_git(args)


# ============================================================
# Status / Information
# ============================================================

def status():
    return run_git(["status"])


def status_short():
    return run_git(["status", "--short"])


def log():
    return run_git([
        "log",
        "--oneline",
        "--decorate",
        "-10",
    ])


def log_all():
    return run_git([
        "log",
        "--oneline",
        "--decorate",
        "--all",
        "--graph",
    ])


def show():
    return run_git(["show"])


def diff():
    return run_git(["diff"])


def diff_cached():
    return run_git(["diff", "--cached"])


def remote():
    return run_git(["remote", "-v"])


# ============================================================
# Branches
# ============================================================

def branch():
    return run_git(["branch"])


def branch_all():
    return run_git(["branch", "-a"])


def create_branch(name):
    return run_git(["branch", name])


def delete_branch(name):
    return run_git(["branch", "-d", name])


def checkout(branch_name):
    return run_git(["checkout", branch_name])


def switch(branch_name):
    return run_git(["switch", branch_name])


def create_switch(branch_name):
    return run_git(["switch", "-c", branch_name])


# ============================================================
# Staging
# ============================================================

def add(files):
    return run_git(["add", *files])


def add_all():
    return run_git(["add", "."])


def restore(files):
    return run_git(["restore", *files])


def restore_staged(files):
    return run_git([
        "restore",
        "--staged",
        *files,
    ])


# ============================================================
# Commits
# ============================================================

def commit(message):
    return run_git([
        "commit",
        "-m",
        message,
    ])


def commit_amend(message=None):
    args = ["commit", "--amend"]

    if message:
        args.extend(["-m", message])

    return run_git(args)


# ============================================================
# Remote
# ============================================================

def fetch():
    return run_git(["fetch"])


def pull():
    return run_git(["pull"])


def push():
    return run_git(["push"])


def push_set_upstream(branch_name):
    return run_git([
        "push",
        "-u",
        "origin",
        branch_name,
    ])


# ============================================================
# Merge / Rebase
# ============================================================

def merge(branch_name):
    return run_git(["merge", branch_name])


def rebase(branch_name):
    return run_git(["rebase", branch_name])


def rebase_abort():
    return run_git(["rebase", "--abort"])


def merge_abort():
    return run_git(["merge", "--abort"])


# ============================================================
# Stash
# ============================================================

def stash():
    return run_git(["stash"])


def stash_pop():
    return run_git(["stash", "pop"])


def stash_list():
    return run_git(["stash", "list"])


def stash_drop():
    return run_git(["stash", "drop"])


# ============================================================
# Tags
# ============================================================

def tag():
    return run_git(["tag"])


def create_tag(name):
    return run_git(["tag", name])


def delete_tag(name):
    return run_git(["tag", "-d", name])


# ============================================================
# Configuration
# ============================================================

def config_list():
    return run_git(["config", "--list"])


# ============================================================
# Reset
# ============================================================

def reset(files):
    return run_git(["reset", *files])


def reset_hard():
    return run_git(["reset", "--hard"])


# ============================================================
# Clean
# ============================================================

def clean_preview():
    return run_git(["clean", "-n"])


# ============================================================
# Reflog
# ============================================================

def reflog():
    return run_git(["reflog"])
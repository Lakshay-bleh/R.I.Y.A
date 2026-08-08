import os
import signal
import subprocess


def run_command(args):
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
        )

        output = result.stdout.strip()
        error = result.stderr.strip()

        if result.returncode != 0:
            return False, error or output or "Command failed."

        return True, output

    except FileNotFoundError:
        return False, f"Command not found: {args[0]}"

    except Exception as e:
        return False, str(e)


def list_processes():
    return run_command([
        "ps",
        "-eo",
        "pid,ppid,%cpu,%mem,stat,comm",
        "--sort=-%cpu",
    ])


def find_process(name):
    return run_command([
        "pgrep",
        "-a",
        "-f",
        name,
    ])


def process_info(pid):
    return run_command([
        "ps",
        "-p",
        str(pid),
        "-o",
        "pid,ppid,user,%cpu,%mem,stat,start,etime,cmd",
    ])


def kill_process(pid, force=False):
    try:
        pid = int(pid)

        if pid <= 1:
            return False, "Refusing to terminate this PID."

        sig = signal.SIGKILL if force else signal.SIGTERM

        os.kill(pid, sig)

        return True, (
            f"Process {pid} terminated."
            if not force
            else f"Process {pid} force killed."
        )

    except ProcessLookupError:
        return False, f"Process {pid} does not exist."

    except PermissionError:
        return False, f"Permission denied for process {pid}."

    except ValueError:
        return False, "PID must be a number."

    except Exception as e:
        return False, f"Process error: {e}"


def process_tree(pid):
    return run_command([
        "pstree",
        "-p",
        str(pid),
    ])


def current_process():
    return run_command([
        "ps",
        "-p",
        str(os.getpid()),
        "-o",
        "pid,ppid,%cpu,%mem,stat,cmd",
    ])
import subprocess


def run_docker(args, timeout=30):
    try:
        result = subprocess.run(
            ["docker", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
        )

        output = result.stdout.strip()
        error = result.stderr.strip()

        if result.returncode != 0:
            return False, error or output or "Docker command failed."

        return True, output

    except FileNotFoundError:
        return False, "Docker is not installed."

    except subprocess.TimeoutExpired:
        return False, "Docker command timed out."

    except Exception as e:
        return False, f"Docker error: {e}"


def status():
    return run_docker(["info"])


def containers(all_containers=False):
    args = ["ps"]

    if all_containers:
        args.append("-a")

    return run_docker(args)


def images():
    return run_docker(["images"])


def run_container(image, name=None, command=None):
    args = ["run", "-d"]

    if name:
        args.extend(["--name", name])

    args.append(image)

    if command:
        args.extend(command)

    return run_docker(args)


def start(container):
    return run_docker(["start", container])


def stop(container):
    return run_docker(["stop", container])


def restart(container):
    return run_docker(["restart", container])


def remove(container, force=False):
    args = ["rm"]

    if force:
        args.append("-f")

    args.append(container)

    return run_docker(args)


def logs(container, follow=False):
    args = ["logs"]

    if follow:
        args.append("-f")

    args.append(container)

    return run_docker(args, timeout=60)


def execute(container, command):
    return run_docker(
        ["exec", container, *command],
        timeout=60,
    )


def pull(image):
    return run_docker(
        ["pull", image],
        timeout=120,
    )


def inspect(container):
    return run_docker(["inspect", container])


def docker_version():
    return run_docker(["version"])
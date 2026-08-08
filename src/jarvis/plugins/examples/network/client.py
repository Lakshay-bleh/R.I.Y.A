import socket
import subprocess
import urllib.request


def run_command(args):
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=10,
        )

        output = result.stdout.strip()
        error = result.stderr.strip()

        if result.returncode != 0:
            return False, error or output or "Command failed."

        return True, output

    except FileNotFoundError:
        return False, f"Command not found: {args[0]}"

    except subprocess.TimeoutExpired:
        return False, "Command timed out."

    except Exception as e:
        return False, f"Network error: {e}"


# ============================================================
# Ping
# ============================================================

def ping(host):
    return run_command([
        "ping",
        "-c",
        "4",
        host,
    ])


# ============================================================
# Local IP
# ============================================================

def local_ip():
    try:
        hostname = socket.gethostname()

        ip = socket.gethostbyname(hostname)

        return True, f"Local IP: {ip}"

    except Exception as e:
        return False, f"Could not determine local IP: {e}"


# ============================================================
# Public IP
# ============================================================

def public_ip():
    try:
        with urllib.request.urlopen(
            "https://api.ipify.org",
            timeout=5,
        ) as response:

            ip = response.read().decode().strip()

        return True, f"Public IP: {ip}"

    except Exception as e:
        return False, f"Could not determine public IP: {e}"


# ============================================================
# DNS
# ============================================================

def dns_lookup(domain):
    try:
        hostname, aliases, addresses = socket.gethostbyname_ex(
            domain
        )

        output = [
            f"Hostname: {hostname}",
        ]

        if aliases:
            output.append(
                f"Aliases: {', '.join(aliases)}"
            )

        output.append("Addresses:")

        for address in addresses:
            output.append(
                f"  {address}"
            )

        return True, "\n".join(output)

    except socket.gaierror:
        return False, f"Could not resolve: {domain}"

    except Exception as e:
        return False, f"DNS error: {e}"


# ============================================================
# Network Information
# ============================================================

def network_info():
    return run_command([
        "ip",
        "addr",
    ])


# ============================================================
# Routes
# ============================================================

def routes():
    return run_command([
        "ip",
        "route",
    ])


# ============================================================
# Listening Ports
# ============================================================

def listening_ports():
    return run_command([
        "ss",
        "-tulpn",
    ])


# ============================================================
# Hostname
# ============================================================

def hostname():
    try:
        return True, socket.gethostname()

    except Exception as e:
        return False, f"Could not get hostname: {e}"
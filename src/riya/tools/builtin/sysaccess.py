"""system.* tools: kernel, processes, services, packages, disks, firewall, power, users, and commands as root.

Linux first. Reads run at once; anything that changes the machine is MODERATE or DANGEROUS, so the
SafetyPolicy asks first. Root commands go through `sudo -n` (never a prompt, never a hang): when sudo
wants a password the answer says so in plain words and names the one-time fix.
Everything runs as an argument list, never through a shell, and names are checked before they are used.
"""

from __future__ import annotations

import getpass
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from riya.osctl.base import OSControlError
from riya.tools.definition import Tool
from riya.tools.never_allowed import blocked_reason

MAX_OUTPUT = 20000
FIX_SUDO = "RIYA needs passwordless sudo for this. Run 'riya-full-access' once (it asks for your password one time), then ask again."
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.@:+=~\-]*$")
WHEN = re.compile(r"^[\w :\-+.]{1,40}$")


class SystemAccessError(OSControlError):
    """A plain-words refusal or failure."""


def _name(value, what="name") -> str:
    value = str(value or "").strip()

    if not NAME.match(value) or len(value) > 200:
        raise SystemAccessError(f"'{value}' is not a valid {what}.")

    return value


def _path(value, what="path") -> str:
    value = str(value or "").strip()

    if not value.startswith("/") or "\n" in value or "\0" in value:
        raise SystemAccessError(f"The {what} must be a full path starting with /.")

    return value


def _device(value) -> str:
    value = _path(value, "device")

    if not re.fullmatch(r"/dev/[A-Za-z0-9_./\-]+", value) or ".." in value:
        raise SystemAccessError(f"'{value}' is not a device path.")

    return value


def _when(value) -> str:
    if not WHEN.match(str(value)):
        raise SystemAccessError("That time value is not valid; use something like '1 hour ago'.")

    return str(value)


def _cap(text: str, limit: int = MAX_OUTPUT) -> tuple[str, bool]:
    return (text[-limit:], True) if len(text) > limit else (text, False)


class Runner:
    """Runs commands. Tests replace this with a fake so nothing real (and nothing as root) runs in CI."""

    def which(self, name: str) -> str | None:
        return shutil.which(name) or shutil.which(name, path="/usr/sbin:/sbin:/usr/local/sbin:/usr/bin")

    def euid(self) -> int:
        return os.geteuid() if hasattr(os, "geteuid") else 1

    def run(self, argv: list[str], timeout: int = 30, root: bool = False, stdin: str | None = None) -> dict:
        argv = [str(a) for a in argv]
        shown = argv[0]

        if root and self.euid() != 0:
            if not self.which("sudo"):
                raise SystemAccessError("sudo is not installed here, so RIYA cannot run this as root.")

            argv = ["sudo", "-n", *argv]

        try:
            done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace",
                                  input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL)

        except FileNotFoundError as error:
            raise SystemAccessError(f"{shown} is not installed here.") from error

        except subprocess.TimeoutExpired as error:
            raise SystemAccessError(f"Timed out after {timeout} seconds: {shown}") from error

        err = done.stderr or ""

        if root and done.returncode != 0 and re.search(r"a password is required|a terminal is required|no tty present|not in the sudoers", err):
            raise SystemAccessError(FIX_SUDO)

        out, cut_out = _cap(done.stdout or "")
        err, cut_err = _cap(err)

        return {"exit_code": done.returncode, "stdout": out, "stderr": err, "truncated": cut_out or cut_err}


class SystemTools:
    def __init__(self, runner: Runner | None = None, system: str | None = None, root_dir: str = "/"):
        self.r = runner or Runner()
        self.system = system or platform.system()
        self.root_dir = root_dir

    # -- plumbing ---------------------------------------------------------

    def need_linux(self, what: str):
        if self.system != "Linux":
            raise SystemAccessError(f"{what} is not available on this system ({self.system}).")

    def need(self, binary: str, install: str = ""):
        if not self.r.which(binary):
            raise SystemAccessError(f"{binary} is not installed here." + (f" Install it with: {install}" if install else ""))

    def sh(self, argv, root=False, timeout=30, ok=(0,)) -> str:
        """Run and return stdout; a failure becomes a plain error with the command's own message."""

        res = self.r.run(list(argv), timeout=timeout, root=root)

        if res["exit_code"] not in ok:
            message = (res["stderr"] or res["stdout"]).strip().splitlines()
            raise SystemAccessError(f"{argv[0]} failed: {message[-1] if message else 'exit ' + str(res['exit_code'])}")

        return res["stdout"]

    def try_sh(self, argv, root=False, timeout=30) -> str:
        try:
            res = self.r.run(list(argv), timeout=timeout, root=root)

            return res["stdout"] if res["exit_code"] == 0 else ""

        except SystemAccessError:
            return ""

    def read_file(self, path: str) -> str:
        try:
            return Path(path).read_text()

        except OSError:
            return self.try_sh(["cat", path], root=True)

    # -- root + access ----------------------------------------------------

    def root_run(self, command: str, timeout: int = 60, shell: bool = False) -> dict:
        self.need_linux("Running as root")
        command = (command or "").strip()

        if not command:
            raise SystemAccessError("Say which command to run.")

        reason = blocked_reason(command)

        if reason:
            raise SystemAccessError(f"Refused: {reason} is never allowed.")

        argv = ["bash", "-c", command] if shell else shlex.split(command)
        res = self.r.run(argv, timeout=max(1, min(int(timeout), 600)), root=True)

        return {"exit_code": res["exit_code"], "stdout": res["stdout"], "stderr": res["stderr"], "truncated": res["truncated"]}

    @staticmethod
    def group_exists(name: str) -> bool:
        try:
            import grp

            grp.getgrnam(name)

            return True

        except (ImportError, KeyError):
            return False

    def access_check(self) -> dict:
        if self.system != "Linux":
            return {"system": self.system, "items": {}, "summary": f"Full access checks are for Linux; this is {self.system}."}

        items = {}
        run_all = "Run 'riya-full-access' once."

        def add(key, ok, fix=""):
            items[key] = {"ok": bool(ok), **({} if ok else {"fix": fix})}

        try:
            sudo = self.r.euid() == 0 or self.r.run(["true"], timeout=10, root=True)["exit_code"] == 0
        except SystemAccessError:
            sudo = False

        rules = Path("/etc/polkit-1/rules.d")
        add("sudo_without_password", sudo, run_all)
        add("polkit_rule", rules.is_dir() and any(rules.glob("*riya*")), run_all)

        want = ["dialout", "input", "kvm", "bluetooth", "scanner", "lp", "plugdev", "video", "audio", "render"]
        have = set(self.try_sh(["id", "-nG"]).split())
        missing = sorted(g for g in want if self.group_exists(g) and g not in have)
        add("groups", not missing, f"Missing groups: {', '.join(missing)}. {run_all} Then log out and in.")
        add("dmesg_readable", bool(self.r.which("dmesg")) and self.r.run(["dmesg"], timeout=10)["exit_code"] == 0, "Allow kernel log reading. " + run_all)
        add("atspi", bool(self.r.which("busctl")) and "org.a11y.Bus" in self.try_sh(["busctl", "--user", "list", "--no-pager"]), "Turn on accessibility: gsettings set org.gnome.desktop.interface toolkit-accessibility true")
        add("screen_portal", "org.freedesktop.portal.Desktop" in self.try_sh(["busctl", "--user", "list", "--no-pager"]), "Install xdg-desktop-portal for your desktop (the screen picker).")
        add("input_device", os.access("/dev/uinput", os.W_OK) or "input" in have, "Add yourself to the input group. " + run_all)
        bad = [k for k, v in items.items() if not v["ok"]]

        return {"system": "Linux", "user": getpass.getuser(), "items": items,
                "summary": "RIYA has full access on this computer." if not bad else "Missing: " + ", ".join(k.replace("_", " ") for k in bad) + ". " + run_all}

    # -- kernel -----------------------------------------------------------

    def modules(self, filter: str = "") -> dict:
        self.need_linux("Kernel modules")
        rows = []

        for line in self.sh(["lsmod"]).splitlines()[1:]:
            parts = line.split()

            if len(parts) >= 3 and filter.lower() in parts[0].lower():
                rows.append({"name": parts[0], "size": int(parts[1]), "used_by": int(parts[2]), "users": parts[3].split(",") if len(parts) > 3 else []})

        return {"count": len(rows), "modules": rows[:200], "summary": f"{len(rows)} kernel modules loaded" + (f" matching {filter}" if filter else "") + "."}

    def module_info(self, name: str) -> dict:
        self.need_linux("Kernel modules")
        name = _name(name, "module name")
        info = {}

        for line in self.sh(["modinfo", name]).splitlines():
            key, _, value = line.partition(":")
            info.setdefault(key.strip(), value.strip())

        loaded = any(m["name"] == name.replace("-", "_") for m in self.modules()["modules"])

        return {"name": name, "loaded": loaded, "info": {k: info[k] for k in ("filename", "description", "version", "license", "depends") if k in info},
                "summary": f"{name} is {'loaded' if loaded else 'not loaded'}: {info.get('description', 'no description')}."}

    def module_load(self, name: str) -> dict:
        self.need_linux("Kernel modules")
        self.sh(["modprobe", _name(name, "module name")], root=True)

        return {"loaded": name, "message": f"Loaded kernel module {name}."}

    def module_unload(self, name: str) -> dict:
        self.need_linux("Kernel modules")
        self.sh(["modprobe", "-r", _name(name, "module name")], root=True)

        return {"unloaded": name, "message": f"Unloaded kernel module {name}."}

    def sysctl_get(self, key: str = "") -> dict:
        self.need_linux("sysctl")

        if key:
            key = _name(key, "sysctl key")
            value = self.sh(["sysctl", "-n", key]).strip()

            return {"key": key, "value": value, "summary": f"{key} = {value}"}

        rows = self.sh(["sysctl", "-a"]).splitlines()

        return {"count": len(rows), "sample": rows[:60], "summary": f"{len(rows)} kernel settings. Ask for one by name, like vm.swappiness."}

    @staticmethod
    def _sysctl_pair(key, value):
        key = _name(key, "sysctl key")
        value = str(value).strip()

        if not re.fullmatch(r"[\w .,:/+\-]{1,200}", value):
            raise SystemAccessError("That sysctl value has characters that are not allowed.")

        return key, value

    def sysctl_set(self, key: str, value: str) -> dict:
        self.need_linux("sysctl")
        key, value = self._sysctl_pair(key, value)
        self.sh(["sysctl", "-w", f"{key}={value}"], root=True)
        now = self.sh(["sysctl", "-n", key]).strip()

        return {"key": key, "value": now, "message": f"{key} is now {now} (until the next reboot)."}

    def sysctl_persist(self, key: str, value: str) -> dict:
        self.need_linux("sysctl")
        key, value = self._sysctl_pair(key, value)
        conf = "/etc/sysctl.d/90-riya.conf"
        current = self.try_sh(["cat", conf], root=True)
        lines = [ln for ln in current.splitlines() if ln.strip() and not re.match(rf"\s*{re.escape(key)}\s*=", ln)]
        lines.append(f"{key} = {value}")
        res = self.r.run(["tee", conf], root=True, stdin="\n".join(lines) + "\n")

        if res["exit_code"] != 0:
            raise SystemAccessError(f"Could not write {conf}: {res['stderr'].strip()[:150]}")

        self.sh(["sysctl", "-w", f"{key}={value}"], root=True)

        return {"key": key, "value": value, "file": conf, "message": f"{key} = {value} saved in {conf} and applied."}

    def dmesg(self, level: str = "", since: str = "", grep: str = "", lines: int = 80) -> dict:
        self.need_linux("The kernel log")
        argv = ["dmesg", "-T"]

        if level:
            if not re.fullmatch(r"(emerg|alert|crit|err|warn|notice|info|debug)(,(emerg|alert|crit|err|warn|notice|info|debug))*", level):
                raise SystemAccessError("level must be emerg, alert, crit, err, warn, notice, info or debug.")

            argv += ["-l", level]

        if since:
            argv += ["--since", _when(since)]

        res = self.r.run(argv, timeout=20)

        if res["exit_code"] != 0:
            res = self.r.run(argv, timeout=20, root=True)

        if res["exit_code"] != 0:
            raise SystemAccessError("Cannot read the kernel log: " + (res["stderr"].strip().splitlines() or ["no access"])[-1] + " Run 'riya-full-access' once.")

        rows = res["stdout"].splitlines()

        if grep:
            rows = [x for x in rows if grep.lower() in x.lower()]

        rows = rows[-max(1, min(int(lines), 500)):]

        return {"count": len(rows), "lines": rows, "summary": f"{len(rows)} kernel log lines." if rows else "No kernel log lines match."}

    def kernel(self) -> dict:
        self.need_linux("Kernel info")
        release = self.sh(["uname", "-r"]).strip()
        cmdline = self.read_file("/proc/cmdline").strip()

        return {"release": release, "version": self.try_sh(["uname", "-v"]).strip(), "boot_parameters": cmdline, "summary": f"Kernel {release}. Boot parameters: {cmdline}"}

    def drivers(self) -> dict:
        self.need_linux("Driver info")
        pci = self.try_sh(["lspci", "-k"])
        usb = self.try_sh(["lsusb", "-t"])

        if not pci and not usb:
            raise SystemAccessError("lspci and lsusb are not installed. Install: sudo apt install pciutils usbutils")

        devices, current = [], None

        for line in pci.splitlines():
            if line and not line[0].isspace():
                current = {"device": line.strip(), "driver": "", "modules": ""}
                devices.append(current)

            elif current is not None and "driver in use:" in line:
                current["driver"] = line.split(":", 1)[1].strip()

            elif current is not None and "modules:" in line.lower():
                current["modules"] = line.split(":", 1)[1].strip()

        return {"pci": devices, "usb_tree": usb.strip(), "summary": f"{sum(1 for d in devices if d['driver'])} of {len(devices)} PCI devices have a driver loaded."}

    def _cpu_model(self) -> str:
        try:
            for line in Path("/proc/cpuinfo").read_text().splitlines():
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip()

        except OSError:
            pass

        return platform.processor() or "CPU"

    def hardware(self) -> dict:
        info = {"system": self.system, "cpu": {"model": self._cpu_model()}, "memory": {}, "gpu": []}

        try:
            import psutil

            freq = psutil.cpu_freq() if hasattr(psutil, "cpu_freq") else None
            info["cpu"].update(cores=psutil.cpu_count(logical=False), threads=psutil.cpu_count(), percent=psutil.cpu_percent(interval=0.3), mhz=round(freq.current) if freq else None)
            mem = psutil.virtual_memory()
            info["memory"] = {"total_gb": round(mem.total / 1e9, 1), "used_gb": round(mem.used / 1e9, 1), "available_gb": round(mem.available / 1e9, 1), "percent": mem.percent,
                              "swap_used_gb": round(psutil.swap_memory().used / 1e9, 1)}

        except ImportError:
            pass

        if self.r.which("nvidia-smi"):
            out = self.try_sh(["nvidia-smi", "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu", "--format=csv,noheader,nounits"])

            for line in out.splitlines():
                p = [x.strip() for x in line.split(",")]

                if len(p) >= 5:
                    info["gpu"].append({"name": p[0], "memory_used_mb": p[1], "memory_total_mb": p[2], "utilization": p[3], "temp_c": p[4]})

        elif self.system == "Linux":
            info["gpu"] = [{"name": ln.split(": ", 1)[-1]} for ln in self.try_sh(["lspci"]).splitlines() if re.search(r"VGA|3D|Display", ln)]

        cpu, mem = info["cpu"], info["memory"]
        parts = [cpu["model"] + (f", {cpu['threads']} threads, {cpu['percent']}% busy" if "threads" in cpu else "")]

        if mem:
            parts.append(f"{mem['used_gb']} of {mem['total_gb']} GB memory used")

        parts += [g["name"] + (f" at {g['utilization']}% with {g['memory_used_mb']} of {g['memory_total_mb']} MB" if "utilization" in g else "") for g in info["gpu"]]
        info["summary"] = "; ".join(parts) + "."

        return info

    def temperatures(self) -> dict:
        out = {"sensors": [], "fans": [], "gpu": None}

        if self.r.which("sensors"):
            for line in self.try_sh(["sensors"]).splitlines():
                m = re.match(r"\s*([^:]+):\s+\+?(-?[\d.]+)\s*°C", line)
                f = re.match(r"\s*([^:]+):\s+(\d+)\s*RPM", line)

                if m:
                    out["sensors"].append({"name": m.group(1).strip(), "celsius": float(m.group(2))})

                elif f:
                    out["fans"].append({"name": f.group(1).strip(), "rpm": int(f.group(2))})

        else:
            try:
                import psutil

                for chip, entries in getattr(psutil, "sensors_temperatures", lambda: {})().items():
                    out["sensors"] += [{"name": f"{chip} {e.label or ''}".strip(), "celsius": e.current} for e in entries]

            except ImportError:
                pass

        if self.r.which("nvidia-smi"):
            value = self.try_sh(["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"]).strip().splitlines()

            if value and value[0].strip().isdigit():
                out["gpu"] = float(value[0])

        if not out["sensors"] and out["gpu"] is None:
            raise SystemAccessError("No temperature sensors found. Install lm-sensors: sudo apt install lm-sensors")

        cpu = [s["celsius"] for s in out["sensors"] if re.search(r"package|cpu|core|tctl|k10", s["name"], re.I)]
        hottest = max([s["celsius"] for s in out["sensors"]] + ([out["gpu"]] if out["gpu"] is not None else []))
        bits = [f"CPU is at {max(cpu):g} degrees" if cpu else f"Hottest sensor is {hottest:g} degrees"]

        if out["gpu"] is not None:
            bits.append(f"the GPU is at {out['gpu']:g}")

        if out["fans"]:
            bits.append("fan " + ", ".join(f"{f['rpm']} RPM" for f in out["fans"][:2]))

        out["summary"] = ", ".join(bits) + "."

        return out

    # -- processes --------------------------------------------------------

    def processes(self, sort: str = "cpu", limit: int = 10) -> dict:
        sort = sort if sort in ("cpu", "ram", "gpu") else "cpu"
        limit = max(1, min(int(limit), 50))

        if sort == "gpu":
            self.need("nvidia-smi", "the NVIDIA driver")
            gpu = []

            for line in self.try_sh(["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader,nounits"]).splitlines():
                p = [x.strip() for x in line.split(",")]

                if len(p) >= 3 and p[0].isdigit():
                    gpu.append({"pid": int(p[0]), "name": p[1], "gpu_memory_mb": int(p[2]) if p[2].isdigit() else 0})

            gpu.sort(key=lambda x: -x["gpu_memory_mb"])

            return {"sort": sort, "processes": gpu[:limit], "summary": "Using the GPU: " + (", ".join(f"{g['name']} ({g['gpu_memory_mb']} MB)" for g in gpu[:limit]) or "nothing right now") + "."}

        try:
            import psutil

        except ImportError as error:
            raise SystemAccessError("Process listing needs psutil (pip install psutil).") from error

        fields = ["pid", "name", "username", "cpu_percent", "memory_percent", "memory_info"]

        if sort == "cpu":
            procs = list(psutil.process_iter(fields))  # first reading starts the counters
            psutil.cpu_percent(interval=0.4)
            rows_src = []

            for p in procs:
                try:
                    rows_src.append({**p.info, "cpu_percent": p.cpu_percent(None)})
                except psutil.Error:
                    continue  # it ended while we were looking
        else:
            rows_src = [p.info for p in psutil.process_iter(fields)]

        rows = [{"pid": i["pid"], "name": i["name"] or "?", "user": i.get("username") or "", "cpu": round(i["cpu_percent"] or 0, 1), "ram_percent": round(i["memory_percent"] or 0, 1),
                 "ram_mb": round((i["memory_info"].rss if i.get("memory_info") else 0) / 1e6)} for i in rows_src]
        rows.sort(key=lambda x: -(x["cpu"] if sort == "cpu" else x["ram_mb"]))
        top = rows[:limit]
        say = ", ".join(f"{t['name']} ({t['cpu']}%)" if sort == "cpu" else f"{t['name']} ({t['ram_mb']} MB)" for t in top[:5])

        return {"sort": sort, "processes": top, "summary": f"Using the most {'CPU' if sort == 'cpu' else 'memory'}: {say}."}

    def kill(self, pid: int | None = None, name: str = "", signal: str = "TERM", root: bool = False) -> dict:
        signal = str(signal).upper().removeprefix("SIG")

        if signal not in ("TERM", "KILL", "HUP", "INT", "STOP", "CONT"):
            raise SystemAccessError("signal must be TERM, KILL, HUP, INT, STOP or CONT.")

        if pid is None and not name:
            raise SystemAccessError("Say which process: a pid or a name.")

        if pid is not None:
            pid = int(pid)

            if pid <= 1 or pid == os.getpid():
                raise SystemAccessError("That process cannot be stopped from here.")

            self.sh(["kill", f"-{signal}", str(pid)], root=root)

            return {"pid": pid, "signal": signal, "message": f"Sent {signal} to process {pid}."}

        name = _name(name, "process name")

        if name in ("systemd", "init", "riya", "sshd"):
            raise SystemAccessError(f"{name} is not stopped from here.")

        res = self.r.run(["pkill", f"-{signal}", "-x", name], root=root)

        if res["exit_code"] == 1:
            return {"name": name, "signal": signal, "message": f"No process is called {name}."}

        if res["exit_code"] != 0:
            raise SystemAccessError("pkill failed: " + res["stderr"].strip()[:150])

        return {"name": name, "signal": signal, "message": f"Sent {signal} to every process named {name}."}

    def renice(self, pid: int, priority: int) -> dict:
        pid, priority = int(pid), max(-20, min(int(priority), 19))

        if pid <= 1:
            raise SystemAccessError("That process cannot be changed from here.")

        self.sh(["renice", "-n", str(priority), "-p", str(pid)], root=priority < 0)

        return {"pid": pid, "priority": priority, "message": f"Process {pid} now has priority {priority}."}

    def limit(self, pid: int | None = None, command: str = "", cpu_percent: int = 0, memory_mb: int = 0) -> dict:
        self.need_linux("Resource limits")
        props = []

        if cpu_percent:
            props.append(f"CPUQuota={max(1, int(cpu_percent))}%")

        if memory_mb:
            props.append(f"MemoryMax={max(16, int(memory_mb))}M")

        if not props:
            raise SystemAccessError("Give cpu_percent, memory_mb or both.")

        if command:
            argv = ["systemd-run", "--user", "--scope", "--quiet", *[f"--property={p}" for p in props], "--", *shlex.split(command)]
            res = self.r.run(argv, timeout=15)

            return {"message": f"Started under limits ({', '.join(props)}).", "exit_code": res["exit_code"]}

        if pid is None:
            raise SystemAccessError("Give a pid, or a command to start under limits.")

        cgroup = self.read_file(f"/proc/{int(pid)}/cgroup")
        m = re.search(r"/([^/\n]+\.(?:service|scope))\s*$", cgroup.strip(), re.M)

        if not m:
            raise SystemAccessError("That process has no systemd unit to limit. Start it again with system.limit and a command instead.")

        unit = m.group(1)
        user = "/user@" in cgroup or "/app.slice/" in cgroup and "user.slice" in cgroup
        self.sh(["systemctl", *(["--user"] if user else []), "set-property", "--runtime", unit, *props], root=not user)

        return {"unit": unit, "limits": props, "message": f"{unit} is now limited ({', '.join(props)}) until it restarts."}

    def who_uses(self, path: str = "", port: int = 0) -> dict:
        self.need_linux("Who-uses lookups")

        if port:
            port = int(port)
            out = self.try_sh(["ss", "-H", "-ltnup", f"sport = :{port}"], root=True) or self.try_sh(["ss", "-H", "-ltnup", f"sport = :{port}"])
            names = [f"{n} (pid {p})" for n, p in re.findall(r'users:\(\("([^"]+)",pid=(\d+)', out)]

            return {"port": port, "raw": out.strip()[:2000], "summary": f"Port {port} is used by: {', '.join(names) or 'nothing listening'}."}

        path = _path(path)
        out = self.try_sh(["lsof", "-F", "pcn", "--", path], root=True) or self.try_sh(["fuser", "-v", path], root=True)
        names = re.findall(r"^c(.+)$", out, re.M)

        return {"path": path, "raw": out.strip()[:2000], "summary": f"{path} is open by: {', '.join(sorted(set(names))) or 'nothing'}."}

    # -- services and boot ------------------------------------------------

    def service_status(self, name: str, user: bool = False) -> dict:
        self.need_linux("Services")
        name = _name(name, "service name")
        scope = ["--user"] if user else []
        out = self.r.run(["systemctl", *scope, "status", name, "--no-pager", "-n", "5"], timeout=15)
        active = self.r.run(["systemctl", *scope, "is-active", name])["stdout"].strip() or "inactive"
        enabled = self.r.run(["systemctl", *scope, "is-enabled", name])["stdout"].strip() or "unknown"

        return {"unit": name, "active": active, "enabled": enabled, "details": out["stdout"][-1500:], "summary": f"{name} is {active} and {enabled}."}

    def service_control(self, name: str, action: str, user: bool = False) -> dict:
        self.need_linux("Services")
        name = _name(name, "service name")
        past = {"start": "Started", "stop": "Stopped", "restart": "Restarted", "reload": "Reloaded", "enable": "Enabled", "disable": "Disabled", "mask": "Masked", "unmask": "Unmasked"}

        if action not in past:
            raise SystemAccessError("action must be start, stop, restart, reload, enable, disable, mask or unmask.")

        self.sh(["systemctl", *(["--user"] if user else []), action, name], root=not user, timeout=60)

        return {"unit": name, "action": action, "message": f"{past[action]} {name}."}

    def service_logs(self, name: str, lines: int = 50, since: str = "", user: bool = False) -> dict:
        self.need_linux("Service logs")
        name = _name(name, "service name")
        argv = ["journalctl", *(["--user"] if user else []), "-u", name, "-n", str(max(1, min(int(lines), 500))), "--no-pager", "-o", "short"]

        if since:
            argv += ["--since", _when(since)]

        res = self.r.run(argv, timeout=20)

        if res["exit_code"] != 0:
            res = self.r.run(argv, timeout=20, root=True)

        rows = res["stdout"].strip().splitlines()

        return {"unit": name, "lines": rows, "summary": f"{len(rows)} log lines for {name}."}

    def failed_units(self) -> dict:
        self.need_linux("Failed services")
        rows = []

        for scope in ([], ["--user"]):
            out = self.try_sh(["systemctl", *scope, "--failed", "--no-legend", "--plain", "--no-pager"])

            for line in out.splitlines():
                p = line.split(None, 4)

                if p:
                    rows.append({"unit": p[0], "scope": "user" if scope else "system", "description": p[4] if len(p) > 4 else ""})

        return {"failed": rows, "summary": "Nothing is failing." if not rows else f"{len(rows)} failed: " + ", ".join(r["unit"] for r in rows[:8]) + "."}

    def boot_time(self) -> dict:
        self.need_linux("Boot timing")
        total = self.sh(["systemd-analyze", "time"]).strip()
        blame = self.try_sh(["systemd-analyze", "blame", "--no-pager"]).splitlines()[:10]

        return {"total": total, "slowest": blame, "summary": total.splitlines()[0] if total else "No boot data."}

    def timers(self) -> dict:
        self.need_linux("Timers")
        rows = [ln.strip() for ln in self.sh(["systemctl", "list-timers", "--all", "--no-pager", "--no-legend"]).splitlines() if ln.strip()]

        return {"timers": rows[:60], "summary": f"{len(rows)} timers."}

    # -- packages ---------------------------------------------------------

    MANAGERS = ("apt", "snap", "flatpak", "pip", "npm")

    def _manager(self, manager: str) -> str:
        manager = (manager or "apt").lower()

        if manager not in self.MANAGERS:
            raise SystemAccessError("manager must be apt, snap, flatpak, pip or npm.")

        if manager in ("apt", "snap", "flatpak"):
            self.need_linux("Package changes")

        self.need({"apt": "apt-get", "pip": "pip3"}.get(manager, manager))

        return manager

    def pkg_search(self, query: str, manager: str = "apt") -> dict:
        m = self._manager(manager)
        q = _name(query, "search word")
        cmd = {"apt": ["apt-cache", "search", q], "snap": ["snap", "find", q], "flatpak": ["flatpak", "search", q], "pip": ["pip3", "index", "versions", q], "npm": ["npm", "search", "--parseable", q]}[m]
        rows = self.try_sh(cmd, timeout=60).splitlines()[:25]

        return {"manager": m, "results": rows, "summary": f"{len(rows)} results for {q} in {m}." if rows else f"Nothing found for {q} in {m}."}

    def _pkg_root(self, m: str) -> bool:
        return m in ("apt", "snap", "flatpak") or (m == "npm" and not os.access(self.try_sh(["npm", "prefix", "-g"]).strip() or "/usr/local", os.W_OK))

    def pkg_install(self, name: str, manager: str = "apt") -> dict:
        m = self._manager(manager)
        n = _name(name, "package name")
        cmd = {"apt": ["apt-get", "install", "-y", n], "snap": ["snap", "install", n], "flatpak": ["flatpak", "install", "-y", "--noninteractive", n],
               "pip": ["pip3", "install", "--user", "--break-system-packages", n], "npm": ["npm", "install", "-g", n]}[m]
        self.sh(cmd, root=self._pkg_root(m), timeout=600)

        return {"manager": m, "package": n, "message": f"Installed {n} with {m}."}

    def pkg_remove(self, name: str, manager: str = "apt", purge: bool = False) -> dict:
        m = self._manager(manager)
        n = _name(name, "package name")
        cmd = {"apt": ["apt-get", "purge" if purge else "remove", "-y", n], "snap": ["snap", "remove", n], "flatpak": ["flatpak", "uninstall", "-y", "--noninteractive", n],
               "pip": ["pip3", "uninstall", "-y", "--break-system-packages", n], "npm": ["npm", "uninstall", "-g", n]}[m]
        self.sh(cmd, root=self._pkg_root(m), timeout=600)

        return {"manager": m, "package": n, "message": f"Removed {n} with {m}."}

    def pkg_upgrade_all(self, manager: str = "all") -> dict:
        self.need_linux("Upgrades")

        if manager in ("pip", "npm"):
            raise SystemAccessError("Upgrading every pip or npm package in one go is not done; install a package by name instead.")

        todo = ["apt", "snap", "flatpak"] if manager == "all" else [self._manager(manager)]
        done = []

        for m in todo:
            if not self.r.which("apt-get" if m == "apt" else m):
                continue

            if m == "apt":
                self.sh(["apt-get", "update"], root=True, timeout=300)
                self.sh(["apt-get", "upgrade", "-y"], root=True, timeout=1800)

            elif m == "snap":
                self.sh(["snap", "refresh"], root=True, timeout=900)

            else:
                self.sh(["flatpak", "update", "-y", "--noninteractive"], root=True, timeout=900)

            done.append(m)

        if not done:
            raise SystemAccessError("No package manager found (apt, snap or flatpak).")

        return {"upgraded": done, "message": "Updated everything with " + ", ".join(done) + "."}

    def pkg_held(self) -> dict:
        self.need_linux("Held packages")
        held = self.try_sh(["apt-mark", "showhold"]).split()
        upgradable = [ln for ln in self.try_sh(["apt", "list", "--upgradable"]).splitlines() if "/" in ln][:30]

        return {"held": held, "upgradable": upgradable, "summary": f"{len(held)} packages held back; {len(upgradable)} can be upgraded."}

    def pkg_autoremove(self) -> dict:
        self.need_linux("Package cleanup")
        self.sh(["apt-get", "autoremove", "-y"], root=True, timeout=600)

        return {"message": "Removed packages nobody needs any more."}

    # -- disks ------------------------------------------------------------

    def disks(self) -> dict:
        self.need_linux("Disk listing")

        try:
            tree = json.loads(self.sh(["lsblk", "-J", "-o", "NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS,LABEL,MODEL,RM"])).get("blockdevices", [])
        except ValueError as error:
            raise SystemAccessError("Could not read the disk list.") from error

        return {"devices": tree, "summary": ", ".join(f"{d['name']} {d['size']}" for d in tree if d.get("type") == "disk") + "."}

    def disk_usage(self) -> dict:
        try:
            import psutil

            rows = []

            for part in psutil.disk_partitions(all=False):
                try:
                    u = psutil.disk_usage(part.mountpoint)
                except OSError:
                    continue

                rows.append({"mount": part.mountpoint, "device": part.device, "free_gb": round(u.free / 1e9, 1), "total_gb": round(u.total / 1e9, 1), "percent": u.percent})

        except ImportError:
            total, used, free = shutil.disk_usage(self.root_dir)
            rows = [{"mount": "/", "free_gb": round(free / 1e9, 1), "total_gb": round(total / 1e9, 1), "percent": round(used * 100 / total, 1)}]

        main = next((r for r in rows if r["mount"] in ("/", "C:\\")), rows[0] if rows else None)

        return {"volumes": rows, "summary": f"{main['free_gb']} GB free of {main['total_gb']} GB on {main['mount']} ({main['percent']}% used)." if main else "No disks found."}

    def mount(self, device: str, mountpoint: str, options: str = "") -> dict:
        self.need_linux("Mounting")
        argv = ["mount"]

        if options:
            if not re.fullmatch(r"[\w=,.\-]{1,100}", options):
                raise SystemAccessError("Those mount options are not valid.")

            argv += ["-o", options]

        self.sh([*argv, _device(device), _path(mountpoint, "mount point")], root=True)

        return {"message": f"Mounted {device} at {mountpoint}."}

    def unmount(self, target: str) -> dict:
        self.need_linux("Unmounting")
        target = _path(target, "mount point or device")

        if target.rstrip("/") in ("", "/boot", "/boot/efi", "/usr", "/home", "/var", "/etc"):
            raise SystemAccessError(f"{target} cannot be unmounted from here.")

        self.sh(["umount", target], root=True)

        return {"message": f"Unmounted {target}."}

    def disk_health(self) -> dict:
        self.need_linux("Disk health")
        self.need("smartctl", "sudo apt install smartmontools")
        results = []

        for line in self.sh(["smartctl", "--scan"], root=True).splitlines():
            dev = line.split()[0] if line.split() else ""

            if not dev.startswith("/dev/"):
                continue

            text = self.r.run(["smartctl", "-H", "-A", dev], root=True, timeout=30)["stdout"]
            health = re.search(r"overall-health[^:]*:\s*(\S+)|SMART Health Status:\s*(\S+)", text)
            temp = re.search(r"^(?:194 Temperature|Temperature:?)[^\n]*?(\d+)(?:\s*\(|\s*Celsius|\s*C\b|\s*$)", text, re.M)
            results.append({"device": dev, "health": (health.group(1) or health.group(2)) if health else "unknown", "temp_c": int(temp.group(1)) if temp else None})

        return {"disks": results, "summary": ("; ".join(f"{r['device']} {r['health']}" + (f" at {r['temp_c']} degrees" if r["temp_c"] else "") for r in results) + ".") if results else "No SMART disks found."}

    def _free_device(self, device: str, confirm_device: str) -> str:
        device = _device(device)

        if confirm_device != device:
            raise SystemAccessError(f"To confirm, repeat the device as confirm_device ('{device}').")

        data = json.loads(self.sh(["lsblk", "-J", "-o", "NAME,MOUNTPOINTS,TYPE", device]) or "{}")

        def busy(node):
            return any(m for m in (node.get("mountpoints") or []) if m) or any(busy(c) for c in node.get("children", []))

        if any(busy(n) for n in data.get("blockdevices", [])):
            raise SystemAccessError(f"{device} is in use (mounted). Unmount it first.")

        return device

    def disk_format(self, device: str, filesystem: str, confirm_device: str, label: str = "") -> dict:
        self.need_linux("Formatting")

        if filesystem not in ("ext4", "xfs", "btrfs", "vfat", "exfat", "ntfs"):
            raise SystemAccessError("filesystem must be ext4, xfs, btrfs, vfat, exfat or ntfs.")

        device = self._free_device(device, confirm_device)
        tool = f"mkfs.{filesystem}"
        argv = [tool]

        if filesystem in ("xfs", "btrfs", "ext4"):
            argv.append("-f" if filesystem != "ext4" else "-F")

        if label:
            argv += ["-n" if filesystem in ("vfat", "exfat", "ntfs") else "-L", _name(label, "label")]

        self.need(tool)
        self.sh([*argv, device], root=True, timeout=600)

        return {"device": device, "filesystem": filesystem, "message": f"Formatted {device} as {filesystem}. Everything that was on it is gone."}

    def disk_partition(self, device: str, action: str, confirm_device: str, start: str = "1MiB", end: str = "100%", filesystem: str = "ext4", table: str = "gpt") -> dict:
        self.need_linux("Partitioning")
        device = self._free_device(device, confirm_device)
        self.need("parted", "sudo apt install parted")

        if action == "new_table":
            if table not in ("gpt", "msdos"):
                raise SystemAccessError("table must be gpt or msdos.")

            self.sh(["parted", "-s", device, "mklabel", table], root=True)

            return {"device": device, "message": f"Created an empty {table} partition table on {device}."}

        if action == "add":
            for value in (start, end):
                if not re.fullmatch(r"\d+(\.\d+)?(MiB|GiB|MB|GB|%)?", value):
                    raise SystemAccessError("start and end look like 1MiB or 100%.")

            fs = filesystem if filesystem in ("ext4", "xfs", "btrfs", "fat32", "ntfs") else "ext4"
            self.sh(["parted", "-s", device, "mkpart", "primary", fs, start, end], root=True)

            return {"device": device, "message": f"Added a partition to {device} from {start} to {end}."}

        raise SystemAccessError("action must be new_table or add.")

    # -- network at system level -----------------------------------------

    def firewall_status(self) -> dict:
        self.need_linux("The firewall")

        if self.r.which("ufw"):
            res = self.r.run(["ufw", "status", "verbose"], root=True, timeout=15)
            text = res["stdout"].strip()

            if res["exit_code"] == 0 and text:
                state = "active" if re.search(r"Status:\s*active", text) else "inactive"

                return {"backend": "ufw", "state": state, "rules": text, "summary": f"Firewall (ufw) is {state}."}

        if self.r.which("nft"):
            rules = self.sh(["nft", "list", "ruleset"], root=True)
            n = len(re.findall(r"^\s*table ", rules, re.M))

            return {"backend": "nftables", "rules": rules[-6000:], "summary": f"nftables has {n} tables loaded." if rules.strip() else "nftables has no rules."}

        raise SystemAccessError("No firewall tool found. Install one: sudo apt install ufw")

    def firewall_rule(self, action: str, port: str, protocol: str = "tcp", source: str = "") -> dict:
        self.need_linux("The firewall")
        self.need("ufw", "sudo apt install ufw")

        if action not in ("allow", "deny", "delete_allow", "delete_deny"):
            raise SystemAccessError("action must be allow, deny, delete_allow or delete_deny.")

        if not re.fullmatch(r"\d{1,5}(:\d{1,5})?", str(port)) or protocol not in ("tcp", "udp"):
            raise SystemAccessError("port is a number like 8080 (or 8000:8010), protocol tcp or udp.")

        argv = ["ufw", *(["delete"] if action.startswith("delete") else []), action.split("_")[-1]]

        if source:
            if not re.fullmatch(r"[0-9a-fA-F:./]{3,50}", source):
                raise SystemAccessError("source must be an IP address or range.")

            argv += ["from", source, "to", "any", "port", str(port), "proto", protocol]
        else:
            argv.append(f"{port}/{protocol}")

        self.sh(argv, root=True)

        return {"message": f"Firewall: {action.replace('_', ' ')} {port}/{protocol}."}

    def hosts(self) -> dict:
        text = Path("/etc/hosts").read_text() if Path("/etc/hosts").exists() else ""

        return {"hosts": text, "summary": f"{len([x for x in text.splitlines() if x.strip() and not x.startswith('#')])} entries in the hosts file."}

    def hosts_add(self, address: str, hostname: str) -> dict:
        self.need_linux("The hosts file")
        hostname = _name(hostname, "host name")

        if not re.fullmatch(r"[0-9a-fA-F:.]{2,45}", address or ""):
            raise SystemAccessError("address must be an IP address.")

        text = self.read_file("/etc/hosts")

        if re.search(rf"^\s*{re.escape(address)}\s+.*\b{re.escape(hostname)}\b", text, re.M):
            return {"message": f"{hostname} already points to {address}."}

        res = self.r.run(["tee", "-a", "/etc/hosts"], root=True, stdin=("" if text.endswith("\n") or not text else "\n") + f"{address} {hostname}\n")

        if res["exit_code"] != 0:
            raise SystemAccessError("Could not write /etc/hosts: " + res["stderr"].strip()[:150])

        return {"message": f"Added {hostname} -> {address} to the hosts file."}

    def dns(self) -> dict:
        self.need_linux("DNS settings")
        out = self.try_sh(["resolvectl", "status", "--no-pager"]) if self.r.which("resolvectl") else ""
        servers = sorted({s for line in re.findall(r"DNS Servers?:\s*([^\n]+)", out) for s in line.split()})

        if not servers:
            servers = re.findall(r"^nameserver\s+(\S+)", self.read_file("/etc/resolv.conf"), re.M)

        return {"servers": servers, "status": out[-3000:], "summary": "DNS servers: " + (", ".join(servers) or "none found") + "."}

    def routes(self) -> dict:
        self.need_linux("Routes")
        out = self.sh(["ip", "route", "show"]).strip().splitlines()
        default = next((r for r in out if r.startswith("default")), "")

        return {"routes": out, "interfaces": self.try_sh(["ip", "-br", "address"]).strip().splitlines(),
                "summary": f"Default route: {default}." if default else "No default route; this computer is not routed anywhere."}

    def interface(self, name: str, state: str) -> dict:
        self.need_linux("Network interfaces")
        name = _name(name, "interface name")

        if state not in ("up", "down"):
            raise SystemAccessError("state must be up or down.")

        self.sh(["ip", "link", "set", name, state], root=True)

        return {"interface": name, "state": state, "message": f"Interface {name} is {state}."}

    # -- power and firmware ----------------------------------------------

    def power_profile(self, profile: str = "") -> dict:
        self.need_linux("Power profiles")
        self.need("powerprofilesctl", "sudo apt install power-profiles-daemon")

        if profile:
            if profile not in ("power-saver", "balanced", "performance"):
                raise SystemAccessError("profile must be power-saver, balanced or performance.")

            self.sh(["powerprofilesctl", "set", profile])

        now = self.sh(["powerprofilesctl", "get"]).strip()

        return {"profile": now, "message": f"Power profile is {now}.", "summary": f"Power profile is {now}."}

    def power_action(self, action: str) -> dict:
        self.need_linux("Power actions")
        cmd = {"suspend": "suspend", "reboot": "reboot", "shutdown": "poweroff", "hibernate": "hibernate"}.get(action)

        if not cmd:
            raise SystemAccessError("action must be suspend, hibernate, reboot or shutdown.")

        self.sh(["systemctl", cmd], root=True)

        return {"action": action, "message": f"{action.capitalize()} started."}

    def battery_health(self) -> dict:
        self.need_linux("Battery health")
        self.need("upower", "sudo apt install upower")
        dev = next((ln.strip() for ln in self.sh(["upower", "-e"]).splitlines() if "battery" in ln), "")

        if not dev:
            return {"present": False, "summary": "This computer has no battery."}

        text = self.sh(["upower", "-i", dev])

        def grab(pattern):
            m = re.search(pattern, text, re.M | re.I)

            return float(m.group(1).replace(",", ".")) if m else None

        pct, cycles = grab(r"capacity:\s*([\d.,]+)%"), grab(r"charge-cycles:\s*(\d+)")
        summary = "The battery does not report its health."

        if pct is not None:
            summary = f"Battery health is {pct:g} percent of new" + (f", {int(cycles)} charge cycles" if cycles else "") + "."

        return {"present": True, "health_percent": pct, "charge_cycles": cycles, "summary": summary}

    def firmware_updates(self) -> dict:
        self.need_linux("Firmware updates")
        self.need("fwupdmgr", "sudo apt install fwupd")
        res = self.r.run(["fwupdmgr", "get-updates", "--no-unreported-check", "--assume-yes"], timeout=90)
        text = (res["stdout"] + res["stderr"]).strip()

        if res["exit_code"] == 2 or re.search(r"No updates|No updatable devices|no upgrades", text, re.I):
            return {"updates": [], "summary": "No firmware updates are available."}

        if res["exit_code"] != 0:
            raise SystemAccessError("fwupdmgr could not check for updates: " + (text.splitlines() or ["no answer"])[-1][:150])

        names = [ln.strip(" ├─└│:") for ln in text.splitlines() if ln and not ln[0].isspace() and ":" not in ln and "Devices" not in ln]

        return {"updates": names[:20], "details": text[-3000:], "summary": f"Firmware updates are available for: {', '.join(names[:5])}." if names else "Firmware updates are available; see details."}

    def firmware_install(self) -> dict:
        self.need_linux("Firmware updates")
        self.need("fwupdmgr", "sudo apt install fwupd")
        res = self.r.run(["fwupdmgr", "update", "--assume-yes", "--no-reboot-check"], root=True, timeout=1800)
        ok = res["exit_code"] == 0

        return {"exit_code": res["exit_code"], "output": res["stdout"][-2000:], "message": "Firmware update finished; a restart may be needed." if ok else "Firmware update did not complete: " + res["stderr"].strip()[-200:]}

    # -- users ------------------------------------------------------------

    def users(self) -> dict:
        self.need_linux("Users")
        people, groups = [], []

        for line in self.read_file("/etc/passwd").splitlines():
            p = line.split(":")

            if len(p) >= 7 and p[2].isdigit() and ((int(p[2]) >= 1000 and p[0] != "nobody") or p[0] == "root"):
                people.append({"name": p[0], "uid": int(p[2]), "home": p[5], "shell": p[6]})

        for line in self.read_file("/etc/group").splitlines():
            p = line.split(":")

            if len(p) >= 4 and p[2].isdigit() and (p[3] or int(p[2]) >= 1000):
                groups.append({"name": p[0], "members": [m for m in p[3].split(",") if m]})

        return {"users": people, "groups": groups, "summary": "Users: " + ", ".join(u["name"] for u in people) + "."}

    def add_to_group(self, group: str, user: str = "") -> dict:
        self.need_linux("Groups")
        group = _name(group, "group")
        user = _name(user or getpass.getuser(), "user")

        if not self.group_exists(group):
            raise SystemAccessError(f"There is no group called {group}.")

        self.sh(["usermod", "-aG", group, user], root=True)

        return {"message": f"Added {user} to {group}. It takes effect after logging out and in."}

    def last_logins(self, limit: int = 10) -> dict:
        self.need_linux("Login history")
        rows = [r for r in self.sh(["last", "-n", str(max(1, min(int(limit), 50))), "-w"]).strip().splitlines() if r.strip() and not r.startswith(("wtmp", "btmp"))]

        return {"logins": rows, "summary": f"{len(rows)} recent logins; latest: {rows[0] if rows else 'none'}."}


def _p(kind: str, description: str, **extra) -> dict:
    return {"type": kind, "description": description, **extra}


def _tool(name, description, handler, props=None, required=(), risk="safe", caps=("read",)):
    return Tool(
        name=name,
        description=description,
        handler=handler,
        input_schema={"type": "object", "properties": props or {}, "required": list(required)},
        metadata={"version": "1.0.0", "author": "RIYA", "category": "system", "tags": ["builtin", "system"], "capabilities": list(caps),
                  "input_description": ", ".join(props or {}) or "No arguments.", "output_description": "Result of the system action.", "risk": risk},
    )


def create_system_access_tools(tools: SystemTools | None = None) -> list[Tool]:
    t = tools or SystemTools()
    S, M, D = "safe", "moderate", "dangerous"

    def string(d):
        return _p("string", d)

    def integer(d):
        return _p("integer", d)

    def boolean(d):
        return _p("boolean", d)

    unit = string("Service name, like ssh or bluetooth")
    user = boolean("True for the user's own services instead of system ones")
    manager = _p("string", "apt, snap, flatpak, pip or npm (default apt)", enum=list(SystemTools.MANAGERS))
    pkg = string("Package name")
    dev = string("Device path like /dev/sdb1")

    return [
        _tool("system.root_run", "Run one command as root with sudo (no prompt). Last resort for what no other system.* tool covers. Always asks first.",
              t.root_run, {"command": string("The command, like 'apt-get update'"), "timeout": integer("Seconds, up to 600"), "shell": boolean("Run through bash for pipes (default false)")}, ["command"], D, ["write", "root", "shell"]),
        _tool("system.access_check", "What RIYA can do on this computer: sudo without password, polkit, groups, kernel log, accessibility, screen portal, input, each with the plain fix.", t.access_check),
        _tool("system.modules", "List the loaded kernel modules, optionally only names containing a word.", t.modules, {"filter": string("Part of a module name")}),
        _tool("system.module_info", "Details of one kernel module and whether it is loaded.", t.module_info, {"name": string("Module name")}, ["name"]),
        _tool("system.module_load", "Load a kernel module (modprobe). Asks first.", t.module_load, {"name": string("Module name")}, ["name"], M, ["write", "root"]),
        _tool("system.module_unload", "Unload a kernel module (modprobe -r). Asks first; can break hardware that uses it.", t.module_unload, {"name": string("Module name")}, ["name"], D, ["write", "root"]),
        _tool("system.sysctl_get", "Read a kernel setting such as vm.swappiness, or count them all.", t.sysctl_get, {"key": string("Setting name; empty for a summary")}),
        _tool("system.sysctl_set", "Change a kernel setting until the next reboot. Asks first.", t.sysctl_set, {"key": string("Setting name"), "value": string("New value")}, ["key", "value"], M, ["write", "root"]),
        _tool("system.sysctl_persist", "Change a kernel setting and keep it after reboot (/etc/sysctl.d/90-riya.conf). Asks first.", t.sysctl_persist, {"key": string("Setting name"), "value": string("New value")}, ["key", "value"], D, ["write", "root"]),
        _tool("system.dmesg", "Kernel log, filtered: level (err,warn), since ('1 hour ago'), grep word. Use for 'any kernel errors'.", t.dmesg,
              {"level": string("emerg, alert, crit, err, warn, notice, info, debug (comma list ok)"), "since": string("Like '1 hour ago'"), "grep": string("Only lines with this word"), "lines": integer("Last N lines (default 80)")}),
        _tool("system.kernel", "Kernel version and boot parameters.", t.kernel),
        _tool("system.drivers", "Which driver each PCI device uses (lspci -k) and the USB tree (lsusb -t).", t.drivers),
        _tool("system.hardware", "CPU, RAM and GPU: model, load and memory use.", t.hardware),
        _tool("system.temperatures", "How hot the laptop is: CPU, GPU and other sensors, and fan speeds. Use for 'how hot is my laptop'.", t.temperatures),
        _tool("system.processes", "Top processes by cpu, ram or gpu. Use for 'what is using my CPU'.", t.processes, {"sort": _p("string", "cpu, ram or gpu", enum=["cpu", "ram", "gpu"]), "limit": integer("How many (default 10)")}),
        _tool("system.kill", "Stop a process by pid or exact name (also root-owned ones with root=true). Asks first.", t.kill,
              {"pid": integer("Process id"), "name": string("Exact process name"), "signal": string("TERM (default) or KILL, HUP, INT, STOP, CONT"), "root": boolean("Use root rights")}, [], D, ["write", "process"]),
        _tool("system.renice", "Change a process's priority (-20 high to 19 low). Asks first.", t.renice, {"pid": integer("Process id"), "priority": integer("-20 to 19")}, ["pid", "priority"], M, ["write", "process"]),
        _tool("system.limit", "Limit CPU or RAM: of a running process (pid) through its systemd unit, or start a command inside a limited scope. Asks first.", t.limit,
              {"pid": integer("Running process"), "command": string("Or a command to start under limits"), "cpu_percent": integer("CPU cap, 100 = one core"), "memory_mb": integer("Memory cap in MB")}, [], M, ["write", "process"]),
        _tool("system.who_uses", "What is using a file or a network port (lsof, fuser, ss).", t.who_uses, {"path": string("Full file path"), "port": integer("Port number")}),
        _tool("system.service_status", "Is a systemd service running and enabled.", t.service_status, {"name": unit, "user": user}, ["name"]),
        _tool("system.service_control", "Start, stop, restart, reload, enable, disable, mask or unmask a systemd service. Asks first.", t.service_control,
              {"name": unit, "action": string("start, stop, restart, reload, enable, disable, mask, unmask"), "user": user}, ["name", "action"], D, ["write", "root"]),
        _tool("system.service_logs", "Recent journal lines of a service (journalctl -u).", t.service_logs, {"name": unit, "lines": integer("How many (default 50)"), "since": string("Like '1 hour ago'"), "user": user}, ["name"]),
        _tool("system.failed_units", "Services that failed, system and user. Use for 'is anything failing'.", t.failed_units),
        _tool("system.boot_time", "How long boot took and the slowest services.", t.boot_time),
        _tool("system.timers", "Scheduled systemd timers.", t.timers),
        _tool("system.pkg_search", "Search apt, snap, flatpak, pip or npm for a package.", t.pkg_search, {"query": string("What to search"), "manager": manager}, ["query"]),
        _tool("system.pkg_install", "Install a package with apt, snap, flatpak, pip or npm (global). Asks first.", t.pkg_install, {"name": pkg, "manager": manager}, ["name"], D, ["write", "root", "network"]),
        _tool("system.pkg_remove", "Uninstall a package. Asks first.", t.pkg_remove, {"name": pkg, "manager": manager, "purge": boolean("apt only: also delete its settings")}, ["name"], D, ["write", "root"]),
        _tool("system.pkg_upgrade_all", "Update the whole computer: apt, snap and flatpak. Use for 'update my laptop'. Asks first.", t.pkg_upgrade_all, {"manager": string("all (default), apt, snap or flatpak")}, [], D, ["write", "root", "network"]),
        _tool("system.pkg_held", "Packages held back and packages that can be upgraded.", t.pkg_held),
        _tool("system.pkg_autoremove", "Remove apt packages nothing needs any more. Asks first.", t.pkg_autoremove, {}, [], D, ["write", "root"]),
        _tool("system.disks", "Disks and partitions (lsblk): size, type, filesystem, where mounted.", t.disks),
        _tool("system.disk_usage", "How much disk is left on each volume. Use for 'how much disk is left'.", t.disk_usage),
        _tool("system.mount", "Mount a device at a folder. Asks first.", t.mount, {"device": dev, "mountpoint": string("Full path of the folder"), "options": string("Mount options like ro")}, ["device", "mountpoint"], M, ["write", "root"]),
        _tool("system.unmount", "Unmount a folder or device. Asks first.", t.unmount, {"target": string("Mount point or device")}, ["target"], M, ["write", "root"]),
        _tool("system.disk_health", "SMART health and temperature of each disk (needs smartmontools).", t.disk_health),
        _tool("system.disk_format", "Format a device with a new filesystem: ERASES EVERYTHING on it. Needs explicit approval and the device repeated as confirm_device; refuses anything mounted.", t.disk_format,
              {"device": dev, "filesystem": string("ext4, xfs, btrfs, vfat, exfat or ntfs"), "confirm_device": string("The same device path again"), "label": string("Volume label")}, ["device", "filesystem", "confirm_device"], D, ["write", "root", "destructive"]),
        _tool("system.disk_partition", "Make a new partition table or add a partition: ERASES the disk's layout. Explicit approval, confirm_device, and the disk must not be mounted.", t.disk_partition,
              {"device": dev, "action": string("new_table or add"), "confirm_device": string("The same device path again"), "start": string("Start like 1MiB"), "end": string("End like 100%"), "filesystem": string("ext4, xfs, btrfs, fat32 or ntfs"), "table": string("gpt or msdos")},
              ["device", "action", "confirm_device"], D, ["write", "root", "destructive"]),
        _tool("system.firewall_status", "Firewall state and rules: ufw, else nftables.", t.firewall_status),
        _tool("system.firewall_rule", "Allow or deny a port in the firewall (ufw), or delete such a rule. Asks first.", t.firewall_rule,
              {"action": string("allow, deny, delete_allow or delete_deny"), "port": string("Port like 8080 or 8000:8010"), "protocol": string("tcp (default) or udp"), "source": string("Only from this address")}, ["action", "port"], D, ["write", "root", "network"]),
        _tool("system.hosts", "Read the hosts file.", t.hosts),
        _tool("system.hosts_add", "Add a name to the hosts file. Asks first.", t.hosts_add, {"address": string("IP address"), "hostname": string("Name")}, ["address", "hostname"], D, ["write", "root"]),
        _tool("system.dns", "The DNS servers in use.", t.dns),
        _tool("system.routes", "Network routes and interface addresses.", t.routes),
        _tool("system.interface", "Bring a network interface up or down. Asks first.", t.interface, {"name": string("Interface like wlp2s0"), "state": string("up or down")}, ["name", "state"], D, ["write", "root", "network"]),
        _tool("system.power_profile", "The current power profile (power-saver, balanced or performance).", lambda: t.power_profile("")),
        _tool("system.power_profile_set", "Set the power profile: power-saver, balanced or performance. Asks first.", t.power_profile, {"profile": string("power-saver, balanced or performance")}, ["profile"], M, ["write"]),
        _tool("system.power_action", "Suspend, hibernate, reboot or shut down. Asks first.", t.power_action, {"action": string("suspend, hibernate, reboot or shutdown")}, ["action"], D, ["write", "root", "power"]),
        _tool("system.battery_health", "How worn the battery is: percent of new capacity and charge cycles.", t.battery_health),
        _tool("system.firmware_updates", "List available firmware updates (fwupd). Only lists.", t.firmware_updates),
        _tool("system.firmware_install", "Install the available firmware updates. Asks first.", t.firmware_install, {}, [], D, ["write", "root"]),
        _tool("system.users", "Users and groups on this computer.", t.users),
        _tool("system.add_to_group", "Add a user (default: the current one) to a group. Asks first.", t.add_to_group, {"group": string("Group name"), "user": string("User, default the current one")}, ["group"], D, ["write", "root"]),
        _tool("system.last_logins", "Recent logins.", t.last_logins, {"limit": integer("How many (default 10)")}),
    ]

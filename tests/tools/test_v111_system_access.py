import pytest

from riya.tools.builtin.sysaccess import FIX_SUDO, Runner, SystemAccessError, SystemTools, create_system_access_tools
from riya.tools.safety import RiskLevel, risk_of
from riya.wake.intents import match


class Fake(Runner):
    """Scripted commands: the first rule whose words are all in the command wins. Nothing real runs."""

    def __init__(self, rules=None, have=None, root_ok=True):
        self.rules = rules or {}
        self.have = have if have is not None else {"sudo", "sensors", "nvidia-smi", "smartctl", "ufw", "nft", "parted", "upower", "fwupdmgr", "powerprofilesctl", "apt-get", "snap", "flatpak", "npm", "pip3", "mkfs.ext4", "dmesg"}
        self.root_ok = root_ok
        self.calls = []

    def which(self, name):
        return f"/usr/bin/{name}" if name in self.have else None

    def euid(self):
        return 1000

    def run(self, argv, timeout=30, root=False, stdin=None):
        self.calls.append({"argv": list(argv), "root": root, "stdin": stdin})

        if root and not self.root_ok:
            raise SystemAccessError(FIX_SUDO)

        line = " ".join(argv)

        for words, out in self.rules.items():
            if all(w in line for w in words.split("|")):
                code, text = out if isinstance(out, tuple) else (0, out)

                return {"exit_code": code, "stdout": text, "stderr": "" if code == 0 else text, "truncated": False}

        return {"exit_code": 0, "stdout": "", "stderr": "", "truncated": False}


def tools(rules=None, **kw):
    f = Fake(rules, **kw)

    return SystemTools(f, system="Linux"), f


def test_every_tool_declares_risk_and_changes_ask():
    by = {t.name: t for t in create_system_access_tools(SystemTools(Fake(), system="Linux"))}
    assert len(by) >= 50 and all(n.startswith("system.") for n in by)

    for n in ("system.root_run", "system.disk_format", "system.disk_partition", "system.kill", "system.pkg_install", "system.pkg_remove", "system.power_action", "system.module_unload", "system.service_control", "system.firmware_install"):
        assert risk_of(by[n]) == RiskLevel.DANGEROUS, n

    for n in ("system.sysctl_set", "system.module_load", "system.mount", "system.renice", "system.power_profile_set"):
        assert risk_of(by[n]) == RiskLevel.MODERATE, n

    for n in ("system.temperatures", "system.processes", "system.dmesg", "system.failed_units", "system.modules", "system.disk_health", "system.firewall_status", "system.access_check"):
        assert risk_of(by[n]) == RiskLevel.SAFE, n


def test_root_run_uses_root_and_refuses_never_allowed():
    t, f = tools({"apt-get": "ok"})
    assert t.root_run("apt-get update")["stdout"] == "ok"
    assert f.calls[-1]["root"] and f.calls[-1]["argv"] == ["apt-get", "update"]

    with pytest.raises(SystemAccessError, match="never allowed"):
        t.root_run("mkfs.ext4 /dev/sda1")

    with pytest.raises(SystemAccessError, match="never allowed"):
        t.root_run("rm -rf /", shell=True)


def test_sudo_needing_a_password_is_plain_not_a_hang():
    t, _ = tools(root_ok=False)

    with pytest.raises(SystemAccessError, match="riya-full-access"):
        t.root_run("ls /root")

    with pytest.raises(SystemAccessError, match="riya-full-access"):
        t.module_load("loop")


def test_runner_reports_password_prompt(monkeypatch):
    import subprocess

    class Done:
        returncode, stdout, stderr = 1, "", "sudo: a password is required"

    seen = {}

    def fake_run(argv, **kw):
        seen.update(argv=argv, kw=kw)

        return Done()

    monkeypatch.setattr(subprocess, "run", fake_run)
    r = Runner()
    monkeypatch.setattr(r, "which", lambda n: "/usr/bin/" + n)
    monkeypatch.setattr(r, "euid", lambda: 1000)

    with pytest.raises(SystemAccessError, match="passwordless sudo"):
        r.run(["true"], root=True)

    assert seen["argv"][:2] == ["sudo", "-n"] and seen["kw"]["stdin"] == subprocess.DEVNULL


def test_access_check_names_fix(monkeypatch):
    t, _ = tools(root_ok=False)
    out = t.access_check()
    assert out["items"]["sudo_without_password"] == {"ok": False, "fix": "Run 'riya-full-access' once."}
    assert "riya-full-access" in out["summary"]
    ok, _ = tools()
    assert ok.access_check()["items"]["sudo_without_password"]["ok"] is True


def test_not_on_this_system():
    t = SystemTools(Fake(), system="Windows")

    for call in (t.modules, t.kernel, t.failed_units, t.firewall_status, t.pkg_held):
        with pytest.raises(SystemAccessError, match="not available on this system"):
            call()

    assert t.access_check()["items"] == {}


def test_modules_and_info():
    t, f = tools({"lsmod": "Module Size Used by\nsnd_hda 1000 2 a,b\nloop 20 0\n", "modinfo": "filename: /x/loop.ko\ndescription: Loopback\nlicense: GPL\n"})
    assert t.modules("snd")["count"] == 1
    info = t.module_info("loop")
    assert info["loaded"] and info["info"]["description"] == "Loopback"
    t.module_unload("loop")
    assert f.calls[-1] == {"argv": ["modprobe", "-r", "loop"], "root": True, "stdin": None}

    with pytest.raises(SystemAccessError):
        t.module_load("-r evil")


def test_sysctl_set_persist():
    t, f = tools({"sysctl|-n": "60\n"})
    assert t.sysctl_get("vm.swappiness")["value"] == "60"
    assert t.sysctl_set("vm.swappiness", "60")["value"] == "60"
    assert ["sysctl", "-w", "vm.swappiness=60"] in [c["argv"] for c in f.calls if c["root"]]
    t.sysctl_persist("vm.swappiness", "60")
    tee = next(c for c in f.calls if c["argv"][:1] == ["tee"])
    assert tee["root"] and "vm.swappiness = 60" in tee["stdin"] and tee["argv"][1] == "/etc/sysctl.d/90-riya.conf"

    with pytest.raises(SystemAccessError):
        t.sysctl_set("vm.swappiness", "1; rm -rf /")


def test_dmesg_filters_and_falls_back_to_root():
    t, f = tools({"dmesg": "[a] usb error one\n[b] nvme fine\n[c] usb error two\n"})
    out = t.dmesg(level="err,warn", grep="USB", lines=10)
    assert out["count"] == 2 and ["dmesg", "-T", "-l", "err,warn"] == f.calls[0]["argv"]

    with pytest.raises(SystemAccessError):
        t.dmesg(level="bogus")

    denied = Fake({"dmesg": (1, "read kernel buffer failed: Operation not permitted")})
    t2 = SystemTools(denied, system="Linux")

    with pytest.raises(SystemAccessError, match="riya-full-access"):
        t2.dmesg()

    assert denied.calls[-1]["root"] is True


def test_temperatures_and_drivers_and_hardware():
    sensors = "coretemp-isa-0000\nPackage id 0:  +61.0°C  (high = +100.0°C)\nfan1:  2400 RPM\n"
    t, _ = tools({"sensors": sensors, "nvidia-smi|utilization.gpu": "RTX 3050, 500, 4096, 12, 48\n", "nvidia-smi|--query-gpu=temperature.gpu": "48\n",
                  "lspci": "00:02.0 VGA compatible controller: Intel\n\tKernel driver in use: i915\n\tKernel modules: i915\n01:00.0 3D controller: NVIDIA\n"})
    temp = t.temperatures()
    assert "CPU is at 61 degrees" in temp["summary"] and temp["fans"][0]["rpm"] == 2400 and temp["gpu"] == 48
    drv = t.drivers()
    assert drv["pci"][0]["driver"] == "i915" and "1 of 2" in drv["summary"]
    assert "RTX 3050" in t.hardware()["summary"]


def test_no_sensors_message(monkeypatch):
    import psutil

    monkeypatch.setattr(psutil, "sensors_temperatures", lambda: {}, raising=False)
    t, _ = tools(have={"sudo"})

    with pytest.raises(SystemAccessError, match="lm-sensors"):
        t.temperatures()


def test_processes_and_kill():
    t, f = tools({"nvidia-smi": "123, ollama, 2000\n456, chrome, 300\n"})
    assert t.processes("gpu")["processes"][0]["name"] == "ollama"
    assert t.processes("ram", 3)["processes"]
    t.kill(pid=4242, signal="KILL", root=True)
    assert f.calls[-1] == {"argv": ["kill", "-KILL", "4242"], "root": True, "stdin": None}
    t.kill(name="chrome")
    assert f.calls[-1]["argv"] == ["pkill", "-TERM", "-x", "chrome"] and not f.calls[-1]["root"]

    for bad in ({"pid": 1}, {"name": "sshd"}, {}, {"pid": 5, "signal": "BOGUS"}):
        with pytest.raises(SystemAccessError):
            t.kill(**bad)


def test_renice_and_limit_command():
    t, f = tools()
    t.renice(300, 10)
    assert not f.calls[-1]["root"]
    t.renice(300, -5)
    assert f.calls[-1]["root"]
    t.limit(command="sleep 5", cpu_percent=50, memory_mb=256)
    assert f.calls[-1]["argv"][:5] == ["systemd-run", "--user", "--scope", "--quiet", "--property=CPUQuota=50%"]

    with pytest.raises(SystemAccessError):
        t.limit(pid=3)


def test_who_uses_port():
    t, _ = tools({"ss": 'tcp LISTEN 0 4096 *:8080 *:* users:(("riya",pid=77,fd=3))\n'})
    assert "riya (pid 77)" in t.who_uses(port=8080)["summary"]

    with pytest.raises(SystemAccessError):
        t.who_uses(path="relative")


def test_services():
    t, f = tools({"is-active": "active\n", "is-enabled": "enabled\n", "--failed": "foo.service loaded failed failed Foo thing\n", "systemd-analyze|time": "Startup finished in 5s\n", "systemd-analyze|blame": "3s a.service\n"})
    assert t.service_status("ssh")["active"] == "active"
    assert t.failed_units()["failed"][0]["unit"] == "foo.service"
    t.service_control("ssh", "restart")
    assert f.calls[-1] == {"argv": ["systemctl", "restart", "ssh"], "root": True, "stdin": None}
    t.service_control("riya", "stop", user=True)
    assert f.calls[-1]["argv"] == ["systemctl", "--user", "stop", "riya"] and not f.calls[-1]["root"]
    assert t.boot_time()["slowest"] == ["3s a.service"]

    for bad in ("ssh --now", "-x", "a b"):
        with pytest.raises(SystemAccessError):
            t.service_control(bad, "stop")

    with pytest.raises(SystemAccessError):
        t.service_control("ssh", "explode")


def test_packages():
    t, f = tools({"apt-cache": "htop - monitor\n"})
    assert t.pkg_search("htop")["results"]
    t.pkg_install("htop")
    assert f.calls[-1] == {"argv": ["apt-get", "install", "-y", "htop"], "root": True, "stdin": None}
    t.pkg_remove("htop", "snap")
    assert f.calls[-1]["argv"] == ["snap", "remove", "htop"]
    t.pkg_install("requests", "pip")
    assert f.calls[-1]["argv"][:3] == ["pip3", "install", "--user"] and not f.calls[-1]["root"]
    t.pkg_upgrade_all()
    roots = [c["argv"][:2] for c in f.calls if c["root"]]
    assert ["apt-get", "update"] in roots and ["snap", "refresh"] in roots and ["flatpak", "update"] in roots

    for call in (lambda: t.pkg_install("--bad"), lambda: t.pkg_install("x", "brew"), lambda: t.pkg_upgrade_all("pip")):
        with pytest.raises(SystemAccessError):
            call()


def test_disks_and_health():
    lsblk = '{"blockdevices":[{"name":"sda","size":"500G","type":"disk","mountpoints":[null],"children":[{"name":"sda1","type":"part","mountpoints":["/"]}]},{"name":"sdb","size":"8G","type":"disk","mountpoints":[null]}]}'
    smart = "SMART overall-health self-assessment test result: PASSED\n194 Temperature_Celsius 0x0022 100 100 000 Old_age Always - 34\n"
    t, f = tools({"lsblk|/dev/sda": lsblk, "lsblk|/dev/sdb": '{"blockdevices":[{"name":"sdb","type":"disk","mountpoints":[null]}]}', "lsblk": lsblk, "--scan": "/dev/sda -d sat\n", "-H": smart})
    assert "sda 500G" in t.disks()["summary"]
    assert "PASSED" in t.disk_health()["summary"]

    with pytest.raises(SystemAccessError, match="mounted"):
        t.disk_format("/dev/sda", "ext4", "/dev/sda")

    with pytest.raises(SystemAccessError, match="confirm_device"):
        t.disk_format("/dev/sdb", "ext4", "")

    t.disk_format("/dev/sdb", "ext4", "/dev/sdb", label="data")
    assert f.calls[-1] == {"argv": ["mkfs.ext4", "-F", "-L", "data", "/dev/sdb"], "root": True, "stdin": None}
    t.disk_partition("/dev/sdb", "new_table", "/dev/sdb")
    assert f.calls[-1]["argv"] == ["parted", "-s", "/dev/sdb", "mklabel", "gpt"]

    with pytest.raises(SystemAccessError):
        t.disk_format("/dev/sdb", "zfs", "/dev/sdb")

    with pytest.raises(SystemAccessError):
        t.unmount("/")


def test_disk_usage_has_free_space():
    t, _ = tools()
    assert "GB free" in t.disk_usage()["summary"]


def test_firewall():
    t, f = tools({"ufw|status": "Status: active\n22/tcp ALLOW IN Anywhere\n"})
    assert t.firewall_status()["state"] == "active"
    t.firewall_rule("allow", "8080")
    assert f.calls[-1]["argv"] == ["ufw", "allow", "8080/tcp"]
    t.firewall_rule("delete_allow", "8080", "udp", "10.0.0.0/24")
    assert f.calls[-1]["argv"][:3] == ["ufw", "delete", "allow"]

    for bad in (("allow", "80; ls"), ("open", "80")):
        with pytest.raises(SystemAccessError):
            t.firewall_rule(*bad)

    n, _ = tools({"nft": "table inet filter {\n}\n"}, have={"sudo", "nft"})
    assert n.firewall_status()["backend"] == "nftables"


def test_hosts_dns_routes_interface():
    t, f = tools({"ip|route": "default via 192.168.1.1 dev wlp2s0\n", "resolvectl": "DNS Servers: 1.1.1.1 9.9.9.9\n"}, have={"sudo", "resolvectl"})
    assert "default via" in t.routes()["summary"]
    assert t.dns()["servers"] == ["1.1.1.1", "9.9.9.9"]
    t.interface("wlp2s0", "down")
    assert f.calls[-1]["argv"] == ["ip", "link", "set", "wlp2s0", "down"] and f.calls[-1]["root"]

    for call in (lambda: t.interface("wlp2s0", "sideways"), lambda: t.hosts_add("nope", "x"), lambda: t.hosts_add("1.2.3.4", "bad name")):
        with pytest.raises(SystemAccessError):
            call()

    assert "entries" in t.hosts()["summary"]


def test_power_battery_firmware():
    t, f = tools({"powerprofilesctl|get": "balanced\n", "upower|-e": "/org/x/battery_BAT0\n", "upower|-i": "capacity:  87.5%\ncharge-cycles: 212\n",
                  "fwupdmgr|get-updates": (2, "No updates available\n")})
    assert t.power_profile()["profile"] == "balanced"
    t.power_profile("performance")
    assert ["powerprofilesctl", "set", "performance"] == f.calls[-2]["argv"]
    assert "87.5 percent" in t.battery_health()["summary"] and "212" in t.battery_health()["summary"]
    assert t.firmware_updates()["updates"] == []
    t.power_action("suspend")
    assert f.calls[-1] == {"argv": ["systemctl", "suspend"], "root": True, "stdin": None}

    with pytest.raises(SystemAccessError):
        t.power_action("explode")

    t2, f2 = tools({"fwupdmgr|get-updates": "Devices with firmware updates:\nUEFI dbx\n"})
    assert not any(c["root"] for c in f2.calls)
    assert t2.firmware_updates()["updates"] == ["UEFI dbx"] and not any(c["root"] for c in f2.calls)


def test_users_and_groups(monkeypatch):
    t, f = tools({"last": "lakshay tty2 Mon\nwtmp begins\n"})
    files = {"/etc/passwd": "root:x:0:0:root:/root:/bin/bash\nasha:x:1000:1000::/home/asha:/bin/bash\nnobody:x:65534:65534::/:/usr/sbin/nologin\n", "/etc/group": "root:x:0:\nsudo:x:27:asha\n"}
    monkeypatch.setattr(t, "read_file", lambda path: files[path])
    monkeypatch.setattr(SystemTools, "group_exists", staticmethod(lambda name: name in ("root", "sudo")))
    assert [u["name"] for u in t.users()["users"]] == ["root", "asha"] and t.users()["groups"][0]["members"] == ["asha"]
    assert t.last_logins()["logins"] == ["lakshay tty2 Mon"]
    t.add_to_group("root", "someone")
    assert f.calls[-1]["argv"] == ["usermod", "-aG", "root", "someone"] and f.calls[-1]["root"]

    with pytest.raises(SystemAccessError):
        t.add_to_group("nosuchgroup_zz")


@pytest.mark.parametrize("text,name", [
    ("how hot is my laptop", "temperature"), ("what's using my cpu", "top processes"), ("what is using my memory", "top processes"),
    ("is anything failing", "failed services"), ("how much disk is left", "disk space"), ("update my laptop", "update laptop"), ("any kernel errors", "kernel errors"),
])
def test_voice_shortcuts(text, name):
    intent = match(text, system="Linux")
    assert intent is not None and intent.name == name
    assert intent.changes == (name == "update laptop")


def test_voice_answers_use_the_tools():
    calls = []

    def run(tool, args):
        calls.append((tool, args))

        return {"summary": "fine", "message": "Updated everything with apt."}

    assert match("how hot is my laptop", system="Linux").run(run) == "fine"
    assert match("what's using my gpu", system="Linux").run(run) == "fine"
    assert match("update my laptop", system="Linux").run(run).startswith("Updated")
    assert [c[0] for c in calls] == ["system.temperatures", "system.processes", "system.pkg_upgrade_all"] and calls[1][1]["sort"] == "gpu"

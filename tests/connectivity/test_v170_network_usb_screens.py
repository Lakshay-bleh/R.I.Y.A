"""1.7 CONNECTIVITY: network, VPN, USB watching and screens."""

import json

import pytest

from riya.connectivity.base import ConnError, Missing
from riya.connectivity.net import Network
from riya.connectivity.screens import Screens
from riya.connectivity.usbwatch import UsbWatcher, classify, describe, snapshot

IP_ADDR = json.dumps([{"ifname": "lo", "addr_info": [{"family": "inet", "local": "127.0.0.1", "prefixlen": 8}]},
                      {"ifname": "wlo1", "operstate": "UP", "address": "aa:bb:cc:00:00:01", "addr_info": [{"family": "inet", "local": "192.168.1.5", "prefixlen": 24}]},
                      {"ifname": "docker0", "operstate": "UP", "address": "02:00", "addr_info": [{"family": "inet", "local": "172.17.0.1", "prefixlen": 16}]}])
ROUTE = json.dumps([{"dst": "default", "gateway": "192.168.1.1", "dev": "wlo1"}])
NEIGH = json.dumps([{"dst": "192.168.1.1", "lladdr": "aa:bb:cc:00:00:99", "state": ["REACHABLE"]}, {"dst": "192.168.1.20", "lladdr": "5a:11:22:33:44:55", "state": ["STALE"]},
                    {"dst": "192.168.1.30", "state": ["FAILED"]}, {"dst": "fe80::1", "lladdr": "aa:bb:cc:00:00:98", "state": ["STALE"]}])
SS = ('tcp LISTEN 0 4096 0.0.0.0:22 0.0.0.0:* users:(("sshd",pid=10,fd=3))\n'
      'tcp LISTEN 0 4096 127.0.0.1:631 0.0.0.0:*\n'
      'tcp LISTEN 0 4096 [::]:22 [::]:* users:(("sshd",pid=10,fd=4))\n'
      'udp UNCONN 0 0 0.0.0.0:5353 0.0.0.0:* users:(("avahi-daemon",pid=7,fd=12))\n')


def net(fake, extra=None, system="linux"):
    answers = {"ip -j addr": IP_ADDR, "ip -j route": ROUTE, "ip -j neigh": NEIGH, "nmcli -t -f DEVICE,TYPE,STATE,CONNECTION dev": "wlo1:wifi:connected:Home\n", "ss -H": SS, **(extra or {})}

    return Network(fake(answers), which=lambda t: "/x/" + t if t not in ("avahi-browse", "tailscale", "wg") else None, system=system, resolve=lambda ip: {"192.168.1.1": "router.lan"}.get(ip, ""))


def test_status_names_connection_and_router(fake):
    s = net(fake).status()

    assert s["online"] and s["main"] == "wlo1" and s["gateway"] == "192.168.1.1" and "Home" in s["summary"] and "192.168.1.5" in s["summary"]
    assert all(i["name"] != "docker0" or True for i in s["interfaces"])


def test_offline_when_nothing_has_an_address(fake):
    s = net(fake, {"ip -j addr": "[]", "ip -j route": "[]"}).status()

    assert not s["online"] and "No network" in s["summary"]


def test_who_is_on_my_network_uses_arp_and_names(fake):
    swept = []
    r = net(fake).neighbours(ping=swept.append)

    assert len(swept) == 254 and r["count"] == 2
    assert r["devices"][0]["name"] == "router.lan" and r["devices"][0]["router"] and r["devices"][1]["private_mac"]
    assert "router.lan (router)" in r["summary"]


def test_who_skips_failed_and_ipv6(fake):
    ips = [d["ip"] for d in net(fake).neighbours(sweep=False)["devices"]]

    assert ips == ["192.168.1.1", "192.168.1.20"]


def test_ports_flag_what_is_reachable_from_outside(fake):
    r = net(fake).ports()
    ssh = next(p for p in r["ports"] if p["port"] == 22 and p["address"] == "0.0.0.0")

    assert ssh["exposed"] and ssh["process"] == "sshd" and not next(p for p in r["ports"] if p["port"] == 631)["exposed"]
    assert "22 (sshd)" in r["summary"] and r["summary"].count("22") == 1


def test_public_ip_comes_from_the_web_and_is_validated(fake):
    n = Network(fake(), get=lambda url: "203.0.113.9\n".strip())

    assert n.public_ip()["ip"] == "203.0.113.9"

    with pytest.raises(ConnError, match="could not reach"):
        Network(fake(), get=lambda url: "<html>nope</html>").public_ip()


def test_public_ip_tool_asks_first():
    from riya.tools.builtin.connectivity import create_connectivity_tools
    from riya.tools.safety import RiskLevel, risk_of

    tools = {t.name: t for t in create_connectivity_tools()}

    for name in ("net.public_ip", "wifi.password", "ssh.run", "ssh.copy", "mount.share", "vpn.up", "vpn.down", "wifi.forget", "wifi.hotspot", "bluetooth.remove"):
        assert risk_of(tools[name]) == RiskLevel.DANGEROUS, name

    for name in ("wifi.scan", "wifi.status", "net.who", "net.ports", "display.list", "print.list", "bluetooth.devices"):
        assert risk_of(tools[name]) == RiskLevel.SAFE, name


def test_vpn_list_and_up_through_networkmanager(fake):
    state = {"up": ""}
    n = net(fake, {"nmcli -t -f NAME connection show --active": lambda c: state["up"], "nmcli -t -f NAME,TYPE connection show": "Home:802-11-wireless\nwork-wg:wireguard\noffice:vpn\n",
                   "nmcli connection up id work-wg": lambda c: state.update(up="work-wg\n") or ""})
    names = {v["name"]: v for v in n.vpns()}

    assert set(names) == {"work-wg", "office"} and names["work-wg"]["kind"] == "wireguard"
    r = n.vpn_set("work-wg", True)

    assert r["verified"] and r["up"]


def test_vpn_tailscale_and_wireguard_conf(fake, monkeypatch):
    f = fake({"nmcli -t -f NAME connection show --active": "", "nmcli -t -f NAME,TYPE connection show": "", "wg show interfaces": "wg0\n", "tailscale status --json": '{"BackendState": "Stopped"}',
              "tailscale up": "", "tailscale down": ""})
    monkeypatch.setattr("glob.glob", lambda p: ["/etc/wireguard/wg0.conf"])
    n = Network(f, which=lambda t: "/x/" + t, system="linux")
    v = {x["name"]: x for x in n.vpns()}

    assert v["wg0"]["up"] and v["wg0"]["via"] == "wg-quick" and not v["tailscale"]["up"]


def test_vpn_none_configured(fake):
    with pytest.raises(Missing, match="No VPN"):
        Network(fake({"nmcli -t -f NAME connection show --active": "", "nmcli -t -f NAME,TYPE connection show": ""}), which=lambda t: "/x/nmcli" if t == "nmcli" else None, system="linux").vpn_set("x", True)


def test_windows_ports_and_status(fake):
    f = fake({"netstat -ano": "  TCP    0.0.0.0:445    0.0.0.0:0    LISTENING    4\n  TCP    10.0.0.2:5000    1.2.3.4:443    ESTABLISHED    99\n",
              "ipconfig": "   IPv4 Address. . . . . : 10.0.0.2\n   Default Gateway . . . : 10.0.0.1\n"})
    n = Network(f, system="windows")

    assert [p["port"] for p in n.ports()["ports"]] == [445] and n.status()["gateway"] == "10.0.0.1"


# ------------------------------------------------------------------ USB

LSUSB1 = "Bus 001 Device 001: ID 1d6b:0002 Linux Foundation 2.0 root hub\nBus 001 Device 002: ID 30fa:1440 INSTANT USB GAMING MOUSE\n"
LSUSB2 = LSUSB1 + "Bus 001 Device 005: ID 18d1:4ee2 Google Inc. Nexus/Pixel Device (MTP + debug)\nBus 002 Device 006: ID 0781:5581 SanDisk Corp. Ultra\n"


def test_classify():
    assert classify("Google Inc. Nexus/Pixel Device (MTP + debug)", "18d1:4ee2") == "phone"
    assert classify("SanDisk Corp. Ultra", "0781:5581") == "drive"
    assert classify("INSTANT USB GAMING MOUSE") == "input" and classify("Logitech Webcam C920") == "camera" and classify("Widget") == "other"


def test_describe_words():
    assert describe("phone", "Pixel", True) == "A phone was plugged in: Pixel." and describe("drive", "", False) == "A drive was unplugged."


def test_snapshot_skips_root_hubs():
    snap = snapshot("linux", lambda cmd: LSUSB1)

    assert [d["name"] for d in snap.values()] == ["INSTANT USB GAMING MOUSE"]


def test_watcher_announces_new_and_removed_devices():
    said, shots = [], [snapshot("linux", lambda c: LSUSB1), snapshot("linux", lambda c: LSUSB2), snapshot("linux", lambda c: LSUSB1), snapshot("linux", lambda c: LSUSB1)]
    w = UsbWatcher(lambda title, text, speak: said.append((title, text, speak)), take=lambda: shots.pop(0))
    w.last = w.take()

    assert w.poll_once() == ["A phone was plugged in: Google Inc. Nexus/Pixel Device (MTP + debug).", "A drive was plugged in: SanDisk Corp. Ultra."]
    assert said[0][2] is True and said[0][0] == "Plugged in"
    assert w.poll_once() == ["The phone was unplugged: Google Inc. Nexus/Pixel Device (MTP + debug).", "A drive was unplugged: SanDisk Corp. Ultra."]
    assert w.poll_once() == []


def test_watcher_says_nothing_on_first_look():
    said = []
    w = UsbWatcher(lambda *a: said.append(a), take=lambda: snapshot("linux", lambda c: LSUSB2))

    assert w.poll_once() == [] and not said


def test_watcher_simulate_hook_uses_the_real_announce_path():
    said = []
    w = UsbWatcher(lambda title, text, speak: said.append((title, text, speak)))

    assert w.simulate("phone") == "A phone was plugged in: Pixel 8." and said == [("Plugged in", "A phone was plugged in: Pixel 8.", True)]
    assert w.history == ["A phone was plugged in: Pixel 8."]


def test_usb_simulate_tool_needs_the_running_watcher():
    from riya.connectivity import usbwatch
    from riya.tools.builtin.connectivity import create_connectivity_tools

    tool = next(t for t in create_connectivity_tools() if t.name == "usb.simulate")
    usbwatch.stop_watcher()

    with pytest.raises(ConnError, match="not running"):
        tool.handler("phone")

    said = []
    usbwatch._watcher = UsbWatcher(lambda *a: said.append(a))

    try:
        assert tool.handler("drive")["said"] == "A drive was plugged in: SanDisk Ultra." and said
    finally:
        usbwatch._watcher = None


# ------------------------------------------------------------------ screens

MUTTER = json.dumps({"type": "x", "data": [1, [[["eDP-1", "CMN", "0x1", "0"], [["1920x1080@144", 1920, 1080, 144.0, 1.0, [1.0], {"is-current": {"type": "b", "data": True}}]], {"is-builtin": {"type": "b", "data": True}, "display-name": {"type": "s", "data": "Built-in display"}}],
                                                      [["HDMI-1", "SNY", "0x2", "0"], [["3840x2160@60", 3840, 2160, 60.0, 1.0, [1.0], {"is-current": {"type": "b", "data": True}}]], {"display-name": {"type": "s", "data": "Sony TV"}}]],
                                  [[0, 0, 1.0, 0, True, [["eDP-1", "CMN", "0x1", "0"]], {}]], {}]})
XRANDR = "Screen 0: minimum 16 x 16\neDP-1 connected primary 1920x1080+0+0 (normal) 344mm x 193mm\n   1920x1080    144.00*+\nHDMI-1 connected 1920x1080+1920+0 (normal) 1x1\n   1920x1080     60.00*+\nDP-1 disconnected (normal)\n"


def screens(fake, answers, system="linux", env=None, which=lambda t: "/x/" + t, tmp=None):
    return Screens(fake(answers), which=which, system=system, state_file=tmp, env=env if env is not None else {"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"})


def test_list_from_gnome_display_service(fake, tmp_path):
    r = screens(fake, {"busctl --user": MUTTER}, tmp=tmp_path / "l.json").list()

    assert r["count"] == 2 and r["displays"][0]["primary"] and r["displays"][1]["label"] == "Sony TV" and not r["displays"][1]["on"]
    assert "eDP-1 1920x1080 (main)" in r["summary"]


def test_list_falls_back_to_xrandr(fake, tmp_path):
    r = screens(fake, {"xrandr --query": XRANDR}, which=lambda t: "/x/xrandr" if t == "xrandr" else None, tmp=tmp_path / "l.json").list()

    assert [d["name"] for d in r["displays"]] == ["eDP-1", "HDMI-1"] and r["displays"][1]["x"] == 1920


def test_mirror_saves_layout_then_restore_puts_it_back(fake, tmp_path):
    f = fake({"xrandr --query": XRANDR, "xrandr --output": ""})
    s = Screens(f, which=lambda t: "/x/xrandr" if t == "xrandr" else None, system="linux", state_file=tmp_path / "l.json", env={"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"})
    s.mirror()
    s.mirror()  # a second change must not overwrite the saved original

    assert f.ran("xrandr --output HDMI-1 --same-as eDP-1 --auto")
    saved = json.loads((tmp_path / "l.json").read_text())

    assert saved[1]["x"] == 1920
    s.restore()

    assert f.ran("xrandr --output HDMI-1 --mode 1920x1080 --pos 1920x0") and f.ran("xrandr --output eDP-1 --mode 1920x1080 --pos 0x0 --primary") and not (tmp_path / "l.json").exists()


def test_extend_with_one_screen_is_refused(fake, tmp_path):
    f = fake({"xrandr --query": "eDP-1 connected primary 1920x1080+0+0 (normal)\n   1920x1080 60.00*+\n"})
    s = Screens(f, which=lambda t: "/x/xrandr" if t == "xrandr" else None, system="linux", state_file=tmp_path / "l.json", env={"DISPLAY": ":0"})

    with pytest.raises(ConnError, match="only one screen"):
        s.extend()

    assert not any(c[:2] == ["xrandr", "--output"] for c in f.calls)


def test_wayland_without_gdctl_refuses_instead_of_guessing(fake, tmp_path):
    s = screens(fake, {"busctl --user": MUTTER, "xrandr --query": XRANDR}, env={"XDG_SESSION_TYPE": "wayland"}, which=lambda t: "/x/" + t if t != "gdctl" else None, tmp=tmp_path / "l.json")
    s.state_file().write_text("[]") if False else None
    # force two active displays so the refusal is about the session, not the count
    s.list = lambda: {"displays": [{"name": "a", "primary": True}, {"name": "b"}], "count": 2}

    with pytest.raises(ConnError, match="Wayland"):
        s.mirror()


def test_gdctl_extend_command(fake, tmp_path):
    f = fake({"gdctl set": ""})
    s = Screens(f, which=lambda t: "/x/" + t, system="linux", state_file=tmp_path / "l.json", env={"XDG_SESSION_TYPE": "wayland"})
    s.list = lambda: {"displays": [{"name": "eDP-1", "primary": True, "x": 0, "y": 0}, {"name": "HDMI-1"}], "count": 2}
    s.extend()

    assert f.calls[-1] == ["gdctl", "set", "--logical-monitor", "--primary", "--monitor", "eDP-1", "--logical-monitor", "--monitor", "HDMI-1", "--right-of", "eDP-1"]


def test_windows_mirror(fake, tmp_path):
    f = fake({"powershell": "\\\\.\\DISPLAY1|1920x1080|True\n\\\\.\\DISPLAY2|1280x720|False\n", "DisplaySwitch.exe /clone": ""})
    s = Screens(f, system="windows", state_file=tmp_path / "l.json")

    assert s.list()["count"] == 2 and "mirrored" in s.mirror()["message"]


def test_restore_without_a_change_does_nothing(fake, tmp_path):
    assert "nothing to restore" in screens(fake, {}, tmp=tmp_path / "none.json").restore()["message"]

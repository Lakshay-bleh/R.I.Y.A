"""Connectivity tools: Wi-Fi, Bluetooth, network and VPN, USB watching, screens, casting, sharing, printing, SSH."""

from __future__ import annotations

from riya.connectivity.base import ConnError
from riya.tools.definition import Tool


def _p(kind: str, description: str) -> dict:
    return {"type": kind, "description": description}


LAN_PREFIXES = ("phone.", "cast.", "share.", "wol.", "ssh.", "mount.", "net.who", "wifi.hotspot")


def _lan(handler):
    """Talking to a TV, the phone or another computer on the home network is what the user asked for: allowed even in offline mode."""

    from functools import wraps

    from riya.local.policy import allow_network

    @wraps(handler)
    def go(*args, **kwargs):
        with allow_network():
            return handler(*args, **kwargs)

    return go


def _tool(name, description, handler, props=None, required=(), risk="safe", caps=("read",), category="connectivity"):
    if name.startswith(LAN_PREFIXES):
        handler = _lan(handler)

    return Tool(
        name=name,
        description=description,
        handler=handler,
        input_schema={"type": "object", "properties": props or {}, "required": list(required)},
        metadata={"version": "1.0.0", "author": "RIYA", "category": category, "tags": ["builtin", category], "capabilities": list(caps),
                  "input_description": ", ".join(props or {}) or "No arguments.", "output_description": "Result of the action.", "risk": risk},
    )


def _summary(result):
    """Tools return plain data; lists get wrapped so every answer is an object with a sentence when there is one."""

    return result


def create_connectivity_tools(wifi=None, bluetooth=None, network=None, screens=None, caster=None, sharing=None) -> list[Tool]:
    from riya.connectivity.bluetooth import Bluetooth
    from riya.connectivity.cast import Caster
    from riya.connectivity.net import Network
    from riya.connectivity.screens import Screens
    from riya.connectivity.share import Sharing
    from riya.connectivity.wifi import Wifi

    w = wifi or Wifi()
    b = bluetooth or Bluetooth()
    n = network or Network()
    s = screens or Screens()
    c = caster or Caster()
    sh = sharing or Sharing()
    name = _p("string", "Name (or part of it)")

    def usb_simulate(kind="phone", device=""):
        from riya.connectivity.usbwatch import get_watcher

        watcher = get_watcher()

        if watcher is None:
            raise ConnError("The USB watcher is not running (it runs inside the daemon).")

        return {"said": watcher.simulate(kind, device)}

    def usb_recent():
        from riya.connectivity.usbwatch import get_watcher, snapshot

        watcher = get_watcher()

        return {"now": [d["name"] for d in snapshot().values()], "announced": watcher.history if watcher else [], "watching": watcher is not None}

    return [
        # Wi-Fi
        _tool("wifi.scan", "List nearby Wi-Fi networks with signal strength and security.", lambda: {"networks": w.scan()}, category="wifi"),
        _tool("wifi.status", "Which Wi-Fi network this computer is on, its signal strength and address.", w.status, category="wifi"),
        _tool("wifi.connect", "Join a Wi-Fi network. If it needs a password you do not have, the answer says needs=password: ask the user and call again with it (it is then kept in the vault).",
              lambda ssid, password=None: w.connect(ssid, password), {"ssid": _p("string", "Network name"), "password": _p("string", "Password, only when it was asked for")}, ["ssid"], "moderate", ["write"], "wifi"),
        _tool("wifi.forget", "Forget a saved Wi-Fi network.", w.forget, {"ssid": _p("string", "Network name")}, ["ssid"], "dangerous", ["write"], "wifi"),
        _tool("wifi.password", "Show the saved Wi-Fi password of the current (or a named) network as text and a QR code others can scan.",
              lambda ssid=None: w.password(ssid), {"ssid": _p("string", "Network name; the current one if empty")}, [], "dangerous", ["read", "secrets"], "wifi"),
        _tool("wifi.hotspot", "Turn this computer's Wi-Fi hotspot on or off. Turning it on stops this computer from using Wi-Fi itself.",
              lambda on, ssid="RIYA-Hotspot", password=None: w.hotspot(bool(on), ssid, password), {"on": {"type": "boolean", "description": "true for on"}, "ssid": _p("string", "Hotspot name"), "password": _p("string", "Hotspot password")},
              ["on"], "dangerous", ["write"], "wifi"),
        _tool("wifi.speed_test", "Measure the download speed and latency with a small download.", w.speed_test, risk="low", category="wifi"),
        # Bluetooth
        _tool("bluetooth.scan", "Look for nearby Bluetooth devices for a few seconds. Does not pair anything.", lambda seconds=8: {"devices": b.scan(int(seconds))}, {"seconds": {"type": "integer", "description": "How long to look"}}, category="bluetooth"),
        _tool("bluetooth.devices", "Known Bluetooth devices, whether connected, and battery.", lambda: {"devices": b.devices()}, category="bluetooth"),
        _tool("bluetooth.battery", "Battery levels of connected Bluetooth devices such as earbuds.", lambda: {"batteries": b.battery()}, category="bluetooth"),
        _tool("bluetooth.pair", "Pair with a Bluetooth device that is in pairing mode and was scanned.", b.pair, {"name": name}, ["name"], "moderate", ["write"], "bluetooth"),
        _tool("bluetooth.connect", "Connect a paired Bluetooth device (earbuds, speaker, ...).", b.connect, {"name": name}, ["name"], "moderate", ["write"], "bluetooth"),
        _tool("bluetooth.disconnect", "Disconnect a Bluetooth device.", b.disconnect, {"name": name}, ["name"], "moderate", ["write"], "bluetooth"),
        _tool("bluetooth.trust", "Trust a Bluetooth device so it may reconnect by itself.", b.trust, {"name": name}, ["name"], "moderate", ["write"], "bluetooth"),
        _tool("bluetooth.remove", "Forget (unpair) a Bluetooth device.", b.remove, {"name": name}, ["name"], "dangerous", ["write"], "bluetooth"),
        _tool("bluetooth.audio", "Connect a Bluetooth device if needed and switch the sound to it.", b.use_for_sound, {"name": name}, ["name"], "moderate", ["write"], "bluetooth"),
        # network
        _tool("net.status", "Is this computer online: connection, address, router.", n.status, category="network"),
        _tool("net.who", "Who is on my network: devices with address, hardware address and name.", n.neighbours, category="network"),
        _tool("net.ports", "Open (listening) ports on this computer and which program holds each.", n.ports, category="network"),
        _tool("net.public_ip", "The public internet address. Reaches out to the internet, so the user is asked first.", n.public_ip, risk="dangerous", caps=("network",), category="network"),
        _tool("vpn.list", "VPNs set up here (WireGuard, OpenVPN, Tailscale) and whether each is up.", lambda: {"vpns": n.vpns()}, category="network"),
        _tool("vpn.up", "Turn a VPN on.", lambda name: n.vpn_set(name, True), {"name": name}, ["name"], "dangerous", ["write", "network"], "network"),
        _tool("vpn.down", "Turn a VPN off.", lambda name: n.vpn_set(name, False), {"name": name}, ["name"], "dangerous", ["write", "network"], "network"),
        # usb
        _tool("usb.recent", "What is plugged in over USB now and what was announced lately.", usb_recent, category="usb"),
        _tool("usb.simulate", "Test the plug-in announcement without any hardware (kind: phone, drive, camera, input).", usb_simulate,
              {"kind": _p("string", "phone, drive, camera or input"), "device": _p("string", "Device name to announce")}, [], "low", ["write"], "usb"),
        # screens and casting
        _tool("display.list", "List the connected screens, their size and which is main.", s.list, category="display"),
        _tool("display.mirror", "Show the same picture on all screens. The old layout is saved; display.restore puts it back.", s.mirror, risk="moderate", caps=("write",), category="display"),
        _tool("display.extend", "Extend the desktop across all screens. The old layout is saved; display.restore puts it back.", s.extend, risk="moderate", caps=("write",), category="display"),
        _tool("display.restore", "Put the screen layout back as it was before display.mirror or display.extend.", s.restore, risk="moderate", caps=("write",), category="display"),
        _tool("cast.devices", "Find TVs and speakers on the network that can be cast to (DLNA, Chromecast).", c.devices, category="cast"),
        _tool("cast.play", "Cast a video or web address (YouTube links work on Chromecast) to a TV or speaker on the network.",
              lambda url, device=None: c.play(url, device), {"url": _p("string", "Video or page address"), "device": _p("string", "TV name; optional when there is one")}, ["url"], "moderate", ["network"], "cast"),
        _tool("cast.stop", "Stop casting on a TV or speaker.", lambda device=None: c.stop(device), {"device": _p("string", "TV name")}, [], "moderate", ["network"], "cast"),
        # sharing
        _tool("share.send", "Send a file, link or text (what='clipboard' sends the clipboard) to the user's phone: KDE Connect, then adb, then a one-hour download link.",
              lambda what, kind="auto", device=None: sh.send(what, kind, device), {"what": _p("string", "A file path, a link, text, or the word clipboard"), "kind": _p("string", "auto, file, link or text"), "device": _p("string", "Phone name")}, ["what"], "moderate", ["write", "network"], "share"),
        _tool("share.receive", "Get the newest file from the phone's Download folder (adb).", lambda device=None, folder=None: sh.receive(device, folder),
              {"device": _p("string", "Phone"), "folder": _p("string", "Where to save it")}, [], "moderate", ["write"], "share"),
        _tool("print.list", "List printers.", sh.printers, category="share"),
        _tool("print.file", "Print a file.", lambda path, printer=None, copies=1: sh.print_file(path, printer, copies),
              {"path": _p("string", "File"), "printer": _p("string", "Printer name; default if empty"), "copies": {"type": "integer", "description": "Copies"}}, ["path"], "moderate", ["write"], "share"),
        _tool("scan.list", "List scanners.", sh.scanners, category="share"),
        _tool("scan.page", "Scan a page to an image file.", lambda path=None, device=None: sh.scan_page(path, device), {"path": _p("string", "Where to save"), "device": _p("string", "Scanner")}, [], "moderate", ["write"], "share"),
        _tool("mount.share", "Mount a network share (smb://host/share, or host:/export for NFS with a mount_point).",
              lambda address, user=None, mount_point=None: sh.mount_share(address, user, mount_point), {"address": _p("string", "smb://host/share or host:/path"), "user": _p("string", "User name"), "mount_point": _p("string", "Folder for NFS")}, ["address"], "dangerous", ["write", "network"], "share"),
        _tool("wol.wake", "Wake a computer by its hardware (MAC) address with Wake-on-LAN.", lambda mac: sh.wake(mac), {"mac": _p("string", "aa:bb:cc:dd:ee:ff")}, ["mac"], "moderate", ["network"], "share"),
        _tool("ssh.hosts", "Saved SSH hosts (and those in ~/.ssh/config).", sh.hosts, category="ssh"),
        _tool("ssh.save", "Save an SSH host under a short name.", lambda name, target, port=22, key=None: sh.save_host(name, target, port, key),
              {"name": _p("string", "Short name"), "target": _p("string", "user@host"), "port": {"type": "integer", "description": "Port"}, "key": _p("string", "Key file")}, ["name", "target"], "low", ["write"], "ssh"),
        _tool("ssh.run", "Run a command on an SSH host (asks first). Uses keys only, never a typed password.", lambda host, command: sh.ssh_run(host, command),
              {"host": _p("string", "Saved name or user@host"), "command": _p("string", "Command to run there")}, ["host", "command"], "dangerous", ["write", "network"], "ssh"),
        _tool("ssh.copy", "Copy a file to or from an SSH host (asks first).", lambda host, source, destination, direction="to": sh.ssh_copy(host, source, destination, direction),
              {"host": _p("string", "Saved name or user@host"), "source": _p("string", "Source path"), "destination": _p("string", "Destination path"), "direction": _p("string", "to or from")}, ["host", "source", "destination"], "dangerous", ["write", "network"], "ssh"),
    ]

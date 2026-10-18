"""Tech in the room that is not behind Home Assistant.

  net.*         find what is on the network, check a host is up
  cast.*        Chromecast / Google TV: play a URL or YouTube, pause, volume
  tv.*          Roku (HTTP) and any HDMI-CEC TV (power, volume, input)
  bluetooth.*   paired devices: list, connect, disconnect, power
  wifi.*        status, networks, connect, radio on/off
  adb.*         Android phones, tablets, Android/Fire TV over USB or Wi-Fi
  ssh.run       another computer (a Raspberry Pi, a server)
  mqtt.*        publish and read messages (ESP32s, Tasmota, Zigbee2MQTT)
  device.http   any gadget with a LAN web API (Shelly, WLED, Hue bridge...)
  print.*       printers
  peripherals.* USB devices, monitors, sound outputs

Everything goes through desktop.run / desktop.have so the platform logic can
be tested without the hardware.
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
import subprocess
import time
import urllib.parse
from pathlib import Path

from riya.tools.builtin import desktop as D
from riya.tools.builtin.helpers import enum, i, make_tool, n, props, s

# ----------------------------------------------------------------------
# network discovery
# ----------------------------------------------------------------------

# A few common prefixes, to turn "a8:42:e3:..." into "Espressif (ESP32/ESP8266)".
OUI = {
    "00:17:88": "Philips Hue", "24:0a:c4": "Espressif (ESP32)", "30:ae:a4": "Espressif (ESP32)",
    "a4:cf:12": "Espressif (ESP32)", "84:0d:8e": "Espressif (ESP8266)", "ec:fa:bc": "Espressif (ESP8266)",
    "b8:27:eb": "Raspberry Pi", "dc:a6:32": "Raspberry Pi", "e4:5f:01": "Raspberry Pi", "d8:3a:dd": "Raspberry Pi",
    "f4:f5:d8": "Google", "3c:5a:b4": "Google", "a4:77:33": "Google", "fc:65:de": "Amazon",
    "44:65:0d": "Amazon", "00:0e:58": "Sonos", "5c:aa:fd": "Sonos", "b8:e9:37": "Sonos",
    "00:09:b0": "Roku", "b0:a7:37": "Roku", "d8:31:34": "Roku", "ac:ae:19": "Roku",
    "fc:f1:36": "Samsung", "8c:79:f5": "Samsung", "00:e0:91": "LG", "a8:23:fe": "LG",
    "ac:bc:32": "Apple", "f0:18:98": "Apple", "3c:07:54": "Apple", "d0:73:d5": "LIFX",
    "68:c6:3a": "Tasmota/Espressif", "50:02:91": "Espressif", "c8:2b:96": "Espressif",
    "7c:df:a1": "Espressif", "44:07:0b": "Google Nest", "18:b4:30": "Nest",
    "e0:76:d0": "Amazon", "ac:84:c6": "TP-Link", "50:c7:bf": "TP-Link", "98:da:c4": "TP-Link",
}

MDNS_TYPES = ["_googlecast._tcp.local.", "_airplay._tcp.local.", "_hap._tcp.local.", "_spotify-connect._tcp.local.",
              "_ipp._tcp.local.", "_esphomelib._tcp.local.", "_hue._tcp.local.", "_raop._tcp.local.",
              "_androidtvremote2._tcp.local.", "_http._tcp.local.", "_sonos._tcp.local."]


def vendor_of(mac: str) -> str:
    return OUI.get(mac.lower()[:8], "")


def parse_neighbours(text: str) -> list[dict]:
    """ARP/neighbour table output from `ip neigh`, `arp -an` or `arp -a`."""

    found = {}

    for line in text.splitlines():
        ip = re.search(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b", line)
        mac = re.search(r"\b([0-9a-f]{1,2}(?:[:-][0-9a-f]{1,2}){5})\b", line, re.I)

        if not ip or not mac or "incomplete" in line.lower() or "FAILED" in line:
            continue

        address = ":".join(part.zfill(2) for part in re.split(r"[:-]", mac.group(1).lower()))

        if address in ("ff:ff:ff:ff:ff:ff",) or ip.group(1).endswith(".255") or ip.group(1).startswith(("224.", "239.")):
            continue

        found[ip.group(1)] = {"ip": ip.group(1), "mac": address, "vendor": vendor_of(address)}

    return list(found.values())


def parse_ssdp(data: bytes) -> dict:
    headers = {}

    for line in data.decode("utf-8", "replace").splitlines()[1:]:
        if ":" in line:
            key, value = line.split(":", 1)
            headers[key.strip().lower()] = value.strip()

    return headers


def ssdp_search(seconds: float = 2.0, target=("239.255.255.250", 1900)) -> list[dict]:
    message = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\n"
               "MX: 1\r\nST: ssdp:all\r\n\r\n").encode()
    found = []

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as sock:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        sock.settimeout(0.3)

        try:
            sock.sendto(message, target)
        except OSError:
            return []

        end = time.time() + seconds

        while time.time() < end:
            try:
                data, (ip, _) = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break

            headers = parse_ssdp(data)
            found.append({"ip": ip, "server": headers.get("server", ""), "type": headers.get("st", ""),
                          "location": headers.get("location", "")})

    return found


def mdns_search(seconds: float = 2.0) -> list[dict]:
    try:
        from zeroconf import ServiceBrowser, Zeroconf
    except ImportError:
        return []

    found = []

    class Listener:
        def add_service(self, zc, kind, name):
            info = zc.get_service_info(kind, name, timeout=1000)

            if info:
                for address in info.parsed_addresses():
                    found.append({"ip": address, "name": name.split(".")[0], "service": kind.split(".")[0].lstrip("_"),
                                  "port": info.port})

        update_service = remove_service = add_service

    zc = Zeroconf()

    try:
        for kind in MDNS_TYPES:
            ServiceBrowser(zc, kind, Listener())

        time.sleep(seconds)
    finally:
        zc.close()

    return found


def net_scan(seconds: float = 3.0) -> list:
    system = D.current_os()
    table = ""

    try:
        if system == "linux" and D.have("ip"):
            table = D.run_ok(["ip", "neigh"])
        else:
            table = D.run_ok(["arp", "-a"] if system == "windows" else ["arp", "-an"])
    except Exception:
        pass

    devices = {d["ip"]: d for d in parse_neighbours(table)}

    for hit in ssdp_search(min(seconds, 4)):
        entry = devices.setdefault(hit["ip"], {"ip": hit["ip"], "mac": "", "vendor": ""})
        entry.setdefault("ssdp", [])
        label = hit["server"] or hit["type"]

        if label and label not in entry["ssdp"]:
            entry["ssdp"].append(label)

    for hit in mdns_search(min(seconds, 4)):
        entry = devices.setdefault(hit["ip"], {"ip": hit["ip"], "mac": "", "vendor": ""})
        entry.setdefault("services", [])
        entry["services"].append(f"{hit['service']}:{hit['name']}")

    return sorted(devices.values(), key=lambda d: tuple(int(x) for x in d["ip"].split(".")))


PROBE_PORTS = (22, 80, 443, 53, 445, 139, 8009, 8060, 5555, 1883, 8123, 62078)


def _tcp_alive(host: str, timeout: float = 0.8) -> bool:
    """Is anything there? An answer of any kind (even 'connection refused')
    means the host is up; only silence means it may not be."""

    import concurrent.futures

    def probe(port: int) -> bool:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except ConnectionRefusedError:
            return True
        except OSError:
            return False

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(PROBE_PORTS)) as pool:
        return any(pool.map(probe, PROBE_PORTS))


def net_ping(host: str) -> dict:
    """Reachability: ICMP ping when the system has it, TCP probes otherwise
    (and as a second opinion, since some devices ignore ICMP)."""

    if not re.fullmatch(r"[A-Za-z0-9][\w.-]*", host):
        raise ValueError("host must be a hostname or IP address")

    system = D.current_os()
    command = (["ping", "-n", "1", "-w", "1500", host] if system == "windows"
               else ["ping", "-c", "1", "-W", "2", host])
    started = time.time()
    method = "icmp"

    try:
        up = D.run(command, timeout=6).returncode == 0
    except (FileNotFoundError, OSError, subprocess.SubprocessError):
        up, method = False, "tcp"  # no usable ping program on this machine

    if not up:
        try:
            up = _tcp_alive(host)
        except OSError:
            up = False

        method = "tcp"

    return {"host": host, "up": up, "method": method,
            "ms": round((time.time() - started) * 1000) if up else None}


# ----------------------------------------------------------------------
# casting
# ----------------------------------------------------------------------

def _chromecast(name: str):
    try:
        import pychromecast
    except ImportError:
        raise RuntimeError("Casting needs pychromecast: pip install pychromecast")

    casts, browser = pychromecast.get_listed_chromecasts(friendly_names=[name]) if name else (None, None)

    if not casts:
        found, browser = pychromecast.get_chromecasts(timeout=6)
        casts = [c for c in found if not name or name.lower() in c.name.lower()]

    if not casts:
        raise RuntimeError(f"No Chromecast matching '{name}' found on the network.")

    cast = casts[0]
    cast.wait(timeout=10)

    return cast, browser


def cast_list() -> list:
    try:
        import pychromecast
    except ImportError:
        raise RuntimeError("Casting needs pychromecast: pip install pychromecast")

    casts, browser = pychromecast.get_chromecasts(timeout=6)

    try:
        return [{"name": c.name, "model": c.model_name, "type": c.cast_type, "host": c.cast_info.host}
                for c in casts]
    finally:
        pychromecast.discovery.stop_discovery(browser)


def cast_play(device: str, url: str = "", youtube_id: str = "", content_type: str = "video/mp4",
              title: str = "") -> dict:
    cast, browser = _chromecast(device)

    try:
        if youtube_id:
            from pychromecast.controllers.youtube import YouTubeController

            controller = YouTubeController()
            cast.register_handler(controller)
            controller.play_video(youtube_id)
        elif url:
            cast.media_controller.play_media(url, content_type, title=title)
            cast.media_controller.block_until_active(timeout=10)
        else:
            raise ValueError("Give a url or a youtube_id.")

        return {"device": cast.name, "playing": youtube_id or url}
    finally:
        _stop(browser)


def cast_control(device: str, action: str, value: float | None = None) -> dict:
    cast, browser = _chromecast(device)

    try:
        media = cast.media_controller

        if action == "pause":
            media.pause()
        elif action == "play":
            media.play()
        elif action == "stop":
            media.stop()
        elif action == "seek":
            media.seek(float(value or 0))
        elif action == "volume":
            cast.set_volume(max(0.0, min(1.0, float(value or 0) / 100)))
        elif action in ("mute", "unmute"):
            cast.set_volume_muted(action == "mute")
        elif action == "quit":
            cast.quit_app()
        else:
            raise ValueError("action must be play, pause, stop, seek, volume, mute, unmute or quit")

        return {"device": cast.name, "did": action}
    finally:
        _stop(browser)


def _stop(browser) -> None:
    try:
        import pychromecast

        pychromecast.discovery.stop_discovery(browser)
    except Exception:
        pass


# ----------------------------------------------------------------------
# TVs
# ----------------------------------------------------------------------

def _lan_only(host: str) -> str:
    """Resolve a host and insist it is on this network. Returns its IP."""

    try:
        ip = ipaddress.ip_address(socket.gethostbyname(host))
    except (socket.gaierror, ValueError):
        raise ValueError(f"Cannot resolve '{host}'.")

    if not (ip.is_private or ip.is_loopback or ip.is_link_local):
        raise PermissionError(f"{host} is not on your local network; device tools only reach local devices.")

    return str(ip)


def _http(method: str, url: str, body=None, timeout: float = 6):
    import requests

    response = requests.request(method, url, data=body if isinstance(body, (str, bytes)) else None,
                                json=body if isinstance(body, (dict, list)) else None, timeout=timeout)

    return response


ROKU_KEYS = {"home": "Home", "back": "Back", "up": "Up", "down": "Down", "left": "Left", "right": "Right",
             "select": "Select", "play": "Play", "pause": "Play", "rev": "Rev", "fwd": "Fwd",
             "volume_up": "VolumeUp", "volume_down": "VolumeDown", "mute": "VolumeMute",
             "power": "Power", "power_on": "PowerOn", "power_off": "PowerOff", "info": "Info", "search": "Search"}


def tv_roku(host: str, action: str, app: str = "", text: str = "", port: int = 8060) -> dict:
    base = f"http://{_lan_only(host)}:{int(port)}"

    if action == "apps":
        found = re.findall(r'<app id="(\d+)"[^>]*>([^<]+)</app>', _http("GET", base + "/query/apps").text)

        return {"apps": [{"id": a, "name": nme} for a, nme in found]}

    if action == "launch":
        apps = re.findall(r'<app id="(\d+)"[^>]*>([^<]+)</app>', _http("GET", base + "/query/apps").text)
        match = next((a for a, nme in apps if app.lower() in nme.lower() or app == a), None)

        if not match:
            raise ValueError(f"No Roku app matching '{app}'.")

        _http("POST", f"{base}/launch/{match}")

        return {"launched": app}

    if action == "type":
        for char in text:
            _http("POST", f"{base}/keypress/Lit_{urllib.parse.quote(char)}")

        return {"typed": len(text)}

    key = ROKU_KEYS.get(action)

    if not key:
        raise ValueError(f"action must be one of: apps, launch, type, {', '.join(ROKU_KEYS)}")

    _http("POST", f"{base}/keypress/{key}")

    return {"sent": key}


CEC = {"on": "on {d}", "standby": "standby {d}", "volume_up": "volup", "volume_down": "voldown",
       "mute": "mute", "active_source": "as", "status": "pow {d}"}


def tv_cec(action: str, device: int = 0) -> dict:
    if not D.have("cec-client"):
        raise RuntimeError("HDMI-CEC needs cec-client (package libcec / cec-utils) and a CEC-capable adapter "
                           "(a Raspberry Pi's HDMI port works).")

    if action not in CEC:
        raise ValueError(f"action must be one of: {', '.join(CEC)}")

    out = D.run_ok(["cec-client", "-s", "-d", "1"], stdin=CEC[action].format(d=int(device)) + "\n", timeout=15)

    return {"sent": action, "reply": out.strip()[-200:]}


# ----------------------------------------------------------------------
# Bluetooth
# ----------------------------------------------------------------------

def _bt_devices() -> list[dict]:
    system = D.current_os()

    if system == "linux" and D.have("bluetoothctl"):
        out = D.run_ok(["bluetoothctl", "devices"])

        return [{"mac": m.group(1), "name": m.group(2).strip()}
                for m in re.finditer(r"Device\s+((?:[0-9A-F]{2}:){5}[0-9A-F]{2})\s+(.*)", out, re.I)]

    if system == "mac" and D.have("blueutil"):
        data = json.loads(D.run_ok(["blueutil", "--paired", "--format", "json"]))

        return [{"mac": d["address"], "name": d.get("name", ""), "connected": d.get("connected")} for d in data]

    if system == "windows":
        out = D.powershell("Get-PnpDevice -Class Bluetooth | Select-Object FriendlyName,Status | ConvertTo-Json")
        data = json.loads(out) if out.strip() else []
        data = data if isinstance(data, list) else [data]

        return [{"mac": "", "name": d["FriendlyName"], "status": d["Status"]} for d in data]

    raise RuntimeError("Bluetooth control needs bluetoothctl (Linux) or blueutil (macOS).")


def _bt_resolve(device: str) -> str:
    if re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", device, re.I):
        return device

    matches = [d for d in _bt_devices() if device.lower() in d["name"].lower()]

    if len(matches) != 1:
        names = ", ".join(d["name"] for d in matches) or "none"
        raise ValueError(f"'{device}' matches {len(matches)} devices ({names}).")

    return matches[0]["mac"]


def bluetooth_devices() -> list:
    return _bt_devices()


def bluetooth_connect(device: str) -> dict:
    mac = _bt_resolve(device)
    system = D.current_os()

    if system == "mac":
        D.run_ok(["blueutil", "--connect", mac])
    else:
        D.run_ok(["bluetoothctl", "connect", mac], timeout=20)

    return {"connected": device, "mac": mac}


def bluetooth_disconnect(device: str) -> dict:
    mac = _bt_resolve(device)

    if D.current_os() == "mac":
        D.run_ok(["blueutil", "--disconnect", mac])
    else:
        D.run_ok(["bluetoothctl", "disconnect", mac])

    return {"disconnected": device, "mac": mac}


def bluetooth_power(state: str) -> dict:
    if state not in ("on", "off"):
        raise ValueError("state must be on or off")

    if D.current_os() == "mac":
        D.run_ok(["blueutil", "--power", "1" if state == "on" else "0"])
    else:
        D.run_ok(["bluetoothctl", "power", state])

    return {"bluetooth": state}


def bluetooth_scan(seconds: int = 6) -> list:
    if D.current_os() != "linux" or not D.have("bluetoothctl"):
        raise RuntimeError("Scanning needs bluetoothctl on Linux.")

    D.run(["bluetoothctl", "--timeout", str(int(seconds)), "scan", "on"], timeout=int(seconds) + 5)

    return _bt_devices()


# ----------------------------------------------------------------------
# Wi-Fi
# ----------------------------------------------------------------------

def wifi_status() -> dict:
    system = D.current_os()

    if system == "linux" and D.have("nmcli"):
        out = D.run_ok(["nmcli", "-t", "-f", "ACTIVE,SSID,SIGNAL", "dev", "wifi"])
        active = next((line.split(":") for line in out.splitlines() if line.startswith("yes:")), None)
        radio = D.run_ok(["nmcli", "radio", "wifi"]).strip()

        return {"radio": radio, "connected": active[1] if active else None,
                "signal": int(active[2]) if active and active[2].isdigit() else None}

    if system == "mac":
        out = D.run_ok(["networksetup", "-getairportnetwork", "en0"])

        return {"connected": out.split(":", 1)[1].strip() if ":" in out else None}

    if system == "windows":
        out = D.run_ok(["netsh", "wlan", "show", "interfaces"])
        ssid = re.search(r"^\s*SSID\s*:\s*(.+)$", out, re.M)

        return {"connected": ssid.group(1).strip() if ssid else None}

    raise RuntimeError("Wi-Fi control needs nmcli (Linux), networksetup (macOS) or netsh (Windows).")


def wifi_networks() -> list:
    system = D.current_os()

    if system == "linux" and D.have("nmcli"):
        out = D.run_ok(["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY", "dev", "wifi", "list"])
        seen = {}

        for line in out.splitlines():
            parts = re.split(r"(?<!\\):", line)

            if parts and parts[0]:
                seen[parts[0].replace("\\:", ":")] = {
                    "ssid": parts[0].replace("\\:", ":"),
                    "signal": int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None,
                    "security": parts[2] if len(parts) > 2 else ""}

        return sorted(seen.values(), key=lambda x: -(x["signal"] or 0))

    if system == "windows":
        out = D.run_ok(["netsh", "wlan", "show", "networks"])

        return [{"ssid": m.group(1).strip()} for m in re.finditer(r"^SSID \d+ : (.*)$", out, re.M)]

    raise RuntimeError("Listing networks needs nmcli (Linux) or netsh (Windows).")


def wifi_connect(ssid: str, password: str = "") -> dict:
    system = D.current_os()

    if system == "linux" and D.have("nmcli"):
        command = ["nmcli", "dev", "wifi", "connect", ssid] + (["password", password] if password else [])
    elif system == "mac":
        command = ["networksetup", "-setairportnetwork", "en0", ssid] + ([password] if password else [])
    elif system == "windows":
        command = ["netsh", "wlan", "connect", f"name={ssid}"]
    else:
        raise RuntimeError("Wi-Fi control is not available on this system.")

    D.run_ok(command, timeout=40)

    return {"connected_to": ssid}


def wifi_power(state: str) -> dict:
    if state not in ("on", "off"):
        raise ValueError("state must be on or off")

    system = D.current_os()

    if system == "linux" and D.have("nmcli"):
        D.run_ok(["nmcli", "radio", "wifi", state])
    elif system == "mac":
        D.run_ok(["networksetup", "-setairportpower", "en0", state])
    else:
        raise RuntimeError("Switching Wi-Fi needs nmcli (Linux) or networksetup (macOS).")

    return {"wifi": state}


# ----------------------------------------------------------------------
# Android over ADB
# ----------------------------------------------------------------------

def _adb(serial: str, *args, timeout: float = 20) -> str:
    if not D.have("adb"):
        raise RuntimeError("Android control needs adb (Android platform-tools) and USB debugging enabled.")

    if serial and not re.fullmatch(r"[A-Za-z0-9][\w.:-]*", serial):
        raise ValueError("serial must look like R58M123 or 192.168.1.5:5555")

    command = ["adb"] + (["-s", serial] if serial else []) + list(args)

    return D.run_ok(command, timeout=timeout)


def adb_devices() -> list:
    out = _adb("", "devices", "-l")

    return [{"serial": line.split()[0], "state": line.split()[1], "info": " ".join(line.split()[2:])}
            for line in out.splitlines()[1:] if line.strip() and len(line.split()) >= 2]


def adb_connect(host: str, port: int = 5555) -> dict:
    result = _adb("", "connect", f"{_lan_only(host)}:{int(port)}").strip()

    # adb exits 0 even when it could not connect.
    if "connected to" not in result.lower():
        raise RuntimeError(result or "adb could not connect")

    return {"result": result}


def adb_screenshot(serial: str = "", question: str = "") -> dict:
    import base64

    if not D.have("adb"):
        raise RuntimeError("Android control needs adb (Android platform-tools).")

    done = subprocess.run(["adb"] + (["-s", serial] if serial else []) + ["exec-out", "screencap", "-p"],
                          capture_output=True, timeout=20)

    if done.returncode != 0 or not done.stdout.startswith(b"\x89PNG"):
        raise RuntimeError((done.stderr or b"screencap failed").decode(errors="replace").strip()[:200])

    width, height = D._png_size(done.stdout)

    return {"width": width, "height": height, "serial": serial,
            "_image": base64.standard_b64encode(done.stdout).decode("ascii")}


def adb_input(action: str, serial: str = "", x: int | None = None, y: int | None = None, x2: int | None = None,
              y2: int | None = None, text: str = "", key: str = "", duration_ms: int = 300) -> dict:
    if action == "tap":
        _adb(serial, "shell", "input", "tap", str(int(x)), str(int(y)))
    elif action == "swipe":
        _adb(serial, "shell", "input", "swipe", str(int(x)), str(int(y)), str(int(x2)), str(int(y2)), str(int(duration_ms)))
    elif action == "text":
        # `input text` goes through a shell on the device: keep only characters
        # that cannot be interpreted by it (a space is written %s).
        safe = re.sub(r"[^A-Za-z0-9@._:/+%-]", "", text.replace(" ", "%s"))
        _adb(serial, "shell", "input", "text", safe)
    elif action == "key":
        if not re.fullmatch(r"[A-Z0-9_]{2,40}|\d{1,3}", key):
            raise ValueError("key must look like KEYCODE_HOME or a number")

        _adb(serial, "shell", "input", "keyevent", key)
    else:
        raise ValueError("action must be tap, swipe, text or key")

    return {"did": action}


def adb_launch(package: str, serial: str = "") -> dict:
    if not re.fullmatch(r"[A-Za-z][\w.]*", package):
        raise ValueError("package must look like com.example.app")

    _adb(serial, "shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1")

    return {"launched": package}


def adb_shell(command: str, serial: str = "") -> dict:
    return {"output": _adb(serial, "shell", command, timeout=30)[-4000:]}


# ----------------------------------------------------------------------
# SSH, MQTT, plain HTTP, printers
# ----------------------------------------------------------------------

def ssh_run(host: str, command: str, user: str = "", timeout: int = 30) -> dict:
    # Must start with a letter or digit: a leading "-" would be read by ssh as an option.
    plain = r"[A-Za-z0-9][\w.-]*"

    if not re.fullmatch(plain, host) or (user and not re.fullmatch(plain, user)):
        raise ValueError("host and user must be plain names")

    if not D.have("ssh"):
        raise RuntimeError("ssh is not installed.")

    target = f"{user}@{host}" if user else host
    # BatchMode: never stop to ask for a password nobody can type.
    done = D.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "--", target, command], timeout=int(timeout) + 10)

    return {"returncode": done.returncode, "stdout": done.stdout[-4000:], "stderr": done.stderr[-1000:]}


def _paho():
    try:
        import paho.mqtt.client as mqtt
    except ImportError:
        raise RuntimeError("MQTT needs paho-mqtt: pip install paho-mqtt")

    return mqtt


def _mqtt_client(host, port, username, password):
    mqtt = _paho()
    version = getattr(mqtt, "CallbackAPIVersion", None)
    client = mqtt.Client(version.VERSION2) if version else mqtt.Client()

    if username:
        client.username_pw_set(username, password or None)

    client.connect(_lan_only(host), int(port), keepalive=10)

    return client


def mqtt_publish(host: str, topic: str, payload: str = "", port: int = 1883, username: str = "",
                 password: str = "", retain: bool = False) -> dict:
    client = _mqtt_client(host, port, username, password)
    client.loop_start()

    try:
        info = client.publish(topic, payload, retain=bool(retain))
        info.wait_for_publish(timeout=5)

        return {"published": topic}
    finally:
        client.loop_stop()
        client.disconnect()


def mqtt_read(host: str, topic: str, seconds: float = 3, port: int = 1883, username: str = "",
              password: str = "") -> list:
    client = _mqtt_client(host, port, username, password)
    messages = []
    client.on_message = lambda c, u, m: messages.append({"topic": m.topic, "payload": m.payload.decode("utf-8", "replace")[:500]})
    client.subscribe(topic)
    client.loop_start()

    try:
        time.sleep(min(float(seconds), 15))

        return messages[:50]
    finally:
        client.loop_stop()
        client.disconnect()


def device_http(url: str, method: str = "GET", body: str = "", content_type: str = "") -> dict:
    parts = urllib.parse.urlparse(url)

    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("url must be http(s)://host/...")

    _lan_only(parts.hostname)

    if method.upper() not in ("GET", "POST", "PUT", "DELETE", "PATCH"):
        raise ValueError("method must be GET, POST, PUT, DELETE or PATCH")

    import requests

    headers = {"Content-Type": content_type} if content_type else {}
    response = requests.request(method.upper(), url, data=body.encode() if body else None, headers=headers, timeout=8)
    text = response.text[:4000]

    try:
        parsed = response.json()
    except ValueError:
        parsed = None

    return {"status": response.status_code, "body": parsed if parsed is not None else text}


def print_list() -> list:
    if D.current_os() == "windows":
        out = D.powershell("Get-Printer | Select-Object Name,PrinterStatus | ConvertTo-Json")
        data = json.loads(out) if out.strip() else []

        return data if isinstance(data, list) else [data]

    if not D.have("lpstat"):
        raise RuntimeError("Printing needs CUPS (lpstat/lp).")

    out = D.run_ok(["lpstat", "-p", "-d"])

    return [{"name": m.group(1), "status": m.group(2).strip()} for m in re.finditer(r"printer (\S+) (.*)", out)]


def print_file(path: str, printer: str = "", copies: int = 1) -> dict:
    target = Path(path).expanduser()

    if not target.is_file():
        raise ValueError(f"No such file: {path}")

    if D.current_os() == "windows":
        D.powershell("Start-Process -FilePath $env:RIYA_FILE -Verb Print", env={"RIYA_FILE": str(target)})
    else:
        if not D.have("lp"):
            raise RuntimeError("Printing needs CUPS (lp).")

        command = ["lp"] + (["-d", printer] if printer else []) + ["-n", str(max(1, int(copies))), str(target)]
        D.run_ok(command)

    return {"printed": str(target)}


# ----------------------------------------------------------------------
# peripherals
# ----------------------------------------------------------------------

def peripherals_list() -> dict:
    system = D.current_os()
    out: dict = {}

    def attempt(key, fn):
        try:
            out[key] = fn()
        except Exception as error:
            out[key] = f"unavailable: {str(error)[:80]}"

    if system == "linux":
        if D.have("lsusb"):
            attempt("usb", lambda: [line.split(" ", 6)[-1] for line in D.run_ok(["lsusb"]).splitlines()])

        if D.have("xrandr"):
            attempt("monitors", lambda: [l.strip() for l in D.run_ok(["xrandr", "--listmonitors"]).splitlines()[1:]])

        if D.have("pactl"):
            attempt("sound_outputs", lambda: [l.split("\t")[1] for l in D.run_ok(["pactl", "list", "short", "sinks"]).splitlines() if "\t" in l])
            attempt("sound_inputs", lambda: [l.split("\t")[1] for l in D.run_ok(["pactl", "list", "short", "sources"]).splitlines()
                                              if "\t" in l and ".monitor" not in l])

        attempt("cameras", lambda: sorted(str(p) for p in Path("/dev").glob("video*")))
    elif system == "mac":
        attempt("usb", lambda: D.run_ok(["system_profiler", "SPUSBDataType"])[:2000])
        attempt("displays", lambda: D.run_ok(["system_profiler", "SPDisplaysDataType"])[:1500])
        attempt("audio", lambda: D.run_ok(["system_profiler", "SPAudioDataType"])[:1500])
    elif system == "windows":
        attempt("devices", lambda: D.powershell(
            "Get-PnpDevice -PresentOnly -Class USB,Monitor,Camera,AudioEndpoint | Select-Object -ExpandProperty FriendlyName"
        ).splitlines()[:60])

    return out


def audio_set_output(name: str) -> dict:
    system = D.current_os()

    if system == "linux" and D.have("pactl"):
        sinks = [l.split("\t")[1] for l in D.run_ok(["pactl", "list", "short", "sinks"]).splitlines() if "\t" in l]
        match = [x for x in sinks if name.lower() in x.lower()]

        if len(match) != 1:
            raise ValueError(f"'{name}' matches {len(match)} outputs: {', '.join(sinks)}")

        D.run_ok(["pactl", "set-default-sink", match[0]])

        return {"output": match[0]}

    if system == "mac" and D.have("SwitchAudioSource"):
        D.run_ok(["SwitchAudioSource", "-s", name])

        return {"output": name}

    raise RuntimeError("Switching the sound output needs pactl (Linux) or SwitchAudioSource (macOS).")


# ----------------------------------------------------------------------
# registration
# ----------------------------------------------------------------------

def create_device_tools() -> list:
    T = make_tool
    host = s("Hostname or IP on your local network.")
    serial = s("Device serial from adb.devices (optional if only one).")
    consent = ("needs-consent",)

    return [
        T("net.scan", "Find the devices on the local network (IP, MAC, maker, and what they advertise).",
          net_scan, props(seconds=n("How long to listen (default 3).")), risk="low", category="net", capabilities=("network",)),
        T("net.ping", "Check whether a host is reachable.", net_ping, props(["host"], host=host),
          risk="safe", category="net"),

        T("cast.list", "List Chromecasts and Google TVs on the network.", cast_list, risk="low", category="cast"),
        T("cast.play", "Play a media URL or a YouTube video on a Chromecast / Google TV.", cast_play,
          props(["device"], device=s("Device name (part of it is enough)."), url=s("Direct media URL."),
                youtube_id=s("YouTube video id."), content_type=s("MIME type, default video/mp4."), title=s("Title.")),
          category="cast"),
        T("cast.control", "Pause, play, stop, seek, set volume or mute a Chromecast; quit its app.", cast_control,
          props(["device", "action"], device=s("Device name."),
                action=enum("Action.", "play", "pause", "stop", "seek", "volume", "mute", "unmute", "quit"),
                value=n("Seconds for seek, percent for volume.")), category="cast"),

        T("tv.roku", "Control a Roku TV/player: keys (home, back, up, select, play, volume_up, power...), "
          "launch an app, list apps, type text.", tv_roku,
          props(["host", "action"], host=host, action=s("apps | launch | type | a key name"),
                app=s("App name, for launch."), text=s("Text, for type.")), category="tv"),
        T("tv.cec", "Control any HDMI-CEC TV: on, standby, volume_up, volume_down, mute, active_source, status.",
          tv_cec, props(["action"], action=enum("Action.", *CEC), device=i("CEC device (0 = the TV).")), category="tv"),

        T("bluetooth.devices", "List paired Bluetooth devices.", bluetooth_devices, risk="safe", category="bluetooth"),
        T("bluetooth.scan", "Scan for nearby Bluetooth devices.", bluetooth_scan, props(seconds=i("Seconds (default 6).")),
          risk="low", category="bluetooth"),
        T("bluetooth.connect", "Connect to a paired Bluetooth device (speaker, headphones...).", bluetooth_connect,
          props(["device"], device=s("Name (part is enough) or MAC address.")), category="bluetooth"),
        T("bluetooth.disconnect", "Disconnect a Bluetooth device.", bluetooth_disconnect,
          props(["device"], device=s("Name or MAC address.")), category="bluetooth"),
        T("bluetooth.power", "Turn the computer's Bluetooth on or off.", bluetooth_power,
          props(["state"], state=enum("State.", "on", "off")), category="bluetooth"),

        T("wifi.status", "Show the current Wi-Fi connection.", wifi_status, risk="safe", category="wifi"),
        T("wifi.networks", "List nearby Wi-Fi networks.", wifi_networks, risk="low", category="wifi"),
        T("wifi.connect", "Connect to a Wi-Fi network. Could cut RIYA's own connection; always asks.", wifi_connect,
          props(["ssid"], ssid=s("Network name."), password=s("Password, if new.")),
          risk="dangerous", tags=("always-confirm",), category="wifi", capabilities=("network",)),
        T("wifi.power", "Turn the Wi-Fi radio on or off.", wifi_power, props(["state"], state=enum("State.", "on", "off")),
          risk="dangerous", tags=("always-confirm",), category="wifi", capabilities=("network",)),

        T("adb.devices", "List Android phones, tablets and Android/Fire TVs connected over ADB.", adb_devices,
          risk="low", category="adb"),
        T("adb.connect", "Connect to an Android/Fire TV over Wi-Fi (ADB).", adb_connect,
          props(["host"], host=host, port=i("Default 5555.")), category="adb"),
        T("adb.screenshot", "Take a screenshot of an Android device, to look at it.", adb_screenshot,
          props(serial=serial, question=s("What you want to know.")), risk="low", category="adb", tags=consent),
        T("adb.input", "Tap, swipe, type text or press a key (KEYCODE_HOME, KEYCODE_BACK...) on an Android device.",
          adb_input, props(["action"], action=enum("Action.", "tap", "swipe", "text", "key"), serial=serial,
                           x=i("X."), y=i("Y."), x2=i("End X, for swipe."), y2=i("End Y, for swipe."),
                           text=s("Text."), key=s("Key code."), duration_ms=i("Swipe duration.")),
          category="adb", tags=consent),
        T("adb.launch", "Open an app on an Android device by package name.", adb_launch,
          props(["package"], package=s("e.g. com.google.android.youtube"), serial=serial), category="adb", tags=consent),
        T("adb.shell", "Run a shell command on an Android device. Always asks.", adb_shell,
          props(["command"], command=s("Command."), serial=serial),
          risk="dangerous", tags=("always-confirm",), category="adb", capabilities=("execute",)),

        T("ssh.run", "Run a command on another computer over SSH (key-based login).", ssh_run,
          props(["host", "command"], host=host, command=s("Command."), user=s("User name."), timeout=i("Seconds.")),
          risk="dangerous", category="ssh", capabilities=("execute", "network")),

        T("mqtt.publish", "Publish an MQTT message to a broker on your network (ESP32/Tasmota/Zigbee2MQTT...).",
          mqtt_publish, props(["host", "topic"], host=host, topic=s("Topic."), payload=s("Payload."), port=i("1883."),
                              username=s("User."), password=s("Password."), retain={"type": "boolean", "description": "Retain."}),
          category="mqtt", capabilities=("network",)),
        T("mqtt.read", "Listen to an MQTT topic for a few seconds and return what arrives.", mqtt_read,
          props(["host", "topic"], host=host, topic=s("Topic (wildcards # + allowed)."), seconds=n("Seconds."),
                port=i("1883."), username=s("User."), password=s("Password.")), risk="low", category="mqtt"),
        T("device.http", "Send an HTTP request to a gadget on your local network (Shelly, WLED, Tasmota, Hue bridge, "
          "printers, routers). Local addresses only.", device_http,
          props(["url"], url=s("http://192.168.x.x/..."), method=enum("Method.", "GET", "POST", "PUT", "DELETE", "PATCH"),
                body=s("Request body."), content_type=s("e.g. application/json")),
          category="device", capabilities=("network",)),

        T("print.list", "List printers.", print_list, risk="safe", category="print"),
        T("print.file", "Print a file.", print_file,
          props(["path"], path=s("File path."), printer=s("Printer name."), copies=i("Copies.")), category="print"),

        T("peripherals.list", "List connected hardware: USB devices, monitors, cameras, sound outputs and inputs.",
          peripherals_list, risk="safe", category="peripherals"),
        T("audio.set_output", "Switch the sound output (speakers, headphones, HDMI, Bluetooth).", audio_set_output,
          props(["name"], name=s("Output name (part is enough).")), category="audio"),
    ]

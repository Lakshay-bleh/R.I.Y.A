"""What is on the home network: mDNS (zeroconf or avahi-browse), SSDP, and the ARP table with the maker of each device. Read only."""

from __future__ import annotations

import re
import shutil
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

MDNS_TYPES = ["_http._tcp", "_ipp._tcp", "_printer._tcp", "_airplay._tcp", "_raop._tcp", "_googlecast._tcp", "_spotify-connect._tcp", "_hap._tcp", "_homekit._tcp",
              "_esphomelib._tcp", "_arduino._tcp", "_workstation._tcp", "_smb._tcp", "_ssh._tcp", "_companion-link._tcp", "_sonos._tcp", "_hue._tcp", "_mqtt._tcp", "_home-assistant._tcp",
              "_adb._tcp", "_kdeconnect._udp", "_androidtvremote2._tcp", "_scanner._tcp"]
SERVICE_KIND = {"_ipp": "printer", "_printer": "printer", "_scanner": "scanner", "_googlecast": "TV or speaker (Chromecast)", "_airplay": "TV or speaker (AirPlay)", "_raop": "speaker", "_spotify-connect": "speaker",
                "_hap": "smart-home device", "_homekit": "smart-home device", "_esphomelib": "ESP board", "_arduino": "Arduino board", "_sonos": "speaker", "_hue": "light hub",
                "_home-assistant": "Home Assistant", "_androidtvremote2": "TV", "_kdeconnect": "phone or computer", "_adb": "Android device", "_companion-link": "Apple device", "_smb": "computer or NAS",
                "_mqtt": "MQTT broker"}
VENDOR_KIND = [("espressif", "ESP board"), ("raspberry", "Raspberry Pi"), ("arduino", "Arduino board"), ("sonos", "speaker"), ("philips lighting|signify", "light hub"), ("canon|epson|brother|lexmark|xerox|kyocera|ricoh", "printer"),
               ("hewlett|hp inc", "printer or computer"), ("roku|vizio|tcl|hisense", "TV"), ("lg elec|samsung", "TV or phone"), ("apple", "Apple device"), ("google|nest", "Google device"), ("amazon", "Amazon device"),
               ("xiaomi|oneplus|oppo|vivo|realme|huawei|motorola", "phone"), ("tp-link|netgear|d-link|asus|ubiquiti|mikrotik|zyxel|tenda", "router or network gear"), ("tuya|shelly|sonoff|itead|yeelight", "smart-home device")]
NAME_KIND = [(r"iphone|ipad|android|galaxy|pixel|redmi|oneplus|poco|moto|phone", "phone"), (r"tv|bravia|roku|chromecast|firetv|fire-tv|shield", "TV"), (r"printer|laserjet|deskjet|officejet|pixma|epson|brother", "printer"),
             (r"echo|alexa|homepod|sonos|speaker|nest-?mini|soundbar", "speaker"), (r"esp[-_]?\d*|esp32|esp8266|tasmota|shelly|wled", "ESP board"), (r"router|gateway|modem|jio|airtel", "router"),
             (r"raspberrypi|pi-?hole|homeassistant", "Raspberry Pi or hub"), (r"macbook|laptop|desktop|pc\b|thinkpad", "computer")]

COMMON_OUI = {"24:0a:c4": "Espressif", "30:ae:a4": "Espressif", "84:f3:eb": "Espressif", "b8:27:eb": "Raspberry Pi", "dc:a6:32": "Raspberry Pi", "e4:5f:01": "Raspberry Pi", "00:17:88": "Philips Hue",
              "b8:e9:37": "Sonos", "f4:f5:d8": "Google", "3c:5a:b4": "Google", "fc:a1:83": "Amazon"}


def _oui_files():
    return [Path(p) for p in ("/usr/share/ieee-data/oui.txt", "/var/lib/ieee-data/oui.txt", "/usr/share/nmap/nmap-mac-prefixes", "/usr/share/arp-scan/ieee-oui.txt")]


_oui_cache: dict | None = None


def vendor_of(mac: str, files=None) -> str:
    global _oui_cache

    prefix = mac.lower().replace("-", ":")[:8]
    local = COMMON_OUI.get(prefix)

    if int(mac[1:2] or "0", 16) & 2:
        return "private address (phone or laptop hiding its maker)"

    if files is None and _oui_cache is not None:
        table = _oui_cache
    else:
        table = {}

        for f in (files if files is not None else _oui_files()):
            try:
                for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                    m = re.match(r"\s*([0-9A-Fa-f]{2})[-:]?([0-9A-Fa-f]{2})[-:]?([0-9A-Fa-f]{2})\s+(?:\(hex\)\s+)?(.+)$", line)

                    if m and ("(hex)" in line or "nmap" in str(f) or "arp-scan" in str(f)):
                        table[f"{m[1]}:{m[2]}:{m[3]}".lower()] = m[4].strip()

            except OSError:
                continue

            if table:
                break

        if files is None:
            _oui_cache = table

    return table.get(prefix) or local or ""


def kind_of(device: dict) -> str:
    for service in device.get("services", []):
        base = service.split(".")[0]

        if base in SERVICE_KIND:
            return SERVICE_KIND[base]

    st = " ".join(device.get("ssdp", [])).lower()

    if "internetgatewaydevice" in st or device.get("router"):
        return "router"

    if "mediarenderer" in st:
        return "TV or speaker"

    if "printer" in st:
        return "printer"

    name = (device.get("name") or "").lower()

    for pattern, kind in NAME_KIND:
        if re.search(pattern, name):
            return kind

    vendor = (device.get("vendor") or "").lower()

    for pattern, kind in VENDOR_KIND:
        if re.search(pattern, vendor):
            return kind

    return "unknown"


class Discovery:
    def __init__(self, network=None, runner=None, which=shutil.which, ssdp_socket=None, fetch=None, zeroconf_module=None):
        self.network = network
        self.runner = runner or self._run
        self.which = which
        self.ssdp_socket = ssdp_socket
        self.fetch = fetch or self._fetch
        self.zeroconf_module = zeroconf_module

    @staticmethod
    def _run(cmd, timeout=12):
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace").stdout

    @staticmethod
    def _fetch(url, timeout=2):
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.read(20000).decode("utf-8", "replace")

    # ---------------------------------------------------------------- mDNS

    def mdns(self, seconds: float = 3.0) -> dict[str, dict]:
        """ip -> {name, services}. Uses python-zeroconf when importable, else avahi-browse; else nothing (and says so in `how`)."""

        found: dict[str, dict] = {}
        zc = self.zeroconf_module

        if zc is None:
            try:
                import zeroconf as zc  # type: ignore
            except ImportError:
                zc = None

        if zc is not None:
            try:
                return self._zeroconf(zc, seconds)
            except Exception:
                pass

        if self.which("avahi-browse"):
            try:
                out = self.runner(["avahi-browse", "-arpt"], 15)

                for line in out.splitlines():
                    p = line.split(";")

                    if p[0] == "=" and len(p) >= 9 and p[2] == "IPv4":
                        entry = found.setdefault(p[7], {"name": "", "services": []})
                        entry["name"] = entry["name"] or p[3].replace("\\032", " ")
                        entry["host"] = p[6].removesuffix(".local")
                        entry["services"].append(p[4] + ".")

            except Exception:
                pass

        return found

    @staticmethod
    def _zeroconf(zc, seconds):
        found: dict[str, dict] = {}

        class Listener:
            def __init__(self):
                self.z = None

            def add_service(self, zeroconf, type_, name):
                info = zeroconf.get_service_info(type_, name, 1500)

                if not info:
                    return

                for addr in info.parsed_addresses():
                    if ":" in addr:
                        continue

                    entry = found.setdefault(addr, {"name": "", "services": []})
                    entry["name"] = entry["name"] or name.split("." + type_)[0]
                    entry["host"] = (info.server or "").removesuffix(".local.").removesuffix(".")
                    entry["services"].append(type_.split(".")[0] + ".")

            update_service = remove_service = lambda self, *a, **k: None

        z = zc.Zeroconf()

        try:
            listener = Listener()
            browsers = [zc.ServiceBrowser(z, t + ".local.", listener) for t in MDNS_TYPES]
            time.sleep(seconds)
            del browsers
        finally:
            z.close()

        return found

    # ---------------------------------------------------------------- SSDP

    def ssdp(self, seconds: float = 2.5) -> dict[str, dict]:
        """ip -> {server, st, name}. One multicast M-SEARCH."""

        message = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 2\r\nST: ssdp:all\r\n\r\n").encode()
        sock = self.ssdp_socket or socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        found: dict[str, dict] = {}

        try:
            sock.settimeout(0.5)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            sock.sendto(message, ("239.255.255.250", 1900))
            end = time.time() + seconds

            while time.time() < end:
                try:
                    data, (ip, _) = sock.recvfrom(4096)

                except socket.timeout:
                    continue

                except OSError:
                    break

                head = {k.strip().lower(): v.strip() for k, _, v in (l.partition(":") for l in data.decode("utf-8", "replace").splitlines()[1:])}
                entry = found.setdefault(ip, {"server": head.get("server", ""), "st": [], "location": head.get("location", "")})
                entry["server"] = entry["server"] or head.get("server", "")

                if head.get("st") and head["st"] not in entry["st"]:
                    entry["st"].append(head["st"])

        except OSError:
            pass

        finally:
            try:
                sock.close()
            except Exception:
                pass

        for ip, entry in found.items():
            if entry.get("location", "").startswith("http"):
                try:
                    xml = self.fetch(entry["location"])
                    name = re.search(r"<friendlyName>([^<]+)", xml)
                    model = re.search(r"<modelName>([^<]+)", xml)
                    entry["name"] = name.group(1).strip() if name else ""
                    entry["model"] = model.group(1).strip() if model else ""

                except Exception:
                    pass

        return found

    # ---------------------------------------------------------------- everything

    def scan(self, seconds: float = 3.0) -> dict:
        from riya.connectivity.net import Network

        net = self.network or Network()
        devices: dict[str, dict] = {}
        notes = []

        try:
            for d in net.neighbours()["devices"]:
                devices[d["ip"]] = {"ip": d["ip"], "mac": d["mac"], "name": d.get("name", ""), "router": d.get("router", False), "vendor": vendor_of(d["mac"]), "services": [], "ssdp": []}

        except Exception as error:
            notes.append(f"I could not read the neighbour table ({str(error)[:80]}).")

        mdns = self.mdns(seconds)

        if not mdns and not self.which("avahi-browse"):
            try:
                import zeroconf  # noqa: F401
            except ImportError:
                notes.append("For names like 'Living Room TV' install avahi-utils (sudo apt install avahi-utils) or pip install zeroconf.")

        for ip, info in mdns.items():
            d = devices.setdefault(ip, {"ip": ip, "mac": "", "name": "", "router": False, "vendor": "", "services": [], "ssdp": []})
            d["name"] = info.get("name") or d["name"] or info.get("host", "")
            d["services"] += [s for s in info["services"] if s not in d["services"]]

        for ip, info in self.ssdp(max(1.5, seconds - 0.5)).items():
            d = devices.setdefault(ip, {"ip": ip, "mac": "", "name": "", "router": False, "vendor": "", "services": [], "ssdp": []})
            d["name"] = d["name"] if d["name"] and not re.fullmatch(r"[\d.]+", d["name"]) else info.get("name") or d["name"]
            d["ssdp"] = info["st"]
            d["model"] = info.get("model", "")
            d["server"] = info.get("server", "")

        out = []

        for ip in sorted(devices, key=lambda x: tuple(int(p) for p in x.split("."))):
            d = devices[ip]
            d["kind"] = kind_of(d)
            out.append({k: v for k, v in d.items() if k in ("ip", "mac", "name", "vendor", "kind", "model", "router")} | {"services": [s.rstrip(".") for s in d["services"]]})

        named = [f"{d['name'] or d['ip']} ({d['kind']})" for d in out if d["kind"] != "unknown" or d["name"]]
        quiet = len(out) - len(named)
        text = f"{len(out)} devices on your network: " + ", ".join(named[:14]) + (f", and {quiet} I could not identify" if quiet else "") + "." if out else "I found no devices on your network."

        return {"devices": out, "count": len(out), "notes": notes, "message": text + (" " + " ".join(notes) if notes else "")}

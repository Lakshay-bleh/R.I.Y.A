"""Network: status, who is on my network, open ports on this machine, public IP, and VPN up/down (WireGuard, OpenVPN, Tailscale)."""

from __future__ import annotations

import ipaddress
import json
import re
import socket
import threading

from riya.connectivity.base import Backend, ConnError, Missing, split_terse


def _reverse(ip: str) -> str:
    old = socket.getdefaulttimeout()

    try:
        socket.setdefaulttimeout(1.0)

        return socket.gethostbyaddr(ip)[0]

    except Exception:
        return ""

    finally:
        socket.setdefaulttimeout(old)


class Network(Backend):
    def __init__(self, *args, resolve=_reverse, get=None, **kw):
        super().__init__(*args, **kw)
        self.resolve = resolve
        self._get = get

    # ------------------------------------------------------------------ status

    def _linux_addresses(self) -> list[dict]:
        data = json.loads(self.run(["ip", "-j", "addr"]))
        found = []

        for link in data:
            if link.get("ifname") == "lo":
                continue

            v4 = [a["local"] + "/" + str(a["prefixlen"]) for a in link.get("addr_info", []) if a.get("family") == "inet"]
            found.append({"name": link["ifname"], "state": link.get("operstate", "").lower(), "mac": link.get("address", ""), "ipv4": v4})

        return found

    def status(self) -> dict:
        if self.system == "linux":
            ifaces = [i for i in self._linux_addresses() if i["ipv4"] and not i["name"].startswith(("docker", "br-", "veth"))]
            route = ""

            try:
                routes = json.loads(self.run(["ip", "-j", "route", "show", "default"]))
                route = routes[0].get("gateway", "") if routes else ""
                via = routes[0].get("dev", "") if routes else ""
            except (ConnError, ValueError):
                via = ""

            dns = ""

            try:
                dns = " ".join(re.findall(r"nameserver\s+(\S+)", open("/etc/resolv.conf", encoding="utf-8").read()))
            except OSError:
                pass

            kinds = {}

            if self.which("nmcli"):
                try:
                    for line in self.run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "dev"]).splitlines():
                        p = split_terse(line)

                        if len(p) >= 4:
                            kinds[p[0]] = {"type": p[1], "connection": p[3]}
                except ConnError:
                    pass

            for i in ifaces:
                i.update(kinds.get(i["name"], {}))

            online = bool(ifaces and route)
            main = next((i for i in ifaces if i["name"] == via), ifaces[0] if ifaces else None)
            where = f" through {main.get('connection') or main['name']} ({main.get('type', 'network')}), address {main['ipv4'][0].split('/')[0]}" if main else ""

            return {"online": online, "interfaces": ifaces, "gateway": route, "dns": dns, "main": main["name"] if main else "",
                    "summary": ("Connected" + where + (f", router {route}" if route else "") + ".") if online else "No network connection."}

        if self.system == "windows":
            out = self.run(["ipconfig"])
            ips = re.findall(r"IPv4 Address[ .]*: (\S+)", out)
            gw = re.findall(r"Default Gateway[ .]*: (\d\S+)", out)

            return {"online": bool(ips), "interfaces": [{"ipv4": ips}], "gateway": gw[0] if gw else "", "summary": f"Connected, address {ips[0]}." if ips else "No network connection."}

        out = self.run(["ifconfig"])
        ips = [ip for ip in re.findall(r"inet (\d+\.\d+\.\d+\.\d+)", out) if not ip.startswith("127.")]

        return {"online": bool(ips), "interfaces": [{"ipv4": ips}], "gateway": "", "summary": f"Connected, address {ips[0]}." if ips else "No network connection."}

    def local_ip(self) -> str:
        info = self.status()
        main = info.get("main")

        for i in info.get("interfaces", []):
            if i.get("ipv4") and (not main or i.get("name") == main):
                return i["ipv4"][0].split("/")[0]

        return ""

    # ------------------------------------------------------------------ who is here

    def _neighbours(self) -> dict:
        found = {}

        if self.system == "linux":
            out = self.run(["ip", "-j", "neigh"])

            for n in json.loads(out):
                if n.get("lladdr") and n.get("dst") and ":" not in n["dst"] and n.get("state", [""])[0] not in ("FAILED",):
                    found[n["dst"]] = n["lladdr"]
        else:
            for ip, mac in re.findall(r"\(?(\d+\.\d+\.\d+\.\d+)\)?\s+(?:at|\S*\s+)\s*([0-9a-fA-F]{1,2}[:-][0-9a-fA-F:-]{4,})", self.run(["arp", "-a"])):
                found[ip] = mac.replace("-", ":")

        return found

    def _sweep(self, cidr: str, ping=None) -> None:
        """Nudge every address on the small network so the router's neighbours show up in the ARP table."""

        net = ipaddress.ip_network(cidr, strict=False)

        if net.num_addresses > 1024:
            return

        def poke(ip):
            if ping is not None:
                ping(str(ip))

                return

            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

            try:
                s.settimeout(0.05)
                s.connect((str(ip), 9))
                s.send(b"\0")
            except OSError:
                pass
            finally:
                s.close()

        threads = [threading.Thread(target=poke, args=(ip,)) for ip in net.hosts()]

        for t in threads:
            t.start()

        for t in threads:
            t.join(2)

    def _mdns_names(self) -> dict:
        """Names announced on the network (avahi), by address."""

        if not self.which("avahi-browse"):
            return {}

        try:
            out = self.run(["avahi-browse", "-atrp", "--terminate"], 12)
        except ConnError:
            return {}

        names = {}

        for line in out.splitlines():
            p = line.split(";")

            if p and p[0] == "=" and len(p) >= 8:
                names[p[7]] = p[3] or p[6]

        return names

    def neighbours(self, sweep: bool = True, ping=None) -> dict:
        """Devices on the local network: address, hardware address, name when known."""

        gateway = ""
        cidr = ""

        if self.system == "linux":
            try:
                status = self.status()
                gateway = status.get("gateway", "")
                main = next((i for i in status["interfaces"] if i["name"] == status.get("main")), None)
                cidr = str(ipaddress.ip_interface(main["ipv4"][0]).network) if main else ""
            except (ConnError, KeyError, ValueError):
                pass

        if sweep and cidr:
            self._sweep(cidr, ping)

        table = self._neighbours()
        names = self._mdns_names()
        devices = []

        for ip, mac in sorted(table.items(), key=lambda kv: ipaddress.ip_address(kv[0])):
            name = names.get(ip) or self.resolve(ip)
            randomized = mac[1:2].lower() in "26ae"
            devices.append({"ip": ip, "mac": mac, "name": name, "router": ip == gateway, "private_mac": randomized})

        label = lambda d: (d["name"] or d["ip"]) + (" (router)" if d["router"] else "")

        return {"devices": devices, "count": len(devices), "network": cidr,
                "summary": f"{len(devices)} devices on your network: " + ", ".join(label(d) for d in devices[:12]) + "." if devices else "I found no other devices on your network."}

    # ------------------------------------------------------------------ ports

    def ports(self) -> dict:
        """What is listening on this machine."""

        rows = []

        if self.system == "linux":
            self.need("ss", "Install iproute2.")
            out = self.run(["ss", "-H", "-ltunp"])

            for line in out.splitlines():
                p = line.split()

                if len(p) < 5:
                    continue

                local = p[4]
                host, _, port = local.rpartition(":")
                proc = re.search(r'users:\(\("([^"]+)",pid=(\d+)', line)
                rows.append({"proto": p[0], "address": host.strip("[]"), "port": int(port) if port.isdigit() else 0, "process": proc.group(1) if proc else "", "pid": int(proc.group(2)) if proc else 0})
        elif self.system == "windows":
            for line in self.run(["netstat", "-ano"]).splitlines():
                m = re.match(r"\s*(TCP|UDP)\s+(\S+):(\d+)\s+\S+\s+(?:LISTENING\s+)?(\d+)\s*$", line)

                if m and (m.group(1) == "UDP" or "LISTENING" in line):
                    rows.append({"proto": m.group(1).lower(), "address": m.group(2), "port": int(m.group(3)), "process": "", "pid": int(m.group(4))})
        else:
            for line in self.run(["lsof", "-nP", "-iTCP", "-sTCP:LISTEN"]).splitlines()[1:]:
                p = line.split()

                if len(p) >= 9:
                    host, _, port = p[8].rpartition(":")
                    rows.append({"proto": "tcp", "address": host, "port": int(port) if port.isdigit() else 0, "process": p[0], "pid": int(p[1])})

        seen, unique = set(), []

        for r in rows:
            key = (r["proto"], r["address"], r["port"])

            if key not in seen:
                seen.add(key)
                r["exposed"] = r["address"] not in ("127.0.0.1", "::1", "localhost") and not r["address"].startswith("127.")
                unique.append(r)

        unique.sort(key=lambda r: (not r["exposed"], r["port"]))
        exposed = list({(r["proto"], r["port"]): r for r in unique if r["exposed"]}.values())

        return {"ports": unique, "count": len(unique), "exposed": len(exposed),
                "summary": f"{len({(r['proto'], r['port']) for r in unique})} ports are open on this computer; {len(exposed)} can be reached from the network: "
                           + ", ".join(f"{r['port']}" + (f" ({r['process']})" if r["process"] else "") for r in exposed[:10]) + "." if exposed
                else f"{len(unique)} ports are open on this computer, all only for programs on it."}

    # ------------------------------------------------------------------ public ip

    def public_ip(self) -> dict:
        """The address the internet sees. This reaches out to the internet, so it is asked about first."""

        get = self._get

        if get is None:
            import requests

            def get(url):
                return requests.get(url, timeout=8).text.strip()

        last = None

        for url in ("https://api.ipify.org", "https://ifconfig.me/ip", "https://icanhazip.com"):
            try:
                ip = get(url)
                ipaddress.ip_address(ip)

                return {"ip": ip, "message": f"Your public address is {ip}."}
            except Exception as error:
                last = error

        raise ConnError(f"I could not reach the internet to find out: {last}")

    # ------------------------------------------------------------------ vpn

    def vpns(self) -> list[dict]:
        """VPNs set up on this computer: WireGuard, OpenVPN, Tailscale."""

        found = []

        if self.system == "linux" and self.which("nmcli"):
            try:
                active = {p[0] for p in (split_terse(l) for l in self.run(["nmcli", "-t", "-f", "NAME", "connection", "show", "--active"]).splitlines()) if p}

                for line in self.run(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"]).splitlines():
                    p = split_terse(line)

                    if len(p) >= 2 and p[1] in ("wireguard", "vpn"):
                        found.append({"name": p[0], "kind": "wireguard" if p[1] == "wireguard" else "openvpn/other", "via": "nmcli", "up": p[0] in active})
            except ConnError:
                pass

        if self.which("wg"):
            try:
                up = set(self.run(["wg", "show", "interfaces"], 8, check=False).split())
            except ConnError:
                up = set()

            import glob

            for conf in glob.glob("/etc/wireguard/*.conf"):
                name = conf.rsplit("/", 1)[-1][:-5]

                if not any(v["name"] == name for v in found):
                    found.append({"name": name, "kind": "wireguard", "via": "wg-quick", "up": name in up})

        if self.which("tailscale"):
            try:
                out = self.run(["tailscale", "status", "--json"], 8, check=False)
                state = json.loads(out).get("BackendState", "") if out.strip().startswith("{") else ""
                found.append({"name": "tailscale", "kind": "tailscale", "via": "tailscale", "up": state == "Running"})
            except (ConnError, ValueError):
                found.append({"name": "tailscale", "kind": "tailscale", "via": "tailscale", "up": False})

        return found

    def vpn_set(self, name: str, up: bool) -> dict:
        wanted = name.strip().lower()
        known = self.vpns()

        if not known:
            raise Missing("No VPN is set up here. Add a WireGuard or OpenVPN connection in network settings, or install Tailscale.")

        hit = [v for v in known if v["name"].lower() == wanted] or [v for v in known if wanted in v["name"].lower() or wanted in v["kind"]]

        if len(hit) != 1:
            raise ConnError(("No VPN matches '" + name + "'. " if not hit else f"'{name}' matches several VPNs. ") + "Configured: " + ", ".join(v["name"] for v in known) + ".")

        v = hit[0]

        if v["via"] == "nmcli":
            self.run(["nmcli", "connection", "up" if up else "down", "id", v["name"]], 40)
        elif v["via"] == "tailscale":
            self.run(["tailscale", "up" if up else "down"], 40)
        else:
            self.run(["sudo", "-n", "wg-quick", "up" if up else "down", v["name"]], 30)

        now = next((x for x in self.vpns() if x["name"] == v["name"]), v)

        return {**now, "verified": now["up"] == up, "message": f"VPN {v['name']} is {'on' if now['up'] else 'off'}."}

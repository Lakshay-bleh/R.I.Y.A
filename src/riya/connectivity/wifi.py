"""Wi-Fi: scan, connect (password asked for and kept in the vault), forget, show or share the password as text and a QR code,
hotspot on and off, signal, and a small download speed test.

Linux uses nmcli, Windows netsh, macOS networksetup. Windows and macOS are exercised with fake runners in tests."""

from __future__ import annotations

import io
import re
import time

from riya.connectivity.base import Backend, ConnError, split_terse


def vault_get(name: str):
    from riya.connect.secrets import get_secret

    return get_secret(name)


def vault_set(name: str, value: str):
    from riya.connect.secrets import set_secret

    return set_secret(name, value)


def vault_delete(name: str):
    from riya.connect.secrets import delete_secret

    return delete_secret(name)


def wifi_qr_text(ssid: str, password: str, security: str = "WPA") -> str:
    def esc(value: str) -> str:
        return re.sub(r'([\;,:"])', r"\\\1", value)

    kind = "nopass" if not password else security

    return f"WIFI:T:{kind};S:{esc(ssid)};" + (f"P:{esc(password)};" if password else "") + ";"


def qr_files(payload: str, folder, stem: str = "wifi") -> dict:
    """The QR as a PNG file and as text characters (for showing in a window or a terminal)."""

    import qrcode

    qr = qrcode.QRCode(border=2)
    qr.add_data(payload)
    qr.make(fit=True)
    buffer = io.StringIO()
    qr.print_ascii(out=buffer, invert=True)
    path = folder / f"{stem}-qr.png"
    qr.make_image().save(str(path))

    return {"qr_png": str(path), "qr_text": buffer.getvalue()}


class Wifi(Backend):
    def __init__(self, *args, vault=None, speed_get=None, clock=time.monotonic, **kw):
        super().__init__(*args, **kw)
        self.vault = vault or (vault_get, vault_set, vault_delete)
        self._get = speed_get
        self.clock = clock

    # ------------------------------------------------------------------ reading

    def scan(self) -> list[dict]:
        if self.system == "linux":
            self.need("nmcli", "Install NetworkManager.")

            try:
                self.run(["nmcli", "dev", "wifi", "rescan"], 15)
            except ConnError:
                pass  # a rescan is refused when one just ran; the cached list is still fine

            out = self.run(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY,CHAN", "dev", "wifi", "list"], 45)
            found = {}

            for line in out.splitlines():
                p = split_terse(line)

                if len(p) < 5 or not p[1]:
                    continue

                item = {"ssid": p[1], "signal": int(p[2]) if p[2].isdigit() else None, "security": p[3] or "open", "channel": p[4], "connected": p[0] == "*"}
                old = found.get(p[1])

                if old is None or (item["signal"] or 0) > (old["signal"] or 0) or item["connected"]:
                    found[p[1]] = item

            return sorted(found.values(), key=lambda n: -(n["signal"] or 0))

        if self.system == "windows":
            out = self.run(["netsh", "wlan", "show", "networks", "mode=bssid"], 30)
            nets, cur = [], None

            for line in out.splitlines():
                m = re.match(r"SSID \d+ : (.*)", line.strip())

                if m:
                    cur = {"ssid": m.group(1).strip(), "signal": None, "security": "open", "connected": False}
                    nets.append(cur)
                elif cur is not None and line.strip().startswith("Authentication"):
                    auth = line.split(":", 1)[1].strip()
                    cur["security"] = "open" if auth.lower() == "open" else auth
                elif cur is not None and line.strip().startswith("Signal") and cur["signal"] is None:
                    cur["signal"] = int(line.split(":", 1)[1].strip().rstrip("%") or 0)

            return [n for n in nets if n["ssid"]]

        out = self.run(["/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport", "-s"], 30)
        nets = []

        for line in out.splitlines()[1:]:
            m = re.match(r"\s*(.+?)\s+([0-9a-f:]{17})\s+(-\d+)\s+(\S+)\s+\S+\s+\S+\s+(.*)", line)

            if m:
                rssi = int(m.group(3))
                nets.append({"ssid": m.group(1), "signal": max(0, min(100, 2 * (rssi + 100))), "security": m.group(5).strip() or "open", "connected": False})

        return nets

    def status(self) -> dict:
        """The connection in use: network name, signal, address."""

        if self.system == "linux":
            self.need("nmcli", "Install NetworkManager.")
            out = self.run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "dev"])
            active = None

            for line in out.splitlines():
                p = split_terse(line)

                if len(p) >= 4 and p[1] == "wifi" and p[2].startswith("connected"):
                    active = {"device": p[0], "ssid": p[3]}

            if active is None:
                return {"connected": False, "summary": "Wi-Fi is not connected."}

            info = {}

            try:
                for line in self.run(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,RATE,CHAN,SECURITY", "dev", "wifi", "list", "ifname", active["device"]]).splitlines():
                    p = split_terse(line)

                    if p and p[0] == "*" and len(p) >= 6:
                        info = {"signal": int(p[2]) if p[2].isdigit() else None, "rate": p[3], "channel": p[4], "security": p[5] or "open"}
                        break

            except ConnError:
                pass

            ip = ""

            try:
                for line in self.run(["nmcli", "-t", "-f", "IP4.ADDRESS", "dev", "show", active["device"]]).splitlines():
                    if line.startswith("IP4.ADDRESS"):
                        ip = line.split(":", 1)[1].split("/")[0]
                        break

            except ConnError:
                pass

            active.update(info, connected=True, ip=ip)
            sig = f" at {active['signal']} percent signal" if active.get("signal") is not None else ""
            active["summary"] = f"Connected to {active['ssid']}{sig}."

            return active

        if self.system == "windows":
            out = self.run(["netsh", "wlan", "show", "interfaces"])
            vals = {k.strip(): v.strip() for k, _, v in (l.partition(":") for l in out.splitlines()) if v.strip()}

            if vals.get("State", "").lower() != "connected":
                return {"connected": False, "summary": "Wi-Fi is not connected."}

            sig = int(vals.get("Signal", "0%").rstrip("%") or 0)

            return {"connected": True, "ssid": vals.get("SSID", ""), "signal": sig, "summary": f"Connected to {vals.get('SSID', '')} at {sig} percent signal."}

        out = self.run(["networksetup", "-getairportnetwork", "en0"])
        m = re.search(r"Network: (.+)", out)

        if not m:
            return {"connected": False, "summary": "Wi-Fi is not connected."}

        return {"connected": True, "ssid": m.group(1).strip(), "summary": f"Connected to {m.group(1).strip()}."}

    # ------------------------------------------------------------------ changing

    def saved_networks(self) -> list[str]:
        if self.system == "linux":
            out = self.run(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"])

            return [p[0] for p in (split_terse(l) for l in out.splitlines()) if len(p) >= 2 and "wireless" in p[1]]

        if self.system == "windows":
            return re.findall(r"All User Profile\s*:\s*(.+)", self.run(["netsh", "wlan", "show", "profiles"]))

        return [l.strip() for l in self.run(["networksetup", "-listpreferredwirelessnetworks", "en0"]).splitlines()[1:] if l.strip()]

    def connect(self, ssid: str, password: str | None = None) -> dict:
        """Join a network. A secured network that is not saved needs its password: ask for it; once it works it is kept in the vault."""

        ssid = ssid.strip()
        key = f"wifi:{ssid}"
        saved = ssid in self.saved_networks()
        password = password or None

        if not password and not saved:
            password = self.vault[0](key)

            if not password:
                secured = next((n for n in self.scan() if n["ssid"].lower() == ssid.lower()), None)

                if secured is None:
                    raise ConnError(f"I cannot see a network called '{ssid}'. Nearby: " + ", ".join(n["ssid"] for n in self.scan()[:6]) + ".")

                ssid = secured["ssid"]

                if secured["security"] != "open":
                    return {"needs": "password", "ssid": ssid, "connected": False, "message": f"What is the password for {ssid}?"}

        if self.system == "linux":
            cmd = ["nmcli", "--wait", "40", "dev", "wifi", "connect", ssid]

            if password and not saved:
                cmd += ["password", password]
            elif saved:
                cmd = ["nmcli", "--wait", "40", "connection", "up", "id", ssid]

            self.run(cmd, 60)
        elif self.system == "windows":
            if not saved and password:
                profile = ('<?xml version="1.0"?><WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1"><name>%s</name>'
                           "<SSIDConfig><SSID><name>%s</name></SSID></SSIDConfig><connectionType>ESS</connectionType><connectionMode>auto</connectionMode>"
                           "<MSM><security><authEncryption><authentication>WPA2PSK</authentication><encryption>AES</encryption><useOneX>false</useOneX></authEncryption>"
                           "<sharedKey><keyType>passPhrase</keyType><protected>false</protected><keyMaterial>%s</keyMaterial></sharedKey></security></MSM></WLANProfile>")
                import os
                import tempfile
                from xml.sax.saxutils import escape

                fd, path = tempfile.mkstemp(suffix=".xml")

                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(profile % (escape(ssid), escape(ssid), escape(password)))

                try:
                    self.run(["netsh", "wlan", "add", "profile", f"filename={path}"])
                finally:
                    os.remove(path)

            self.run(["netsh", "wlan", "connect", f"name={ssid}"], 40)
        else:
            cmd = ["networksetup", "-setairportnetwork", "en0", ssid] + ([password] if password else [])
            out = self.run(cmd, 40)

            if "Failed" in out or "Could not" in out:
                raise ConnError(out.strip()[:200])

        now = self.status()
        ok = bool(now.get("connected")) and now.get("ssid") == ssid

        if ok and password and not saved:
            self.vault[1](key, password)

        return {"connected": ok, "ssid": ssid, "message": f"Connected to {ssid}." if ok else f"I tried to join {ssid} but it says: {now.get('summary')}", "status": now}

    def forget(self, ssid: str) -> dict:
        if ssid not in self.saved_networks():
            raise ConnError(f"'{ssid}' is not a saved network. Saved: " + (", ".join(self.saved_networks()) or "none") + ".")

        if self.system == "linux":
            self.run(["nmcli", "connection", "delete", "id", ssid])
        elif self.system == "windows":
            self.run(["netsh", "wlan", "delete", "profile", f"name={ssid}"])
        else:
            self.run(["networksetup", "-removepreferredwirelessnetwork", "en0", ssid])

        self.vault[2](f"wifi:{ssid}")

        return {"forgotten": ssid, "verified": ssid not in self.saved_networks()}

    def password(self, ssid: str | None = None, folder=None) -> dict:
        """The saved password of a network (the current one by default) as text and as a QR code others can scan."""

        ssid = ssid or self.status().get("ssid")

        if not ssid:
            raise ConnError("Wi-Fi is not connected, and no network name was given.")

        secret, security = None, "WPA"

        if self.system == "linux":
            secret = self.run(["nmcli", "-s", "-g", "802-11-wireless-security.psk", "connection", "show", "id", ssid]).strip()
        elif self.system == "windows":
            m = re.search(r"Key Content\s*:\s*(.*)", self.run(["netsh", "wlan", "show", "profile", f"name={ssid}", "key=clear"]))
            secret = m.group(1).strip() if m else ""
        else:
            secret = self.run(["security", "find-generic-password", "-wa", ssid]).strip()

        secret = secret or self.vault[0](f"wifi:{ssid}") or ""
        payload = wifi_qr_text(ssid, secret, security)

        if folder is None:
            from riya.paths import riya_home

            folder = riya_home()

        result = {"ssid": ssid, "password": secret or "(open network, no password)", "payload": payload, "message": f"The password for {ssid} is {secret}." if secret else f"{ssid} has no password."}

        try:
            result.update(qr_files(payload, folder))
        except Exception as error:
            result["qr_error"] = str(error)

        return result

    def hotspot(self, on: bool, ssid: str = "RIYA-Hotspot", password: str | None = None) -> dict:
        if self.system != "linux":
            if self.system == "windows":
                self.run(["powershell", "-NoProfile", "-Command",
                          "$p=[Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]; "
                          "$c=[Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]::GetInternetConnectionProfile(); "
                          f"$m=$p::CreateFromConnectionProfile($c); $null=$m.{'StartTetheringAsync' if on else 'StopTetheringAsync'}()"], 40)

                return {"hotspot": on}

            self.unsupported("The hotspot")

        self.need("nmcli", "Install NetworkManager.")

        if not on:
            self.run(["nmcli", "connection", "down", "Hotspot"])

            return {"hotspot": False, "message": "Hotspot is off."}

        dev = next((p[0] for p in (split_terse(l) for l in self.run(["nmcli", "-t", "-f", "DEVICE,TYPE", "dev"]).splitlines()) if len(p) > 1 and p[1] == "wifi"), None)

        if not dev:
            raise ConnError("There is no Wi-Fi adapter to share from.")

        key = "wifi:hotspot-password"
        password = password or self.vault[0](key)

        if not password:
            import secrets

            password = secrets.token_urlsafe(9)[:12]

        self.vault[1](key, password)
        self.run(["nmcli", "dev", "wifi", "hotspot", "ifname", dev, "ssid", ssid, "password", password], 40)

        return {"hotspot": True, "ssid": ssid, "password": password,
                "message": f"Hotspot {ssid} is on, password {password}. This Wi-Fi adapter is now sharing, so it is not joined to your home network until you turn the hotspot off."}

    # ------------------------------------------------------------------ speed

    SPEED_URLS = ("https://speed.cloudflare.com/__down?bytes=10000000", "https://proof.ovh.net/files/10Mb.dat")

    def speed_test(self, url: str | None = None, seconds: float = 8.0, limit: int = 10_000_000) -> dict:
        """Download a few megabytes and time it. A small test, no third-party tool needed."""

        get = self._get

        if get is None:
            import requests

            def get(u):
                return requests.get(u, stream=True, timeout=10, headers={"User-Agent": "Mozilla/5.0 (RIYA speed test)"})

        last = None

        for target in ([url] if url else list(self.SPEED_URLS)):
            start = self.clock()
            first = None
            total = 0

            try:
                response = get(target)

                if getattr(response, "status_code", 200) != 200:
                    raise ConnError(f"{target} answered {response.status_code}")

                for chunk in response.iter_content(65536):
                    if first is None:
                        first = self.clock() - start

                    total += len(chunk)

                    if total >= limit or self.clock() - start > seconds:
                        break

                response.close()
            except Exception as error:
                last = error

                continue

            if total < 100_000:
                last = ConnError("it sent almost nothing")

                continue

            elapsed = max(self.clock() - start - (first or 0), 1e-6)
            mbps = round((total) * 8 / max(self.clock() - start, 1e-6) / 1e6, 1)

            return {"download_mbps": mbps, "megabytes": round(total / 1e6, 1), "seconds": round(self.clock() - start, 1), "latency_ms": round((first or 0) * 1000),
                    "message": f"Download speed is about {mbps} megabits per second (first byte in {round((first or 0) * 1000)} milliseconds)."}

        raise ConnError(f"The speed test could not download anything: {last}")

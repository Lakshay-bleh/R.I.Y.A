"""Sharing between devices: send a file, link or clipboard to the phone and receive from it, print, scan, mount a network share,
Wake-on-LAN, and SSH hosts (saved hosts, run a command, copy files).

Phone: KDE Connect when installed, else adb (USB or wireless), else a one-time download link served by RIYA's own phone app."""

from __future__ import annotations

import json
import os
import re
import secrets
import shlex
import socket
import time
from pathlib import Path

from riya.connectivity.base import Backend, ConnError, Missing

# one-time download links for the phone app: token -> {path, expires}
SHARES: dict[str, dict] = {}
SHARE_SECONDS = 3600
SHARE_MAX_BYTES = 500 * 1024 * 1024


def add_share(path: str, clock=time.time) -> str:
    p = Path(path).expanduser().resolve()

    if not p.is_file():
        raise ConnError(f"{path} is not a file I can share.")

    if p.stat().st_size > SHARE_MAX_BYTES:
        raise ConnError("That file is over 500 MB, too big for the phone link.")

    now = clock()

    for token in [t for t, s in SHARES.items() if s["expires"] < now]:
        SHARES.pop(token, None)

    token = secrets.token_urlsafe(18)
    SHARES[token] = {"path": str(p), "expires": now + SHARE_SECONDS}

    return token


def get_share(token: str, clock=time.time) -> Path | None:
    s = SHARES.get(token)

    if not s or s["expires"] < clock():
        SHARES.pop(token, None)

        return None

    return Path(s["path"])


def clipboard_text(system: str, which, run) -> str:
    if system == "windows":
        return run(["powershell", "-NoProfile", "-Command", "Get-Clipboard"]).rstrip("\r\n")

    if system == "mac":
        return run(["pbpaste"])

    for cmd in (["wl-paste", "--no-newline"], ["xclip", "-selection", "clipboard", "-o"], ["xsel", "--clipboard", "--output"]):
        if which(cmd[0]):
            return run(cmd)

    raise Missing("I need wl-paste, xclip or xsel to read the clipboard.")


class Sharing(Backend):
    def __init__(self, *args, home=None, phone_url=None, **kw):
        super().__init__(*args, **kw)
        self.home = Path(home) if home else None
        self._phone_url = phone_url

    # ------------------------------------------------------------------ phone

    def _kde_device(self, name: str | None) -> str | None:
        if not self.which("kdeconnect-cli"):
            return None

        out = self.run(["kdeconnect-cli", "-a", "--id-name-only"], 10, check=False)
        found = [l.split(" ", 1) for l in out.splitlines() if l.strip()]

        if name:
            found = [f for f in found if name.lower() in (f[1] if len(f) > 1 else "").lower()]

        return found[0][0] if found else None

    def _adb_serial(self, name: str | None = None) -> str | None:
        if not self.which("adb"):
            return None

        lines = self.run(["adb", "devices"], 10, check=False).splitlines()[1:]
        serials = [l.split()[0] for l in lines if len(l.split()) >= 2 and l.split()[1] == "device"]

        return (next((s for s in serials if name and name.lower() in s.lower()), None) or (serials[0] if serials else None))

    def _web_link(self, path: str) -> str:
        token = add_share(path)
        base = self._phone_url() if self._phone_url else None

        if base is None:
            from riya.phone import certs
            from riya.phone.service import load_config

            cfg = load_config()
            port = cfg.get("port", 8723)
            scheme = "https" if cfg.get("https", True) else "http"
            ip = certs.lan_ip()
            s = socket.socket()
            s.settimeout(0.5)

            try:
                if s.connect_ex((ip, port)) != 0:
                    raise ConnError("No phone is connected by KDE Connect or a cable, and the RIYA phone app is off. Start it with: riya phone")
            finally:
                s.close()

            base = f"{scheme}://{ip}:{port}"

        return f"{base}/dl/{token}"

    def send(self, what: str, kind: str = "auto", device: str | None = None) -> dict:
        """Send a file, a link, or text (use what='clipboard' for the clipboard) to the phone."""

        text = what

        if what.strip().lower() == "clipboard":
            from riya.connectivity.base import run as plain

            text = clipboard_text(self.system, self.which, plain if self.run is plain else self.run)
            kind = "text"

        if kind == "auto":
            kind = "link" if re.match(r"https?://", what.strip()) else ("file" if Path(what).expanduser().is_file() else "text")

        kde = self._kde_device(device)

        if kde:
            if kind == "file":
                self.run(["kdeconnect-cli", "-d", kde, "--share", str(Path(what).expanduser())], 60)
            else:
                self.run(["kdeconnect-cli", "-d", kde, "--share-text", text], 20)

            return {"via": "KDE Connect", "kind": kind, "message": f"Sent {'the file' if kind == 'file' else 'it'} to your phone."}

        serial = self._adb_serial(device)

        if serial:
            if kind == "file":
                p = Path(what).expanduser()
                self.run(["adb", "-s", serial, "push", str(p), f"/sdcard/Download/{p.name}"], 120)

                return {"via": "adb", "kind": kind, "message": f"Copied {p.name} to the Download folder on your phone."}

            if kind == "link":
                self.run(["adb", "-s", serial, "shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", text.strip()], 20)

                return {"via": "adb", "kind": kind, "message": "Opened the link on your phone."}

            self.run(["adb", "-s", serial, "shell", "am", "start", "-a", "android.intent.action.SEND", "-t", "text/plain", "--es", "android.intent.extra.TEXT", text], 20)

            return {"via": "adb", "kind": kind, "message": "Opened the share sheet on your phone with the text."}

        if kind == "file":
            link = self._web_link(what)

            return {"via": "RIYA phone app link", "kind": kind, "link": link, "message": f"No phone is connected by cable or KDE Connect. Open this on the phone (same Wi-Fi, valid one hour): {link}"}

        raise ConnError("No phone is reachable. Install KDE Connect and pair it, plug the phone in with USB debugging on, or start the RIYA phone app (riya phone).")

    def receive(self, device: str | None = None, folder: str | None = None) -> dict:
        """Fetch the newest file from the phone's Download folder (adb). KDE Connect puts received files in your Downloads on its own."""

        serial = self._adb_serial(device)
        dest = Path(folder).expanduser() if folder else (self.home or Path.home()) / "Downloads" / "from-phone"

        if not serial:
            if self.which("kdeconnect-cli"):
                return {"via": "KDE Connect", "message": "Send files from the phone with Share, KDE Connect; they arrive in your Downloads folder by themselves."}

            raise ConnError("No phone is connected by cable. Plug it in with USB debugging on, or install KDE Connect.")

        out = self.run(["adb", "-s", serial, "shell", "ls", "-t", "/sdcard/Download"], 20)
        names = [l.strip() for l in out.splitlines() if l.strip() and not l.startswith("ls:")]

        if not names:
            raise ConnError("The phone's Download folder is empty.")

        dest.mkdir(parents=True, exist_ok=True)
        self.run(["adb", "-s", serial, "pull", f"/sdcard/Download/{names[0]}", str(dest / names[0])], 120)

        return {"via": "adb", "path": str(dest / names[0]), "message": f"Got {names[0]} from your phone, saved in {dest}."}

    # ------------------------------------------------------------------ print and scan

    def printers(self) -> dict:
        self.need("lpstat", "Install CUPS.")
        out = self.run(["lpstat", "-p", "-d"], 10, check=False)
        names = re.findall(r"^printer (\S+) (.*)$", out, re.M)
        default = re.search(r"system default destination: (\S+)", out)
        printers = [{"name": n, "state": s.split(".")[0].strip(), "default": bool(default and default.group(1) == n)} for n, s in names]

        return {"printers": printers, "default": default.group(1) if default else "",
                "summary": f"{len(printers)} printer{'s' if len(printers) != 1 else ''}: " + ", ".join(p["name"] + (" (default)" if p["default"] else "") for p in printers) + "." if printers else "No printers are set up."}

    def print_file(self, path: str, printer: str | None = None, copies: int = 1) -> dict:
        p = Path(path).expanduser()

        if not p.is_file():
            raise ConnError(f"{path} is not a file.")

        if self.system == "windows":
            self.run(["powershell", "-NoProfile", "-Command", f"Start-Process -FilePath {shlex.quote(str(p))} -Verb Print"], 30)

            return {"message": f"Sent {p.name} to the default printer."}

        self.need("lp", "Install CUPS.")
        cmd = ["lp"] + (["-d", printer] if printer else []) + (["-n", str(max(1, min(int(copies), 50)))] if copies and int(copies) > 1 else []) + [str(p)]
        out = self.run(cmd, 30).strip()

        return {"message": f"Printing {p.name}." + ("" if not out else f" ({out})"), "job": out}

    def scanners(self) -> dict:
        self.need("scanimage", "Install sane-utils.")
        out = self.run(["scanimage", "-L"], 20, check=False)
        found = re.findall(r"device `([^']+)' is a (.*)", out)

        return {"scanners": [{"device": d, "name": n} for d, n in found],
                "summary": f"{len(found)} scanner{'s' if len(found) != 1 else ''}: " + ", ".join(n for _, n in found) + "." if found else "I see no scanners."}

    def scan_page(self, path: str | None = None, device: str | None = None) -> dict:
        found = self.scanners()["scanners"]

        if not found:
            raise ConnError("I see no scanner. Is it on and connected?")

        dev = device or found[0]["device"]
        dest = Path(path).expanduser() if path else (self.home or Path.home()) / "Pictures" / time.strftime("scan-%Y%m%d-%H%M%S.png")
        dest.parent.mkdir(parents=True, exist_ok=True)
        self.run(["scanimage", "-d", dev, "--format=png", "-o", str(dest)], 120)

        return {"path": str(dest), "message": f"Scanned a page to {dest}."}

    # ------------------------------------------------------------------ network shares, wake on lan

    def mount_share(self, address: str, user: str | None = None, mount_point: str | None = None) -> dict:
        """Mount smb://host/share or an NFS export (host:/path)."""

        if address.startswith("smb://") or address.startswith("//"):
            url = address if address.startswith("smb://") else "smb:" + address

            if self.system == "linux":
                self.need("gio", "Install the gvfs tools.")
                host = re.sub(r"^smb://([^/]+)/.*", r"\1", url)
                pw = None

                if user:
                    from riya.connect.secrets import get_secret

                    pw = get_secret(f"smb:{host}:{user}")

                uid = getattr(os, "getuid", lambda: 1000)()
                out = self.run(["gio", "mount", url] + (["--anonymous"] if not user else []), 30, input=(f"{user}\n\n{pw or ''}\n" if user else None))

                return {"mounted": url, "message": f"Mounted {url}. Find it in your file manager under Network, or in /run/user/{uid}/gvfs.", "detail": out.strip()}

            if self.system == "windows":
                self.run(["net", "use", url.replace("smb:", "").replace("/", "\\")], 30)

                return {"mounted": url, "message": f"Mounted {url}."}

            self.run(["open", url], 20)

            return {"mounted": url, "message": f"Opened {url} in Finder."}

        if re.match(r"[\w.-]+:/", address):
            if self.system != "linux" and self.system != "mac":
                self.unsupported("NFS")

            if not mount_point:
                raise ConnError("Where should it go? Give an empty folder to mount it on.")

            self.run(["sudo", "-n", "mount", "-t", "nfs", address, mount_point], 40)

            return {"mounted": address, "message": f"Mounted {address} on {mount_point}."}

        raise ConnError("I mount smb://host/share or host:/export (NFS).")

    def wake(self, mac: str, broadcast: str = "255.255.255.255", port: int = 9, sock_factory=socket.socket) -> dict:
        """Send a Wake-on-LAN packet (needs the other computer's hardware address)."""

        clean = re.sub(r"[^0-9a-fA-F]", "", mac).lower()

        if len(clean) != 12:
            raise ConnError(f"'{mac}' is not a hardware address (it looks like aa:bb:cc:dd:ee:ff).")

        packet = b"\xff" * 6 + bytes.fromhex(clean) * 16
        s = sock_factory(socket.AF_INET, socket.SOCK_DGRAM)

        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.sendto(packet, (broadcast, port))
        finally:
            s.close()

        return {"sent": True, "mac": ":".join(clean[i:i + 2] for i in range(0, 12, 2)), "message": "Sent the wake-up signal. It can take up to a minute to start."}

    # ------------------------------------------------------------------ ssh

    def _hosts_file(self) -> Path:
        from riya.paths import riya_home

        return (self.home or riya_home()) / "ssh_hosts.json"

    def hosts(self) -> dict:
        saved = {}

        try:
            saved = json.loads(self._hosts_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass

        hosts = [{"name": k, **v, "source": "saved"} for k, v in saved.items()]
        cfg = Path.home() / ".ssh" / "config"

        try:
            for line in cfg.read_text(encoding="utf-8", errors="ignore").splitlines():
                m = re.match(r"\s*Host\s+(.+)", line, re.I)

                for alias in (m.group(1).split() if m else []):
                    if not any(c in alias for c in "*?!") and not any(h["name"] == alias for h in hosts):
                        hosts.append({"name": alias, "target": alias, "source": "~/.ssh/config"})
        except OSError:
            pass

        return {"hosts": hosts, "summary": ("SSH hosts: " + ", ".join(h["name"] for h in hosts) + ".") if hosts else "No SSH hosts saved yet."}

    def save_host(self, name: str, target: str, port: int = 22, key: str | None = None) -> dict:
        if not re.fullmatch(r"[\w.-]+", name) or not re.fullmatch(r"[\w.@:-]+", target):
            raise ConnError("Use a simple name and a target like user@host.")

        path = self._hosts_file()
        saved = {}

        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass

        saved[name] = {"target": target, "port": int(port), **({"key": key} if key else {})}
        path.write_text(json.dumps(saved, indent=2), encoding="utf-8")

        return {"saved": name, "message": f"Saved {name} as {target}."}

    def _ssh_args(self, host: str) -> tuple[list[str], str]:
        found = next((h for h in self.hosts()["hosts"] if h["name"] == host), None)

        if found is None:
            if not re.fullmatch(r"[\w.@:-]+", host):
                raise ConnError(f"'{host}' is not a host I know. Saved: " + ", ".join(h["name"] for h in self.hosts()["hosts"]) + ".")

            found = {"target": host}

        args = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "StrictHostKeyChecking=accept-new"]

        if found.get("port") and int(found["port"]) != 22:
            args += ["-p", str(found["port"])]

        if found.get("key"):
            args += ["-i", found["key"]]

        return args, found["target"]

    def ssh_run(self, host: str, command: str, timeout: float = 60) -> dict:
        self.need("ssh", "Install an OpenSSH client.")
        args, target = self._ssh_args(host)
        started = time.monotonic()
        out = self.run(["ssh", *args, target, command], timeout)

        return {"host": host, "output": out[-4000:], "seconds": round(time.monotonic() - started, 2), "message": out.strip()[-300:] or "Done, no output."}

    def ssh_copy(self, host: str, source: str, destination: str, direction: str = "to") -> dict:
        self.need("scp", "Install an OpenSSH client.")
        args, target = self._ssh_args(host)
        scp = [a if a != "-p" else "-P" for a in args]
        remote = f"{target}:{destination if direction == 'to' else source}"

        if direction == "to":
            if not Path(source).expanduser().exists():
                raise ConnError(f"{source} does not exist.")

            self.run(["scp", "-r", *scp, str(Path(source).expanduser()), remote], 300)
        else:
            self.run(["scp", "-r", *scp, remote, str(Path(destination).expanduser())], 300)

        return {"message": f"Copied {'to' if direction == 'to' else 'from'} {host}."}

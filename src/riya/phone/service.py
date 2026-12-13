"""Runs the phone server inside the daemon and remembers whether it should be on."""

from __future__ import annotations

import json
import threading

from riya.paths import riya_home
from riya.phone import certs
from riya.phone.server import PhoneServer
from riya.phone.store import PairingGate, PhoneStore

DEFAULT_PORT = 8723


def config_file():
    return riya_home() / "phone.json"


def load_config() -> dict:
    try:
        return json.loads(config_file().read_text(encoding="utf-8"))

    except (OSError, ValueError):
        return {}


def save_config(**changes) -> dict:
    data = {**load_config(), **changes}
    config_file().write_text(json.dumps(data, indent=2), encoding="utf-8")

    return data


class PhoneService:
    def __init__(self, state, store: PhoneStore | None = None, gate: PairingGate | None = None, stt=None, speaker=None):
        self.state = state
        self.store = store or PhoneStore()
        self.gate = gate or PairingGate()
        self.server: PhoneServer | None = None
        self.tunnel = None
        self.tunnel_url: str | None = None
        self._stt, self._speaker = stt, speaker

    def running(self) -> bool:
        return self.server is not None

    def start(self, port: int | None = None, https: bool = True, host: str = "0.0.0.0") -> dict:
        if self.server is not None:
            return self.info()

        port = port if port is not None else load_config().get("port", DEFAULT_PORT)
        ip = certs.lan_ip()
        cert = certs.ensure_cert(ip) if https else None

        try:
            self.server = PhoneServer(self.state, host, port, self.store, self.gate, cert, self._stt, self._speaker)

        except OSError:
            self.server = PhoneServer(self.state, host, 0, self.store, self.gate, cert, self._stt, self._speaker)

        threading.Thread(target=self.server.serve_forever, daemon=True, name="riya-phone").start()
        save_config(enabled=True, port=self.server.port, https=https)

        return self.info()

    def stop(self) -> None:
        self.close_tunnel()

        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

        save_config(enabled=False, anywhere=False)

    def info(self) -> dict:
        if self.server is None:
            return {"running": False, "phones": self.store.list()}

        scheme = "https" if self.server.https else "http"

        return {"running": True, "url": f"{scheme}://{certs.lan_ip()}:{self.server.port}", "port": self.server.port,
                "https": self.server.https, "anywhere": self.tunnel_url, "phones": self.store.list()}

    def pair_code(self, ttl: float | None = None) -> dict:
        if self.server is None:
            raise RuntimeError("The phone server is off. Start it with: riya phone")

        code, token = self.gate.new(ttl)
        info = self.info()
        base = info["anywhere"] or info["url"]

        return {"code": code, "link": f"{base}/p/{token}", "url": info["url"], "anywhere": info["anywhere"], "expires_in": int(min(ttl, self.gate.MAX_TTL)) if ttl else int(self.gate.TTL)}

    def open_tunnel(self, ask) -> str:
        from riya.phone import tunnel

        if self.server is None:
            raise RuntimeError("Start the phone server first.")

        self.tunnel_url, self.tunnel = tunnel.open_tunnel(self.server.port, ask)
        save_config(anywhere=True)

        return self.tunnel_url

    def close_tunnel(self) -> None:
        if self.tunnel is not None:
            self.tunnel.stop()

        self.tunnel = self.tunnel_url = None

    def autostart(self) -> None:
        """Called when the daemon starts: bring the phone server back if it was on."""

        if load_config().get("enabled"):
            try:
                self.start(https=load_config().get("https", True))
            except Exception:
                pass


def save_pairing_qr(link: str, path) -> str:
    """The pairing link as a QR picture (a PNG) that can be sent to the phone's owner."""

    import qrcode

    qr = qrcode.QRCode(border=4, box_size=12)
    qr.add_data(link)
    qr.make(fit=True)
    qr.make_image(fill_color="black", back_color="white").save(str(path))

    return str(path)

"""Talk to a paired device."""

from __future__ import annotations

import json
import time

from riya.devices import auth
from riya.devices.registry import DeviceStore


class DeviceError(RuntimeError):
    pass


class DeviceClient:
    def __init__(self, store: DeviceStore | None = None, session=None):
        self.store = store or DeviceStore()
        self._session = session

    @property
    def session(self):
        if self._session is None:
            import requests

            self._session = requests.Session()

        return self._session

    def pair(self, host: str, port: int, code: str, local_port: int = 0) -> dict:
        """Redeem a code shown on the other device and remember it."""

        me = self.store.identity()

        try:
            response = self.session.post(f"http://{host}:{int(port)}/pair", timeout=10, json={
                "code": code, "device_id": me["id"], "name": me["name"], "port": local_port})

        except Exception as error:
            raise DeviceError(f"Could not reach {host}:{port}: {error}") from error

        if response.status_code != 200:
            raise DeviceError(f"Pairing refused: {response.json().get('error', response.status_code)}")

        data = response.json()
        self.store.add_peer(data["device_id"], data["name"], host, data["port"], data["secret"])

        return data

    def request(self, peer: str, method: str, path: str, body: dict | None = None, timeout: float = 30):
        peer_id = self.store.find(peer)

        if peer_id is None:
            raise DeviceError(f"No paired device '{peer}'. See: riya devices list")

        info = self.store.peers()[peer_id]
        secret = self.store.secret(peer_id)
        raw = json.dumps(body).encode() if body is not None else b""
        me = self.store.identity()
        headers = {**auth.headers(me["id"], secret, method, path, raw), "Content-Type": "application/json"}

        try:
            response = self.session.request(method, f"http://{info['host']}:{info['port']}{path}", data=raw,
                                            headers=headers, timeout=timeout)

        except Exception as error:
            raise DeviceError(f"{info['name']} is not reachable: {error}") from error

        if response.status_code >= 400:
            raise DeviceError(f"{info['name']} refused: {response.json().get('error', response.status_code)}")

        return response.json()

    def info(self, peer: str) -> dict:
        return self.request(peer, "GET", "/device/info")

    def run_tool(self, peer: str, tool: str, arguments: dict | None = None) -> dict:
        return self.request(peer, "POST", "/device/tool", {"tool": tool, "arguments": arguments or {}})

    def run_goal(self, peer: str, goal: str, timeout: float = 600, poll: float = 0.5) -> dict:
        job = self.request(peer, "POST", "/device/do", {"goal": goal})["job"]
        deadline = time.monotonic() + timeout

        while time.monotonic() < deadline:
            state = self.request(peer, "GET", f"/device/job/{job}")

            if state["status"] != "running":
                return state

            time.sleep(poll)

        raise DeviceError("Timed out waiting for the other device")

"""Bluetooth: scan, pair, connect, disconnect, trust, remove, battery levels, and switch the sound to a Bluetooth device.

Linux uses bluetoothctl. macOS uses blueutil when installed. Windows can list devices only (no pairing from a script)."""

from __future__ import annotations

import re

from riya.connectivity.base import Backend, ConnError

MAC = r"[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}"


class Bluetooth(Backend):
    def __init__(self, *args, sound=None, **kw):
        super().__init__(*args, **kw)
        self.sound = sound

    def _need_linux(self):
        if self.system == "mac":
            self.need("blueutil", "Install it with: brew install blueutil")

            return

        if self.system != "linux":
            self.unsupported("Pairing Bluetooth from here")

        self.need("bluetoothctl", "Install bluez.")

    def _info(self, address: str) -> dict:
        out = self.run(["bluetoothctl", "info", address])
        vals = {k.strip(): v.strip() for k, _, v in (l.partition(":") for l in out.splitlines()) if v.strip()}
        battery = re.search(r"Battery Percentage:\s*0x[0-9a-fA-F]+ \((\d+)\)", out)
        name = vals.get("Alias") or vals.get("Name") or address

        return {"address": address, "name": name, "paired": vals.get("Paired") == "yes", "connected": vals.get("Connected") == "yes", "trusted": vals.get("Trusted") == "yes",
                "battery": int(battery.group(1)) if battery else None, "icon": vals.get("Icon", ""), "audio": "audio" in vals.get("Icon", "") or "Audio Sink" in out}

    def devices(self, paired_only: bool = False) -> list[dict]:
        """Known devices (paired, or seen in the last scan) with their state and battery."""

        if self.system == "windows":
            out = self.run(["powershell", "-NoProfile", "-Command", "Get-PnpDevice -Class Bluetooth | Where-Object {$_.FriendlyName} | ForEach-Object { $_.FriendlyName + '|' + $_.Status }"])

            return [{"address": "", "name": n, "connected": s.strip() == "OK", "paired": True, "trusted": True, "battery": None}
                    for n, _, s in (l.partition("|") for l in out.splitlines() if "|" in l)]

        if self.system == "mac":
            self._need_linux()
            import json

            data = json.loads(self.run(["blueutil", "--paired", "--format", "json"]))

            return [{"address": d["address"], "name": d.get("name", d["address"]), "paired": True, "connected": bool(d.get("connected")), "trusted": True, "battery": None} for d in data]

        self._need_linux()
        out = self.run(["bluetoothctl", "devices", "Paired"] if paired_only else ["bluetoothctl", "devices"])
        found = []

        for line in out.splitlines():
            m = re.match(rf"Device ({MAC}) (.*)", line)

            if m:
                try:
                    found.append(self._info(m.group(1)))
                except ConnError:
                    found.append({"address": m.group(1), "name": m.group(2), "paired": False, "connected": False, "trusted": False, "battery": None})

        return found

    def scan(self, seconds: int = 8) -> list[dict]:
        """Look for nearby devices for a few seconds. Nothing is paired."""

        self._need_linux()

        if self.system == "linux":
            self.run(["bluetoothctl", "--timeout", str(int(seconds)), "scan", "on"], seconds + 10, check=False)

        elif self.system == "mac":
            return self.devices()

        return self.devices()

    def battery(self) -> list[dict]:
        return [{"name": d["name"], "battery": d["battery"], "connected": d["connected"]} for d in self.devices() if d.get("battery") is not None]

    def find(self, name: str) -> dict:
        wanted = re.sub(r"^(?:my|the|your)\s+", "", name.strip().lower())
        known = self.devices()

        if re.fullmatch(MAC, name.strip()):
            hit = [d for d in known if d["address"].lower() == wanted]
        else:
            hit = [d for d in known if d["name"].lower() == wanted] or [d for d in known if wanted in d["name"].lower()]

            generic = {"earbuds": ("bud", "airpod", "earphone"), "buds": ("bud", "airpod", "earphone"), "airpods": ("airpod",), "headphones": ("head", "bud", "airpod"),
                       "headphone": ("head", "bud", "airpod"), "headset": ("head", "bud"), "speaker": ("speaker", "bar", "boom", "sound")}

            if not hit and wanted in generic:
                hit = [d for d in known if any(w in d["name"].lower() for w in generic[wanted])] or [d for d in known if d.get("audio")]

        if not hit:
            raise ConnError(f"No Bluetooth device matches '{name}'. I know: " + (", ".join(d["name"] for d in known) or "none") + ". Ask me to scan if it is new.")

        if len(hit) > 1 and len({d["name"] for d in hit}) == 1:
            return next((d for d in hit if d["connected"]), next((d for d in hit if d["paired"]), hit[0]))

        if len(hit) > 1 and not any(d["name"].lower() == wanted for d in hit):
            connected = [d for d in hit if d["connected"]]

            if len(connected) != 1:
                raise ConnError(f"'{name}' matches several devices: " + ", ".join(d["name"] for d in hit) + ". Which one?")

            return connected[0]

        return hit[0]

    def _do(self, verb: str, name: str) -> dict:
        if self.system == "windows":
            self.unsupported("Changing Bluetooth devices from here")

        d = self.find(name)

        if self.system == "mac":
            self.run(["blueutil", f"--{verb}", d["address"]], 30)
        else:
            self.run(["bluetoothctl", "--timeout", "20", verb, d["address"]], 40)

        return self.find(d["address"])

    def pair(self, name: str) -> dict:
        d = self._do("pair", name)

        try:
            self.run(["bluetoothctl", "trust", d["address"]]) if self.system == "linux" else None
        except ConnError:
            pass

        return {**d, "verified": d["paired"], "message": f"Paired with {d['name']}." if d["paired"] else f"I tried to pair with {d['name']} but it is not paired."}

    def connect(self, name: str) -> dict:
        d = self._do("connect", name)

        return {**d, "verified": d["connected"], "message": f"Connected to {d['name']}." if d["connected"] else f"{d['name']} did not connect. Is it on and close by?"}

    def disconnect(self, name: str) -> dict:
        d = self._do("disconnect", name)

        return {**d, "verified": not d["connected"], "message": f"Disconnected {d['name']}." if not d["connected"] else f"{d['name']} is still connected."}

    def trust(self, name: str) -> dict:
        self.need("bluetoothctl", "Install bluez.")
        d = self._do("trust", name)

        return {**d, "verified": d["trusted"], "message": f"{d['name']} is trusted." if d["trusted"] else "It did not take."}

    def remove(self, name: str) -> dict:
        d = self.find(name)
        self.run(["blueutil", "--unpair", d["address"]] if self.system == "mac" else ["bluetoothctl", "remove", d["address"]])
        gone = not any(x["address"] == d["address"] for x in self.devices())

        return {"removed": d["name"], "verified": gone, "message": f"Removed {d['name']}." if gone else f"{d['name']} is still listed."}

    def use_for_sound(self, name: str) -> dict:
        """Connect an audio device (if needed) and send the sound to it."""

        d = self.find(name)

        if not d["connected"]:
            d = self.connect(d["address"])

            if not d["connected"]:
                return d

        sound = self.sound

        if sound is None:
            from riya.sound import Sound

            sound = Sound()

        last = None

        for attempt in range(4):  # the audio device shows up a moment after the link is made
            try:
                last = sound.switch("output", d["name"])
                break
            except Exception as error:
                last = {"now": "", "verified": False, "error": str(error)}

                if attempt < 3:
                    import time

                    time.sleep(1.0)

        ok = bool(last and last.get("verified"))

        return {**d, "verified": ok, "sound_now": last.get("now") if last else "",
                "message": f"Sound is now going to {d['name']}." if ok else f"{d['name']} is connected but I could not move the sound to it: {last.get('error', last.get('now'))}"}

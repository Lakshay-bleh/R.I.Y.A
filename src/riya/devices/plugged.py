"""What is plugged into this computer: USB devices, drives, cameras, phones (adb) and Bluetooth gadgets with their batteries.

Linux uses lsusb, lsblk, udisksctl, v4l2-ctl, adb and bluetoothctl. Windows and macOS have thin
backends (PowerShell, system_profiler, diskutil) exercised in tests with a fake runner."""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess


class DeviceError(RuntimeError):
    pass


def run(cmd: list[str], timeout: float = 15) -> str:
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")

    except FileNotFoundError as error:
        raise DeviceError(f"{cmd[0]} is not installed") from error

    except subprocess.TimeoutExpired as error:
        raise DeviceError(f"{cmd[0]} timed out") from error

    if done.returncode != 0:
        raise DeviceError((done.stderr or done.stdout).strip()[:300] or f"{cmd[0]} failed")

    return done.stdout


def human_size(value) -> str:
    return str(value) if value else ""


class LinuxDevices:
    def __init__(self, runner=run):
        self.run = runner

    def usb(self) -> list[dict]:
        found = []

        for line in self.run(["lsusb"]).splitlines():
            m = re.match(r"Bus (\d+) Device (\d+): ID ([0-9a-f]{4}:[0-9a-f]{4})\s*(.*)", line)

            if m and "root hub" not in m.group(4):
                found.append({"bus": m.group(1), "device": m.group(2), "id": m.group(3), "name": m.group(4).strip() or "unknown device"})

        return found

    def drives(self) -> list[dict]:
        data = json.loads(self.run(["lsblk", "-J", "-o", "NAME,PATH,TYPE,SIZE,MOUNTPOINTS,RM,LABEL,TRAN,FSTYPE,MODEL,HOTPLUG"]))
        found = []

        for disk in data.get("blockdevices", []):
            if disk.get("type") != "disk":
                continue

            parts = disk.get("children", []) or []
            mounts = [m for p in [disk] + parts for m in (p.get("mountpoints") or []) if m]
            found.append({"device": disk.get("path") or "/dev/" + disk["name"], "name": (disk.get("model") or disk["name"]).strip(), "size": disk.get("size"),
                          "removable": bool(disk.get("rm") or disk.get("hotplug") or disk.get("tran") == "usb"), "transport": disk.get("tran") or "",
                          "partitions": [{"device": p.get("path") or "/dev/" + p["name"], "label": p.get("label") or "", "size": p.get("size"),
                                          "fstype": p.get("fstype") or "", "mounted_at": next((m for m in (p.get("mountpoints") or []) if m), "")}
                                         for p in parts if p.get("type") == "part"],
                          "mounted": bool(mounts), "system": any(m in ("/", "/boot", "/boot/efi", "/usr") for m in mounts)})

        return found

    def mount(self, device: str) -> str:
        out = self.run(["udisksctl", "mount", "-b", device])

        return out.strip()

    def unmount(self, device: str) -> str:
        return self.run(["udisksctl", "unmount", "-b", device]).strip()

    def eject(self, device: str) -> str:
        for disk in self.drives():
            if disk["device"] == device or any(p["device"] == device for p in disk["partitions"]):
                for part in disk["partitions"]:
                    if part["mounted_at"]:
                        self.unmount(part["device"])

                break

        return self.run(["udisksctl", "power-off", "-b", device]).strip() or f"{device} is safe to remove"

    def cameras(self) -> list[dict]:
        found = []
        out = self.run(["v4l2-ctl", "--list-devices"])
        current = None

        for line in out.splitlines():
            if line and not line.startswith(("\t", " ")):
                current = {"name": re.sub(r"\s*\(.*\)\s*:?$", "", line.strip().rstrip(":")).split(":")[0].strip(), "devices": []}
                found.append(current)

            elif current is not None and line.strip().startswith("/dev/video"):
                current["devices"].append(line.strip())

        return [c for c in found if c["devices"]]

    def phones(self) -> list[dict]:
        out = self.run(["adb", "devices", "-l"])
        found = []

        for line in out.splitlines()[1:]:
            parts = line.split()

            if len(parts) >= 2 and not line.startswith("*"):
                info = dict(p.split(":", 1) for p in parts[2:] if ":" in p)
                found.append({"serial": parts[0], "state": parts[1], "model": info.get("model", "").replace("_", " "), "usb": info.get("usb", "")})

        return found

    def bluetooth(self) -> list[dict]:
        found = []

        for line in self.run(["bluetoothctl", "devices"]).splitlines():
            m = re.match(r"Device ([0-9A-F:]{17}) (.*)", line)

            if not m:
                continue

            try:
                info = self.run(["bluetoothctl", "info", m.group(1)])

            except DeviceError:
                continue

            battery = re.search(r"Battery Percentage: 0x[0-9a-f]+ \((\d+)\)", info)
            found.append({"address": m.group(1), "name": m.group(2), "connected": "Connected: yes" in info, "paired": "Paired: yes" in info,
                          "battery": int(battery.group(1)) if battery else None})

        return found


class WindowsDevices:
    def __init__(self, runner=run):
        self.run = runner

    def _ps(self, script: str) -> list:
        out = self.run(["powershell", "-NoProfile", "-Command", script + " | ConvertTo-Json -Compress"]).strip()
        data = json.loads(out) if out else []

        return data if isinstance(data, list) else [data]

    def usb(self):
        return [{"bus": "", "device": "", "id": d.get("InstanceId", "")[:30], "name": d.get("FriendlyName") or "USB device"}
                for d in self._ps("Get-PnpDevice -PresentOnly -Class USB | Select FriendlyName,InstanceId")]

    def drives(self):
        return [{"device": d["DeviceID"], "name": d.get("VolumeName") or d["DeviceID"], "size": d.get("Size"), "removable": d.get("DriveType") == 2,
                 "transport": "", "partitions": [], "mounted": True, "system": d["DeviceID"].upper().startswith("C")}
                for d in self._ps("Get-CimInstance Win32_LogicalDisk | Select DeviceID,VolumeName,Size,DriveType")]

    def mount(self, device):
        raise DeviceError("Windows mounts drives by itself.")

    def unmount(self, device):
        raise DeviceError("Use eject on Windows.")

    def eject(self, device):
        self.run(["powershell", "-NoProfile", "-Command",
                  f"(New-Object -comObject Shell.Application).Namespace(17).ParseName('{device}').InvokeVerb('Eject')"])

        return f"{device} ejected"

    def cameras(self):
        return [{"name": d.get("FriendlyName", "camera"), "devices": []} for d in self._ps("Get-PnpDevice -PresentOnly -Class Camera | Select FriendlyName")]

    phones = LinuxDevices.phones

    def bluetooth(self):
        return [{"address": "", "name": d.get("FriendlyName", ""), "connected": d.get("Status") == "OK", "paired": True, "battery": None}
                for d in self._ps("Get-PnpDevice -Class Bluetooth | Select FriendlyName,Status")]


class MacDevices:
    def __init__(self, runner=run):
        self.run = runner

    def usb(self):
        out = self.run(["system_profiler", "SPUSBDataType", "-json"])
        found = []

        def walk(items):
            for item in items:
                if "_name" in item:
                    found.append({"bus": "", "device": "", "id": item.get("product_id", ""), "name": item["_name"]})

                walk(item.get("_items", []))

        walk(json.loads(out).get("SPUSBDataType", []))

        return found

    def drives(self):
        out = self.run(["diskutil", "list", "-plist", "external"])

        return [{"device": line.strip(), "name": line.strip(), "size": None, "removable": True, "transport": "", "partitions": [], "mounted": True, "system": False}
                for line in re.findall(r"<string>(disk\d+)</string>", out)]

    def mount(self, device):
        return self.run(["diskutil", "mount", device]).strip()

    def unmount(self, device):
        return self.run(["diskutil", "unmount", device]).strip()

    def eject(self, device):
        return self.run(["diskutil", "eject", device]).strip()

    def cameras(self):
        out = self.run(["system_profiler", "SPCameraDataType", "-json"])

        return [{"name": c.get("_name", "camera"), "devices": []} for c in json.loads(out).get("SPCameraDataType", [])]

    phones = LinuxDevices.phones

    def bluetooth(self):
        out = self.run(["system_profiler", "SPBluetoothDataType", "-json"])
        found = []

        for block in json.loads(out).get("SPBluetoothDataType", []):
            for key in ("device_connected", "device_not_connected"):
                for entry in block.get(key, []):
                    for name, info in entry.items():
                        battery = info.get("device_batteryLevelMain", "").rstrip("%")
                        found.append({"address": info.get("device_address", ""), "name": name, "connected": key == "device_connected", "paired": True,
                                      "battery": int(battery) if battery.isdigit() else None})

        return found


def make_backend(system: str | None = None, runner=None):
    system = system or platform.system()
    cls = {"Windows": WindowsDevices, "Darwin": MacDevices}.get(system, LinuxDevices)

    return cls(runner) if runner else cls()


class Devices:
    def __init__(self, backend=None):
        self.backend = backend or make_backend()

    def _safe(self, name: str):
        try:
            return getattr(self.backend, name)()

        except DeviceError as error:
            return {"unavailable": str(error)}

    def plugged(self) -> dict:
        """Everything attached right now, with a sentence for speaking."""

        usb, drives = self._safe("usb"), self._safe("drives")
        cameras, phones, bluetooth = self._safe("cameras"), self._safe("phones"), self._safe("bluetooth")
        removable = [d for d in drives if isinstance(d, dict) and d.get("removable") and "unavailable" not in d] if isinstance(drives, list) else []
        connected = [b for b in bluetooth if b["connected"]] if isinstance(bluetooth, list) else []
        parts = []

        if isinstance(usb, list):
            parts.append(f"{len(usb)} USB device{'s' if len(usb) != 1 else ''}: " + ", ".join(d["name"] for d in usb[:8]) if usb else "no USB devices")

        parts.append(("drives: " + ", ".join(f"{d['name']} ({d['size']})" for d in removable)) if removable else "no removable drives")

        if isinstance(cameras, list):
            parts.append("cameras: " + ", ".join(c["name"] for c in cameras) if cameras else "no cameras")

        if isinstance(phones, list):
            parts.append("phones: " + ", ".join(p["model"] or p["serial"] for p in phones if p["state"] == "device") if any(p["state"] == "device" for p in phones) else "no phone connected by cable")

        if isinstance(bluetooth, list):
            parts.append("Bluetooth connected: " + ", ".join(b["name"] + (f" ({b['battery']}%)" if b["battery"] is not None else "") for b in connected)
                         if connected else "no Bluetooth devices connected")

        return {"usb": usb, "drives": drives, "cameras": cameras, "phones": phones, "bluetooth": bluetooth, "summary": "Plugged in: " + "; ".join(parts) + "."}

    def usb(self):
        return self.backend.usb()

    def drives(self):
        return self.backend.drives()

    def cameras(self):
        return self.backend.cameras()

    def phones(self):
        return self.backend.phones()

    def bluetooth(self):
        return self.backend.bluetooth()

    def _find(self, device: str) -> dict:
        wanted = device.strip().lower()

        for disk in self.backend.drives():
            candidates = [disk] + disk["partitions"]

            for c in candidates:
                if wanted in (c.get("device", "").lower(), os.path.basename(c.get("device", "")).lower(), (c.get("label") or "").lower(), (c.get("name") or "").lower()):
                    return {"disk": disk, "target": c}

        for disk in self.backend.drives():
            for c in [disk] + disk["partitions"]:
                if wanted and wanted in f"{c.get('label', '')} {c.get('name', '')}".lower():
                    return {"disk": disk, "target": c}

        raise DeviceError(f"No drive called '{device}'. I can see: " + (", ".join(d["name"] for d in self.backend.drives()) or "none") + ".")

    def _guard(self, found: dict, action: str) -> None:
        if found["disk"].get("system"):
            raise DeviceError(f"Refused: {found['disk']['name']} holds the running system; I will not {action} it.")

    def mount(self, device: str) -> dict:
        found = self._find(device)
        target = found["target"]
        part = target if "fstype" in target else (found["disk"]["partitions"] or [target])[0]
        message = self.backend.mount(part["device"])

        return {"result": message, "verified": any(p["mounted_at"] for d in self.backend.drives() for p in d["partitions"] if p["device"] == part["device"])}

    def unmount(self, device: str) -> dict:
        found = self._find(device)
        self._guard(found, "unmount")
        target = found["target"]
        parts = [target] if "fstype" in target else found["disk"]["partitions"]
        results = [self.backend.unmount(p["device"]) for p in parts if p.get("mounted_at")]

        return {"result": "; ".join(results) or "already unmounted", "verified": not any(p["mounted_at"] for d in self.backend.drives() for p in d["partitions"]
                                                                                          if p["device"] in [x["device"] for x in parts])}

    def eject(self, device: str) -> dict:
        found = self._find(device)
        self._guard(found, "eject")
        message = self.backend.eject(found["disk"]["device"])

        return {"result": message, "verified": not any(d["device"] == found["disk"]["device"] for d in self.backend.drives())}

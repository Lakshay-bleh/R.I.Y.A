"""1.6 LOCAL DEVICES: what is plugged in, drives (mount, unmount, eject), cameras, phones, Bluetooth batteries."""

import json

import pytest

from riya.devices.plugged import DeviceError, Devices, LinuxDevices, MacDevices, WindowsDevices, make_backend
from riya.tools.builtin.hardware import create_device_tools

LSUSB = """Bus 001 Device 001: ID 1d6b:0002 Linux Foundation 2.0 root hub
Bus 001 Device 002: ID 30fa:1440 INSTANT USB GAMING MOUSE
Bus 002 Device 004: ID 0781:5581 SanDisk Corp. Ultra
"""
LSBLK = {"blockdevices": [
    {"name": "nvme0n1", "path": "/dev/nvme0n1", "type": "disk", "size": "931G", "rm": False, "tran": "nvme", "model": "WD Blue", "hotplug": False, "children": [
        {"name": "nvme0n1p4", "path": "/dev/nvme0n1p4", "type": "part", "size": "600G", "fstype": "ext4", "label": None, "mountpoints": ["/", "/usr"]}]},
    {"name": "sdb", "path": "/dev/sdb", "type": "disk", "size": "29G", "rm": True, "tran": "usb", "model": "Ultra", "hotplug": True, "children": [
        {"name": "sdb1", "path": "/dev/sdb1", "type": "part", "size": "29G", "fstype": "vfat", "label": "BACKUP", "mountpoints": ["/media/me/BACKUP"]}]},
    {"name": "loop0", "type": "loop", "size": "4K", "mountpoints": ["/snap/x"]},
]}
V4L2 = "HP Wide Vision HD Camera: HP Wi (usb-0000:06:00.3-3):\n\t/dev/video0\n\t/dev/video1\n\t/dev/media0\n\n"
ADB = "List of devices attached\nR58M123ABC           device usb:1-2 product:a52 model:SM_A525F device:a52q transport_id:1\nemulator-5554        offline\n"
BT_DEVICES = "Device AA:BB:CC:DD:EE:01 OnePlus Buds\nDevice AA:BB:CC:DD:EE:02 Old Speaker\n"
BT_INFO = {"AA:BB:CC:DD:EE:01": "Paired: yes\nConnected: yes\nBattery Percentage: 0x55 (85)\n", "AA:BB:CC:DD:EE:02": "Paired: yes\nConnected: no\n"}


class Fake:
    def __init__(self):
        self.calls, self.mounted = [], True

    def __call__(self, cmd, timeout=15):
        self.calls.append(cmd)
        name = cmd[0]

        if name == "lsusb":
            return LSUSB

        if name == "lsblk":
            data = json.loads(json.dumps(LSBLK))

            if not self.mounted:
                data["blockdevices"][1]["children"][0]["mountpoints"] = [None]

            return json.dumps(data)

        if name == "v4l2-ctl":
            return V4L2

        if name == "adb":
            return ADB

        if name == "bluetoothctl":
            return BT_DEVICES if cmd[1] == "devices" else BT_INFO[cmd[2]]

        if name == "udisksctl":
            if cmd[1] == "unmount":
                self.mounted = False

            return f"{cmd[1]} done\n"

        raise DeviceError(f"{name} is not installed")


def test_parses_every_kind_of_device():
    d = Devices(LinuxDevices(Fake()))
    assert [u["name"] for u in d.usb()] == ["INSTANT USB GAMING MOUSE", "SanDisk Corp. Ultra"]
    assert d.cameras() == [{"name": "HP Wide Vision HD Camera", "devices": ["/dev/video0", "/dev/video1"]}]
    assert d.phones()[0] == {"serial": "R58M123ABC", "state": "device", "model": "SM A525F", "usb": "1-2"}
    assert d.bluetooth()[0] == {"address": "AA:BB:CC:DD:EE:01", "name": "OnePlus Buds", "connected": True, "paired": True, "battery": 85}
    drives = d.drives()
    assert [x["name"] for x in drives] == ["WD Blue", "Ultra"] and drives[1]["removable"] and drives[0]["system"]
    assert drives[1]["partitions"][0]["mounted_at"] == "/media/me/BACKUP"


def test_whats_plugged_in_is_one_sentence():
    summary = Devices(LinuxDevices(Fake())).plugged()["summary"]
    assert summary.startswith("Plugged in: 2 USB devices: INSTANT USB GAMING MOUSE, SanDisk Corp. Ultra")
    assert "drives: Ultra (29G)" in summary and "cameras: HP Wide Vision HD Camera" in summary
    assert "phones: SM A525F" in summary and "Bluetooth connected: OnePlus Buds (85%)" in summary


def test_missing_tools_do_not_break_the_summary():
    class Broken(Fake):
        def __call__(self, cmd, timeout=15):
            if cmd[0] in ("v4l2-ctl", "adb"):
                raise DeviceError("not installed")

            return super().__call__(cmd, timeout)

    result = Devices(LinuxDevices(Broken())).plugged()
    assert result["cameras"] == {"unavailable": "not installed"} and "USB devices" in result["summary"]


def test_unmount_and_eject_by_label_are_verified_and_never_touch_the_system_drive():
    fake = Fake()
    d = Devices(LinuxDevices(fake))
    assert d.unmount("BACKUP")["verified"] is True
    assert ["udisksctl", "unmount", "-b", "/dev/sdb1"] in fake.calls
    assert d.mount("sdb1")["result"] == "mount done"
    fake.mounted = True
    result = d.eject("ultra")
    assert ["udisksctl", "power-off", "-b", "/dev/sdb"] in fake.calls and "result" in result

    with pytest.raises(DeviceError, match="holds the running system"):
        d.eject("nvme0n1p4")

    with pytest.raises(DeviceError, match="holds the running system"):
        d.unmount("WD Blue")

    with pytest.raises(DeviceError, match="No drive called 'floppy'"):
        d.eject("floppy")


def test_windows_and_mac_backends():
    def win(cmd, timeout=15):
        script = cmd[-1]

        if "Class USB" in script:
            return json.dumps([{"FriendlyName": "USB Mouse", "InstanceId": "USB\\VID_1"}])

        if "Win32_LogicalDisk" in script:
            return json.dumps([{"DeviceID": "C:", "VolumeName": "OS", "Size": 1, "DriveType": 3}, {"DeviceID": "E:", "VolumeName": "STICK", "Size": 2, "DriveType": 2}])

        return "[]"

    d = Devices(WindowsDevices(win))
    assert d.usb()[0]["name"] == "USB Mouse"
    assert [x["removable"] for x in d.drives()] == [False, True]

    def mac(cmd, timeout=15):
        if cmd[0] == "system_profiler" and "SPUSBDataType" in cmd:
            return json.dumps({"SPUSBDataType": [{"_name": "Hub", "_items": [{"_name": "Keyboard", "product_id": "0x1"}]}]})

        if cmd[0] == "system_profiler":
            return json.dumps({"SPBluetoothDataType": [{"device_connected": [{"AirPods": {"device_batteryLevelMain": "70%", "device_address": "AA"}}]}]})

        return "<string>disk4</string>"

    m = Devices(MacDevices(mac))
    assert [u["name"] for u in m.usb()] == ["Hub", "Keyboard"]
    assert m.bluetooth() == [{"address": "AA", "name": "AirPods", "connected": True, "paired": True, "battery": 70}]
    assert m.drives()[0]["device"] == "disk4"


def test_backend_choice_and_tools():
    assert isinstance(make_backend("Windows", runner=lambda *a, **k: ""), WindowsDevices)
    tools = {t.name: t for t in create_device_tools(Devices(LinuxDevices(Fake())))}
    assert {"devices.plugged", "devices.usb", "devices.drives", "devices.cameras", "devices.phones", "devices.bluetooth", "devices.mount", "devices.unmount", "devices.eject"} == set(tools)
    assert tools["devices.eject"].metadata["risk"] == "dangerous" and tools["devices.plugged"].metadata["risk"] == "safe"
    assert "Plugged in" in tools["devices.plugged"].handler()["summary"]

"""1.7 CONNECTIVITY: Wi-Fi and Bluetooth with fake command runners (Linux, Windows, macOS)."""

import pytest

from riya.connectivity.base import ConnError, Missing, split_terse
from riya.connectivity.bluetooth import Bluetooth
from riya.connectivity.wifi import Wifi, wifi_qr_text

LIST = "*:Home:80:WPA2:36\n:Cafe:55:WPA2:6\n:Cafe:40:WPA2:11\n:Open Net:30::1\n"
DEVS = "wifi:wifi:connected:Home\neth:ethernet:connected:Wired\n"


class Vault(dict):
    def tuple(self):
        return (self.get, self.__setitem__, lambda k: self.pop(k, None) is not None)


def linux_wifi(fake, extra=None, connected="Home"):
    state = {"ssid": connected}
    answers = {
        "nmcli dev wifi rescan": "",
        "nmcli -t -f IN-USE,SSID,SIGNAL,SECURITY,CHAN dev wifi list": LIST,
        "nmcli -t -f DEVICE,TYPE,STATE,CONNECTION dev": lambda c: f"wifi:wifi:connected:{state['ssid']}\n",
        "nmcli -t -f IN-USE,SSID,SIGNAL,RATE,CHAN,SECURITY dev wifi list": "*:Home:80:270 Mbit/s:36:WPA2\n",
        "nmcli -t -f IP4.ADDRESS dev show": "IP4.ADDRESS[1]:192.168.1.5/24\n",
        "nmcli -t -f NAME,TYPE connection show": "Home:802-11-wireless\nWired:802-3-ethernet\n",
        **(extra or {}),
    }
    f = fake(answers)
    vault = Vault()

    return Wifi(f, which=lambda t: "/x/" + t, system="linux", vault=vault.tuple()), f, vault, state


def test_split_terse_handles_escaped_colons():
    assert split_terse(r"a\:b:c::d") == ["a:b", "c", "", "d"]


def test_scan_dedupes_and_sorts_by_signal(fake):
    w, _, _, _ = linux_wifi(fake)
    nets = w.scan()

    assert [n["ssid"] for n in nets] == ["Home", "Cafe", "Open Net"]
    assert nets[1]["signal"] == 55 and nets[0]["connected"] and nets[2]["security"] == "open"


def test_status_reports_name_signal_and_address(fake):
    w, _, _, _ = linux_wifi(fake)
    s = w.status()

    assert s["connected"] and s["ssid"] == "Home" and s["signal"] == 80 and s["ip"] == "192.168.1.5"
    assert "80 percent" in s["summary"]


def test_connect_unknown_secured_network_asks_for_the_password(fake):
    w, f, _, _ = linux_wifi(fake)
    r = w.connect("Cafe")

    assert r["needs"] == "password" and "password for Cafe" in r["message"]
    assert not f.ran("nmcli --wait")


def test_connect_with_password_joins_and_stores_in_vault(fake):
    w, f, vault, state = linux_wifi(fake, {"nmcli --wait 40 dev wifi connect Cafe password hunter2": lambda c: state.update(ssid="Cafe") or ""})
    r = w.connect("Cafe", "hunter2")

    assert r["connected"] and vault["wifi:Cafe"] == "hunter2"


def test_connect_uses_the_vault_password_next_time(fake):
    w, f, vault, state = linux_wifi(fake, {"nmcli --wait 40 dev wifi connect Cafe password pw": lambda c: state.update(ssid="Cafe") or ""})
    vault["wifi:Cafe"] = "pw"

    assert w.connect("Cafe")["connected"]


def test_connect_failed_join_is_reported_not_claimed(fake):
    w, _, vault, _ = linux_wifi(fake, {"nmcli --wait 40 dev wifi connect Cafe password bad": ""})
    r = w.connect("Cafe", "bad")

    assert not r["connected"] and "wifi:Cafe" not in vault


def test_connect_open_network_needs_no_password(fake):
    w, _, _, state = linux_wifi(fake, {"nmcli --wait 40 dev wifi connect Open Net": lambda c: state.update(ssid="Open Net") or ""})

    assert w.connect("Open Net")["connected"]


def test_connect_unseen_network_lists_nearby(fake):
    w, _, _, _ = linux_wifi(fake)

    with pytest.raises(ConnError, match="cannot see a network called 'Nope'"):
        w.connect("Nope")


def test_connect_saved_network_brings_the_saved_profile_up(fake):
    w, f, _, state = linux_wifi(fake, {"nmcli --wait 40 connection up id Home": ""}, connected="Home")

    assert w.connect("Home")["connected"] and f.ran("nmcli --wait 40 connection up id Home")


def test_forget_deletes_profile_and_vault_entry(fake):
    saved = ["Home:802-11-wireless\n"]
    w, f, vault, _ = linux_wifi(fake, {"nmcli -t -f NAME,TYPE connection show": lambda c: saved[0], "nmcli connection delete id Home": lambda c: saved.__setitem__(0, "") or ""})
    vault["wifi:Home"] = "x"
    r = w.forget("Home")

    assert r["verified"] and "wifi:Home" not in vault


def test_forget_unsaved_is_refused(fake):
    w, _, _, _ = linux_wifi(fake)

    with pytest.raises(ConnError, match="not a saved network"):
        w.forget("Cafe")


def test_password_text_and_qr(fake, tmp_path):
    w, _, _, _ = linux_wifi(fake, {"nmcli -s -g 802-11-wireless-security.psk connection show id Home": "s3cret;pass\n"})
    r = w.password(folder=tmp_path)

    assert r["password"] == "s3cret;pass" and "s3cret;pass" in r["message"]
    assert r["payload"] == r"WIFI:T:WPA;S:Home;P:s3cret\;pass;;"
    assert (tmp_path / "wifi-qr.png").stat().st_size > 100 and r["qr_text"].strip()


def test_qr_payload_escapes_and_open_network():
    assert wifi_qr_text("a:b", "") == "WIFI:T:nopass;S:a\\:b;;"


def test_hotspot_on_generates_and_keeps_a_password(fake):
    w, f, vault, _ = linux_wifi(fake, {"nmcli -t -f DEVICE,TYPE dev": "wlo1:wifi\n", "nmcli dev wifi hotspot": "", "nmcli connection down Hotspot": ""})
    r = w.hotspot(True)

    assert r["hotspot"] and vault["wifi:hotspot-password"] == r["password"] and len(r["password"]) >= 8
    assert w.hotspot(False)["hotspot"] is False and w.hotspot(True)["password"] == r["password"]


def test_speed_test_times_a_download(fake):
    times = iter([0.0, 0.2, 1.0, 1.0, 1.0, 1.0, 2.0, 2.0, 2.0])

    class Resp:
        status_code = 200

        def iter_content(self, n):
            yield b"x" * 1_000_000
            yield b"x" * 1_000_000

        def close(self):
            pass

    w = Wifi(fake(), which=lambda t: t, system="linux", speed_get=lambda u: Resp(), clock=lambda: next(times))
    r = w.speed_test("http://x")

    assert r["megabytes"] == 2.0 and r["download_mbps"] > 0 and r["latency_ms"] == 200


def test_speed_test_failure_is_plain(fake):
    def boom(u):
        raise OSError("no route")

    with pytest.raises(ConnError, match="could not download"):
        Wifi(fake(), system="linux", speed_get=boom).speed_test()


def test_windows_status_scan_and_connect(fake):
    iface = "    State                  : connected\n    SSID                   : Home\n    Signal                 : 90%\n"
    nets = "SSID 1 : Home\n    Authentication         : WPA2-Personal\n    Signal                 : 90%\nSSID 2 : Open\n    Authentication         : Open\n    Signal                 : 40%\n"
    f = fake({"netsh wlan show interfaces": iface, "netsh wlan show networks": nets, "netsh wlan show profiles": "    All User Profile     : Home\n", "netsh wlan connect name=Home": ""})
    w = Wifi(f, system="windows", vault=Vault().tuple())

    assert w.status()["signal"] == 90 and [n["security"] for n in w.scan()] == ["WPA2-Personal", "open"]
    assert w.connect("Home")["connected"]


def test_windows_password_from_netsh(fake):
    f = fake({"netsh wlan show interfaces": "    State : connected\n    SSID : Home\n", "netsh wlan show profile name=Home key=clear": "    Key Content            : pw123\n"})

    assert Wifi(f, system="windows", vault=Vault().tuple()).password("Home")["password"] == "pw123"


def test_mac_status_and_connect(fake):
    f = fake({"networksetup -getairportnetwork en0": "Current Wi-Fi Network: Home\n", "networksetup -listpreferredwirelessnetworks en0": "Preferred networks on en0:\n\tHome\n",
              "networksetup -setairportnetwork en0 Home": ""})
    w = Wifi(f, system="mac", vault=Vault().tuple())

    assert w.status()["ssid"] == "Home" and w.connect("Home")["connected"]


def test_missing_nmcli_is_said_plainly(fake):
    with pytest.raises(Missing, match="nmcli is not installed"):
        Wifi(fake(), which=lambda t: None, system="linux").scan()


# ------------------------------------------------------------------ Bluetooth

DEVICES = "Device AA:BB:CC:DD:EE:01 Buds Pro\nDevice AA:BB:CC:DD:EE:02 Old Speaker\n"
INFO = {"AA:BB:CC:DD:EE:01": "Name: Buds Pro\nAlias: Buds Pro\nPaired: yes\nTrusted: yes\nConnected: {c}\nIcon: audio-headset\nBattery Percentage: 0x55 (85)\n",
        "AA:BB:CC:DD:EE:02": "Name: Old Speaker\nAlias: Old Speaker\nPaired: yes\nTrusted: no\nConnected: no\nIcon: audio-card\n"}


def bt(fake, connected=False, extra=None):
    state = {"c": "yes" if connected else "no", "devs": DEVICES}

    def info(cmd):
        return INFO[cmd[-1]].format(c=state["c"])

    answers = {"bluetoothctl devices": lambda c: state["devs"], "bluetoothctl info": info, **(extra or {})}
    f = fake(answers)

    return Bluetooth(f, which=lambda t: "/x/" + t, system="linux"), f, state


def test_bluetooth_devices_with_battery_and_state(fake):
    b, _, _ = bt(fake, connected=True)
    d = b.devices()

    assert d[0]["name"] == "Buds Pro" and d[0]["connected"] and d[0]["battery"] == 85 and not d[1]["connected"] and d[1]["battery"] is None


def test_bluetooth_battery_only_lists_reporting_devices(fake):
    b, _, _ = bt(fake, connected=True)

    assert b.battery() == [{"name": "Buds Pro", "battery": 85, "connected": True}]


def test_bluetooth_connect_verifies(fake):
    b, f, state = bt(fake, extra={"bluetoothctl --timeout 20 connect AA:BB:CC:DD:EE:01": lambda c: state.update(c="yes") or ""})
    r = b.connect("buds")

    assert r["verified"] and "Connected to Buds Pro" in r["message"]


def test_bluetooth_connect_that_does_not_take_says_so(fake):
    b, _, _ = bt(fake, extra={"bluetoothctl --timeout 20 connect": ""})
    r = b.connect("buds")

    assert not r["verified"] and "did not connect" in r["message"]


def test_bluetooth_earbuds_word_finds_the_audio_device(fake):
    b, _, _ = bt(fake)

    assert b.find("my earbuds")["name"] == "Buds Pro"


def test_bluetooth_unknown_lists_known(fake):
    b, _, _ = bt(fake)

    with pytest.raises(ConnError, match="Buds Pro, Old Speaker"):
        b.find("toaster")


def test_bluetooth_disconnect_trust_remove(fake):
    b, f, state = bt(fake, connected=True, extra={"bluetoothctl --timeout 20 disconnect": lambda c: state.update(c="no") or "", "bluetoothctl remove": lambda c: state.update(devs="Device AA:BB:CC:DD:EE:02 Old Speaker\n") or "",
                                                 "bluetoothctl --timeout 20 trust": ""})

    assert b.disconnect("Buds Pro")["verified"] and b.trust("Buds Pro")["verified"] and b.remove("Buds Pro")["verified"]


def test_bluetooth_scan_does_not_pair(fake):
    b, f, _ = bt(fake, extra={"bluetoothctl --timeout 3 scan on": ""})
    b.scan(3)

    assert f.ran("bluetoothctl --timeout 3 scan on") and not f.ran("bluetoothctl pair") and not any("pair" in c for c in f.calls)


def test_bluetooth_audio_switch_connects_then_moves_sound(fake):
    class Sound:
        def switch(self, kind, name):
            self.args = (kind, name)

            return {"now": name, "verified": True}

    b, f, state = bt(fake, extra={"bluetoothctl --timeout 20 connect": lambda c: state.update(c="yes") or ""})
    b.sound = Sound()
    r = b.use_for_sound("buds")

    assert r["verified"] and b.sound.args == ("output", "Buds Pro") and "Sound is now going to Buds Pro" in r["message"]


def test_bluetooth_not_installed(fake):
    with pytest.raises(Missing, match="bluez"):
        Bluetooth(fake(), which=lambda t: None, system="linux").devices()


def test_bluetooth_windows_lists_only(fake):
    f = fake({"powershell": "Buds|OK\nOld|Unknown\n"})
    b = Bluetooth(f, system="windows")

    assert [d["connected"] for d in b.devices()] == [True, False]

    with pytest.raises(ConnError, match="not supported"):
        b.pair("Buds")

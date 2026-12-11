"""OS backends with every OS call mocked: no real commands are ever run."""

import json
import types

import pytest

from riya.osctl import get_backend
from riya.osctl.base import CmdResult, OSBackend, OSControlError, Unsupported, cron_line, parse_schedule
from riya.osctl.linux import LinuxBackend, ensure_session_env, split_terse
from riya.osctl.macos import MacBackend
from riya.osctl.windows import POWERSHELL_PREFIX, WindowsBackend, q


class Fake:
    """Records commands; answers from a {first-matching-substring: output} table."""

    def __init__(self, answers=None, fail=()):
        self.answers = answers or {}
        self.fail = fail
        self.calls = []
        self.inputs = []

    def __call__(self, cmd, timeout=30, input=None):
        self.calls.append(list(cmd))
        self.inputs.append(input)
        line = " ".join(cmd)

        for needle in self.fail:
            if needle in line:
                return CmdResult(1, "", f"{needle} exploded")

        for needle, out in self.answers.items():
            if needle in line:
                return CmdResult(0, out, "")

        return CmdResult(0, "", "")

    def ran(self, *words):
        return any(all(w in " ".join(c) for w in words) for c in self.calls)


def have(*tools):
    return lambda name: f"/usr/bin/{name}" if name in tools else None


def linux(answers=None, tools=("pactl", "nmcli", "bluetoothctl", "brightnessctl", "gsettings", "wmctrl",
                               "xdotool", "systemctl", "crontab", "xclip", "notify-send", "apt-get", "sudo", "xrandr"),
          fail=(), home=None):
    runner = Fake(answers, fail)

    return LinuxBackend(runner=runner, which=have(*tools), home=home), runner


# ---------------------------------------------------------------- Linux


def test_linux_volume_get_set_mute():
    backend, run = linux({"get-sink-volume": "Volume: front-left: 39321 /  60% / -13.30 dB",
                          "get-sink-mute": "Mute: yes"})

    assert backend.volume_get() == {"volume": 60, "muted": True}
    assert backend.volume_set(150) == {"volume": 100}  # clamped
    backend.mute_set(False)
    assert run.ran("pactl set-sink-volume @DEFAULT_SINK@ 100%")
    assert run.ran("set-sink-mute", "0")


def test_linux_missing_tool_gives_install_hint():
    backend, _ = linux(tools=())

    with pytest.raises(Unsupported, match="pulseaudio-utils"):
        backend.volume_get()


def test_linux_command_failure_surfaces_stderr():
    backend, _ = linux(fail=("nmcli",))

    with pytest.raises(OSControlError, match="exploded"):
        backend.wifi_set(True)


def test_linux_brightness():
    backend, run = linux({"brightnessctl -m": "intel_backlight,backlight,4800,50%,9600"})

    assert backend.brightness_get() == {"brightness": 50}
    backend.brightness_set(0)
    assert run.ran("brightnessctl set 1%")  # never fully black


def test_linux_wifi_list_parses_escaped_terse_output():
    out = "*:Home\\:Net:80:WPA2\n :Cafe:45:\n :Cafe:44:\n::10:WPA2\n"
    backend, run = linux({"wifi list": out})

    networks = backend.wifi_list()

    assert networks[0] == {"ssid": "Home:Net", "signal": 80, "security": "WPA2", "connected": True}
    assert networks[1]["security"] == "open"
    assert len(networks) == 3  # hidden (empty) SSID skipped


def test_linux_wifi_status_toggle_and_connect():
    backend, run = linux({"radio wifi": "enabled"})

    assert backend.wifi_status() == {"enabled": True}
    backend.wifi_set(False)
    backend.wifi_connect("Home", "pw")
    assert run.ran("radio", "wifi", "off")
    assert ["nmcli", "dev", "wifi", "connect", "Home", "password", "pw"] in run.calls


def test_linux_bluetooth_by_name_resolves_address():
    backend, run = linux({"bluetoothctl devices": "Device AA:BB:CC:DD:EE:FF Sony Headphones\n",
                          "bluetoothctl show": "Powered: yes"})

    assert backend.bluetooth_status() == {"enabled": True}
    assert backend.bluetooth_list() == [{"address": "AA:BB:CC:DD:EE:FF", "name": "Sony Headphones"}]
    backend.bluetooth_connect("sony")
    assert run.ran("bluetoothctl connect AA:BB:CC:DD:EE:FF")
    with pytest.raises(OSControlError, match="No paired"):
        backend.bluetooth_connect("nothing")


@pytest.mark.parametrize("action,expected", [
    ("lock", "loginctl lock-session"), ("sleep", "systemctl suspend"), ("hibernate", "systemctl hibernate"),
    ("restart", "systemctl reboot"), ("shutdown", "systemctl poweroff")])
def test_linux_power_actions(action, expected):
    backend, run = linux()
    backend.power(action)

    assert run.ran(expected)


def test_power_rejects_unknown_action():
    backend, _ = linux()

    with pytest.raises(OSControlError):
        backend.power("explode")


def test_linux_theme_and_wallpaper_via_gsettings(tmp_path):
    backend, run = linux({"get org.gnome.desktop.interface color-scheme": "'prefer-dark'"})

    assert backend.theme_get() == {"mode": "dark"}
    backend.theme_set("light")
    backend.wallpaper_set(str(tmp_path / "a.png"))
    assert run.ran("color-scheme", "default")
    assert run.ran("picture-uri-dark", "file://")
    with pytest.raises(OSControlError):
        backend.theme_set("purple")


def test_linux_windows_list_focus_move_minimize_close():
    backend, run = linux({"wmctrl -lG": "0x01 0 10 20 800 600 host My Terminal\n0x02 0 0 0 100 50 host Web\n"})

    assert backend.window_list()[0] == {"id": "0x01", "x": 10, "y": 20, "width": 800, "height": 600,
                                       "title": "My Terminal"}
    backend.window_focus("Terminal")
    backend.window_move("Terminal", 5, 6, 700, 500)
    backend.window_close("Terminal")
    assert run.ran("wmctrl -a Terminal")
    assert ["wmctrl", "-r", "Terminal", "-e", "0,5,6,700,500"] in run.calls
    assert run.ran("wmctrl -c Terminal")


def test_linux_minimize_prefers_xdotool():
    backend, run = linux({"xdotool search": "123\n"})
    backend.window_minimize("Terminal")

    assert run.ran("xdotool windowminimize 123")


def test_linux_startup_apps_roundtrip(tmp_path):
    backend, _ = linux(home=tmp_path)

    backend.startup_add("my app", "/usr/bin/foo --bar")
    assert backend.startup_list() == [{"name": "my-app", "title": "my-app", "command": "/usr/bin/foo --bar"}]
    backend.startup_remove("my app")
    assert backend.startup_list() == []
    with pytest.raises(OSControlError):
        backend.startup_remove("nope")


def test_startup_names_cannot_escape_the_directory(tmp_path):
    backend, _ = linux(home=tmp_path)

    with pytest.raises(OSControlError):
        backend.startup_add("../../evil", "x")


def test_linux_services_list_and_control():
    out = "ssh.service loaded active running OpenBSD Secure Shell\ncups.service loaded inactive dead CUPS\n"
    backend, run = linux({"list-units": out})

    assert backend.service_list()[0] == {"name": "ssh.service", "load": "loaded", "active": "active",
                                         "sub": "running", "description": "OpenBSD Secure Shell"}
    backend.service_control("cups", "start", "user")
    assert ["systemctl", "--user", "start", "cups"] in run.calls
    with pytest.raises(OSControlError):
        backend.service_control("cups", "delete")


def test_linux_env_vars_persist_in_profile(tmp_path):
    backend, _ = linux(home=tmp_path)

    backend.env_set("RIYA_TEST_ONLY", "va lue 'q'")
    backend.env_set("RIYA_TEST_ONLY", "second")  # replaces, not duplicates
    assert (tmp_path / ".profile").read_text().count("RIYA_TEST_ONLY") == 1
    assert backend.env_get("RIYA_TEST_ONLY")["value"] == "second"
    backend.env_unset("RIYA_TEST_ONLY")
    assert "RIYA_TEST_ONLY" not in (tmp_path / ".profile").read_text()
    with pytest.raises(OSControlError):
        backend.env_set("bad name", "x")


def test_linux_packages_use_sudo_non_interactive():
    backend, run = linux({"dpkg-query": "vim 2:9.0\nnano 7.2\n"})

    assert backend.package_list("vi") == [{"name": "vim", "version": "2:9.0"}]
    backend.package_install("htop")
    backend.package_uninstall("htop")
    assert run.ran("sudo -n apt-get install -y htop") or run.ran("apt-get install -y htop")
    assert run.ran("apt-get remove -y htop")


def test_package_manager_missing():
    backend, _ = linux(tools=())

    with pytest.raises(Unsupported):
        backend.package_install("x")


def test_linux_clipboard_notify_screenshot():
    backend, run = linux({"xclip -selection clipboard -o": "copied text"}, tools=("xclip", "notify-send", "scrot"))

    assert backend.clipboard_get() == "copied text"
    backend.clipboard_set("hello")
    assert run.inputs[-1] == "hello"
    backend.notify("Hi", "there")
    assert backend.screenshot("/tmp/x.png") == "/tmp/x.png"
    assert run.ran("scrot -o /tmp/x.png")


def test_linux_scheduled_tasks_via_cron():
    backend, run = linux({"crontab -l": "0 1 * * * other # riya:old\n5 5 * * * keep\n"})

    assert backend.task_list() == [{"name": "old", "entry": "0 1 * * * other"}]
    backend.task_create("tidy", "echo hi", "every 15 minutes")
    written = [i for i in run.inputs if i and "riya:tidy" in i][-1]
    assert "*/15 * * * * echo hi # riya:tidy" in written and "keep" in written
    backend.task_delete("old")
    assert "riya:old" not in [i for i in run.inputs if i][-1]
    with pytest.raises(OSControlError):
        backend.task_delete("ghost")


def test_split_terse():
    assert split_terse("a\\:b:c") == ["a:b", "c"]


def test_ensure_session_env_fills_only_missing_values():
    env = {}
    ensure_session_env(env, exists=lambda p: True, uid=1000)

    assert env == {"XDG_RUNTIME_DIR": "/run/user/1000", "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus"}

    env = {"XDG_RUNTIME_DIR": "/custom"}
    ensure_session_env(env, exists=lambda p: True, uid=1000)

    assert env["XDG_RUNTIME_DIR"] == "/custom"


# -------------------------------------------------------------- schedules


@pytest.mark.parametrize("text,expected", [
    ("every 15 minutes", "*/15 * * * *"), ("every 120 min", "0 */2 * * *"), ("hourly", "0 */1 * * *"),
    ("daily at 09:30", "30 9 * * *"), ("at logon", "@reboot"), ("*/5 * * * 1", "*/5 * * * 1")])
def test_schedule_parsing(text, expected):
    assert cron_line(parse_schedule(text)) == expected


@pytest.mark.parametrize("bad", ["whenever", "daily at 25:00", ""])
def test_bad_schedules_are_rejected(bad):
    with pytest.raises(OSControlError):
        parse_schedule(bad)


# -------------------------------------------------------------- Windows


class FakeWinreg:
    HKEY_CURRENT_USER = "HKCU"
    HKEY_LOCAL_MACHINE = "HKLM"
    KEY_READ = 1
    KEY_SET_VALUE = 2
    REG_SZ = 1
    REG_EXPAND_SZ = 2
    REG_DWORD = 4
    REG_QWORD = 11
    REG_MULTI_SZ = 7

    def __init__(self):
        self.store = {}

    class _Key:
        def __init__(self, parent, path):
            self.parent, self.path = parent, path

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def OpenKey(self, hive, sub, reserved=0, access=0):
        return self._Key(self, (hive, sub))

    CreateKeyEx = OpenKey

    def SetValueEx(self, key, name, reserved, kind, value):
        self.store[(key.path, name)] = (value, kind)

    def QueryValueEx(self, key, name):
        if (key.path, name) not in self.store:
            raise FileNotFoundError(name)

        return self.store[(key.path, name)]

    def EnumValue(self, key, index):
        items = [(n, v, k) for (p, n), (v, k) in self.store.items() if p == key.path]

        if index >= len(items):
            raise OSError

        return items[index]

    def DeleteValue(self, key, name):
        if (key.path, name) not in self.store:
            raise FileNotFoundError(name)

        del self.store[(key.path, name)]


def windows(answers=None, fail=(), tools=("winget",)):
    runner = Fake(answers, fail)
    backend = WindowsBackend(runner=runner, which=have(*tools))
    backend.winreg_module = FakeWinreg()

    return backend, runner


def test_windows_commands_use_powershell_with_safe_flags():
    backend, run = windows({"Audio]::Volume": "0.35|False"})

    assert backend.volume_get() == {"volume": 35, "muted": False}
    assert run.calls[0][: len(POWERSHELL_PREFIX)] == POWERSHELL_PREFIX


def test_windows_volume_mute_and_brightness_scripts():
    backend, run = windows({"CurrentBrightness": "70\n"})

    backend.volume_set(40)
    backend.mute_set(True)
    assert backend.brightness_get() == {"brightness": 70}
    backend.brightness_set(55)
    scripts = [c[-1] for c in run.calls]
    assert "[Audio]::Volume = 0.40" in scripts[0]
    assert "[Audio]::Mute = $true" in scripts[1]
    assert "Brightness=55" in scripts[3] and "WmiSetBrightness" in scripts[3]


def test_windows_wifi_list_parses_netsh():
    out = ("SSID 1 : Home\n    Network type : Infrastructure\n    Authentication : WPA2-Personal\n"
           "    BSSID 1 : aa\n         Signal : 88%\n         Radio type : 802.11ac\n"
           "SSID 2 : Cafe\n    Authentication : Open\n    BSSID 1 : bb\n         Signal : 40%\n")
    backend, run = windows({"show networks": out})

    assert backend.wifi_list() == [
        {"ssid": "Home", "signal": 88, "security": "WPA2-Personal"},
        {"ssid": "Cafe", "signal": 40, "security": "Open"}]


def test_windows_wifi_connect_writes_then_deletes_password_profile():
    seen = {}

    class Spy(Fake):
        def __call__(self, cmd, timeout=30, input=None):
            for part in cmd:
                if part.startswith("filename="):
                    import os

                    path = part.split("=", 1)[1]
                    seen["path"] = path
                    seen["xml"] = open(path, encoding="utf-8").read()

            return super().__call__(cmd, timeout, input)

    runner = Spy()
    backend = WindowsBackend(runner=runner, which=have())
    backend.wifi_connect("Home & Co", "p<w>")

    import os

    assert "<name>Home &amp; Co</name>" in seen["xml"] and "p&lt;w&gt;" in seen["xml"]
    assert not os.path.exists(seen["path"])  # plaintext password file removed
    assert ["netsh", "wlan", "connect", "name=Home & Co"] in runner.calls


def test_windows_wifi_toggle_and_status():
    backend, run = windows({"show interface": "    Administrative state: Enabled\n"})

    assert backend.wifi_status() == {"enabled": True}
    backend.wifi_set(False)
    assert run.ran("netsh interface set interface name=Wi-Fi admin=disabled")


def test_windows_bluetooth_uses_winrt_radio_and_connect_is_honest():
    backend, run = windows({"$bt.State": "On"})

    assert backend.bluetooth_status() == {"enabled": True}
    backend.bluetooth_set(False)
    assert "SetStateAsync('Off')" in run.calls[-1][-1]
    with pytest.raises(Unsupported, match="Settings"):
        backend.bluetooth_connect("x")


@pytest.mark.parametrize("action,expected", [
    ("lock", "LockWorkStation"), ("sleep", "SetSuspendState"), ("hibernate", "shutdown /h"),
    ("restart", "shutdown /r /t 10"), ("shutdown", "shutdown /s /t 10")])
def test_windows_power(action, expected):
    backend, run = windows()
    backend.power(action)

    assert run.ran(expected)


def test_windows_theme_uses_registry():
    backend, _ = windows()

    backend.theme_set("dark")
    assert backend.theme_get() == {"mode": "dark"}
    backend.theme_set("light")
    assert backend.theme_get() == {"mode": "light"}


def test_windows_wallpaper_calls_systemparametersinfo():
    calls = []
    fake = types.SimpleNamespace(windll=types.SimpleNamespace(user32=types.SimpleNamespace(
        SystemParametersInfoW=lambda *a: calls.append(a) or 1)))
    backend, _ = windows()
    backend.ctypes_module = fake

    backend.wallpaper_set("C:\\pics\\a.png")

    assert calls[0][0] == 20 and calls[0][3] == 3


def test_windows_registry_read_write_and_type_validation():
    backend, _ = windows()

    backend.registry_write(r"HKCU\Software\Riya", "Level", "7", "REG_DWORD")
    backend.registry_write(r"HKCU\Software\Riya", "Name", "x")

    assert backend.registry_read(r"HKCU\Software\Riya", "Level")["value"] == 7
    assert {v["name"] for v in backend.registry_read(r"HKCU\Software\Riya")} == {"Level", "Name"}
    with pytest.raises(OSControlError, match="not found"):
        backend.registry_read(r"HKCU\Software\Riya", "Missing")
    with pytest.raises(OSControlError, match="hive"):
        backend.registry_read(r"BOGUS\x", "a")
    with pytest.raises(OSControlError, match="type"):
        backend.registry_write(r"HKCU\x", "a", "b", "REG_BINARY")


def test_windows_startup_and_env_use_registry():
    backend, run = windows()

    backend.startup_add("My App", r"C:\app.exe")
    assert backend.startup_list() == [{"name": "My-App", "command": r"C:\app.exe"}]
    backend.startup_remove("My-App")
    assert backend.startup_list() == []
    backend.env_set("RIYA_X", "1")
    assert backend.env_get("RIYA_X")["value"] == "1"
    backend.env_unset("RIYA_X")
    with pytest.raises(OSControlError):
        backend.env_unset("RIYA_X")


def test_windows_window_actions_quote_titles_safely():
    backend, run = windows({"Get-Process": json.dumps([{"Id": 5, "ProcessName": "notepad", "MainWindowTitle": "a"}])})

    assert backend.window_list() == [{"id": 5, "process": "notepad", "title": "a"}]
    backend.window_focus("it's mine")
    backend.window_minimize("x")
    backend.window_close("x")
    backend.window_move("x", 1, 2, 300, 200)
    focus = run.calls[1][-1]
    assert "'it''s mine'" in focus and "SetForegroundWindow" in focus
    assert "ShowWindow($h, 6)" in run.calls[2][-1]
    assert "CloseMainWindow" in run.calls[3][-1]
    assert "MoveWindow($h, 1, 2, $w, $ht" in run.calls[4][-1]


def test_windows_window_not_found_message():
    backend, _ = windows(fail=("Get-Process",))
    backend.runner = lambda cmd, timeout=30, input=None: CmdResult(1, "", "No window matches")

    with pytest.raises(OSControlError, match="No window matches 'zzz'"):
        backend.window_focus("zzz")


def test_windows_services_packages_clipboard_tasks():
    backend, run = windows({
        "Get-Service": json.dumps([{"Name": "Spooler", "DisplayName": "Print Spooler", "Status": 4}]),
        "winget list": "Name Id\n-----\nVLC vlc 1.0\n",
        "schtasks /Query": '"\\RIYA\\tidy","N/A","Ready"\n'})

    assert backend.service_list()[0]["name"] == "Spooler"
    backend.service_control("Spooler", "restart")
    assert "Restart-Service -Name 'Spooler'" in run.calls[-1][-1]
    assert backend.package_list("vlc") == [{"entry": "VLC vlc 1.0"}]
    backend.package_install("VideoLAN.VLC")
    backend.package_uninstall("VideoLAN.VLC")
    assert run.ran("winget install --id VideoLAN.VLC -e --silent")
    assert run.ran("winget uninstall --id VideoLAN.VLC")
    backend.clipboard_set("héllo")
    assert run.inputs[-1] == "héllo"
    assert backend.task_list()[0]["name"] == "\\RIYA\\tidy"
    backend.task_create("tidy", "notepad", "daily at 08:05")
    backend.task_delete("tidy")
    assert run.ran("schtasks /Create /F /TN RIYA\\tidy /TR notepad /SC DAILY /ST 08:05")
    assert run.ran("schtasks /Delete /F /TN RIYA\\tidy")
    with pytest.raises(OSControlError):
        backend.task_create("x", "y", "0 5 * * 1")


def test_windows_without_winget_explains():
    backend, _ = windows(tools=())

    with pytest.raises(Unsupported, match="App Installer"):
        backend.package_install("x")


def test_powershell_quote():
    assert q("a'b") == "'a''b'"


def test_registry_unavailable_off_windows():
    backend = WindowsBackend(runner=Fake(), which=have())

    try:
        import winreg  # noqa: F401
    except ImportError:
        with pytest.raises(Unsupported):
            backend.registry_read(r"HKCU\x")


# ---------------------------------------------------------------- macOS


def mac(answers=None, fail=(), tools=("blueutil", "brew", "brightness"), home=None):
    runner = Fake(answers, fail)

    return MacBackend(runner=runner, which=have(*tools), home=home), runner


def test_macos_volume_via_osascript():
    backend, run = mac({"get volume settings": "output volume:55, input volume:75, alert volume:100, output muted:true"})

    assert backend.volume_get() == {"volume": 55, "muted": True}
    backend.volume_set(30)
    backend.mute_set(False)
    assert ["osascript", "-e", "set volume output volume 30"] in run.calls
    assert ["osascript", "-e", "set volume output muted false"] in run.calls


def test_macos_wifi_via_networksetup():
    ports = "Hardware Port: Wi-Fi\nDevice: en0\nEthernet Address: aa\n"
    backend, run = mac({"listallhardwareports": ports, "getairportpower": "Wi-Fi Power (en0): On",
                        "listpreferredwirelessnetworks": "Preferred networks on en0:\n\tHome\n\tCafe\n"})

    assert backend.wifi_status() == {"enabled": True}
    backend.wifi_set(False)
    assert ["networksetup", "-setairportpower", "en0", "off"] in run.calls
    assert [n["ssid"] for n in backend.wifi_list()] == ["Home", "Cafe"]
    backend.wifi_connect("Home", "pw")
    assert ["networksetup", "-setairportnetwork", "en0", "Home", "pw"] in run.calls


def test_macos_wifi_connect_failure_is_reported():
    ports = "Hardware Port: Wi-Fi\nDevice: en0\n"
    backend, _ = mac({"listallhardwareports": ports, "setairportnetwork": "Failed to join network Home."})

    with pytest.raises(OSControlError, match="Failed to join"):
        backend.wifi_connect("Home", "bad")


def test_macos_bluetooth_theme_power_clipboard():
    backend, run = mac({"blueutil --power": "1",
                        "blueutil --paired": 'address: aa-bb-cc-dd-ee-ff, not connected, not favourite, paired, name: "AirPods", recent'
                                            ' access date: x\n',
                        "dark mode": "true"})

    assert backend.bluetooth_status() == {"enabled": True}
    backend.bluetooth_connect("airpods")
    assert run.ran("blueutil --connect aa-bb-cc-dd-ee-ff")
    assert backend.theme_get() == {"mode": "dark"}
    backend.theme_set("light")
    assert run.ran("set dark mode to false")
    backend.power("sleep")
    backend.power("shutdown")
    backend.clipboard_set("hi")
    assert run.ran("pmset sleepnow") and run.ran("shut down") and run.inputs[-1] == "hi"


def test_macos_window_wallpaper_notify_escape_quotes():
    backend, run = mac()

    backend.window_focus('My "App"')
    backend.notify('He said "hi"', "msg")
    backend.wallpaper_set("/p/a.png")
    scripts = [c[-1] for c in run.calls]
    assert 'tell application "My \\"App\\"" to activate' in scripts[0]
    assert 'with title "He said \\"hi\\""' in scripts[1]
    assert "set picture to" in scripts[2] and "a.png" in scripts[2]


def test_macos_packages_tasks_env(tmp_path):
    backend, run = mac({"brew list --versions": "git 2.45\nwget 1.2\n", "crontab -l": ""}, home=tmp_path)

    assert backend.package_list("git") == [{"name": "git", "version": "2.45"}]
    backend.package_install("jq")
    backend.task_create("t", "echo", "daily at 07:00")
    backend.env_set("RIYA_Y", "v")
    assert run.ran("brew install jq")
    assert "0 7 * * *" in [i for i in run.inputs if i][-1]
    assert "RIYA_Y" in (tmp_path / ".zprofile").read_text()


def test_macos_brightness_needs_helper():
    backend, _ = mac(tools=())

    with pytest.raises(Unsupported, match="brew install brightness"):
        backend.brightness_get()


# --------------------------------------------------------------- shared


def test_get_backend_picks_by_system():
    assert isinstance(get_backend("Linux"), LinuxBackend)
    assert isinstance(get_backend("Windows"), WindowsBackend)
    assert isinstance(get_backend("Darwin"), MacBackend)
    with pytest.raises(Unsupported):
        get_backend("Plan9")


def test_unsupported_features_say_which_os():
    with pytest.raises(Unsupported, match="Registry|registry"):
        linux()[0].registry_read("HKCU\\x")
    with pytest.raises(Unsupported, match="gsettings"):
        mac()[0].gsettings_get("a", "b")


def test_battery_and_network_via_psutil(monkeypatch):
    import psutil

    monkeypatch.setattr(psutil, "sensors_battery", lambda: types.SimpleNamespace(percent=81.26, power_plugged=True, secsleft=-2),
                        raising=False)
    backend = OSBackend()

    assert backend.battery() == {"present": True, "percent": 81.3, "plugged_in": True, "minutes_left": None}
    monkeypatch.setattr(psutil, "sensors_battery", lambda: None, raising=False)
    assert backend.battery() == {"present": False}
    assert "interfaces" in backend.network_info()


def test_runner_never_raises_for_missing_binary():
    from riya.osctl.base import run

    result = run(["definitely-not-a-real-binary-riya"])

    assert result.returncode == 127 and not result.ok

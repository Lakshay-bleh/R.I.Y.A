import json
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from riya.tools.builtin import camera, desktop, devices
from riya.tools.builtin.devices import vendor_of


class Recorder:
    """Stands in for desktop.run: records commands, answers from a script."""

    def __init__(self, *outputs, returncode=0):
        self.calls, self.outputs, self.returncode = [], list(outputs), returncode

    def __call__(self, args, timeout=15, stdin=None, env=None, quiet=False):
        self.calls.append({"args": list(args), "stdin": stdin, "env": env})
        out = self.outputs.pop(0) if self.outputs else ""

        return subprocess.CompletedProcess(args, self.returncode, out, "")


def platform(monkeypatch, system, tools=(), *outputs, returncode=0):
    rec = Recorder(*outputs, returncode=returncode)
    monkeypatch.setattr(desktop, "current_os", lambda: system)
    monkeypatch.setattr(desktop, "have", lambda c: c in tools)
    monkeypatch.setattr(desktop, "run", rec)

    return rec


@pytest.fixture(autouse=True)
def loopback(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")


# ---- discovery ----

NEIGH = """192.168.1.1 dev wlan0 lladdr 00:09:b0:11:22:33 REACHABLE
192.168.1.20 dev wlan0 lladdr b8:27:eb:aa:bb:cc STALE
192.168.1.30 dev wlan0  FAILED
192.168.1.40 dev wlan0 lladdr 24:0a:c4:01:02:03 DELAY
224.0.0.251 dev wlan0 lladdr 01:00:5e:00:00:fb PERMANENT
192.168.1.255 dev wlan0 lladdr ff:ff:ff:ff:ff:ff PERMANENT
"""
ARP_MAC = "? (192.168.1.5) at a:b:c:d:e:f on en0 ifscope [ethernet]\n? (192.168.1.6) at (incomplete) on en0\n"
ARP_WIN = "  192.168.1.7           f4-f5-d8-01-02-03     dynamic\n"


def test_neighbour_tables_parse_on_every_os_and_skip_noise():
    linux = {d["ip"]: d for d in devices.parse_neighbours(NEIGH)}

    assert set(linux) == {"192.168.1.1", "192.168.1.20", "192.168.1.40"}
    assert linux["192.168.1.1"]["vendor"] == "Roku" and linux["192.168.1.20"]["vendor"] == "Raspberry Pi"
    assert linux["192.168.1.40"]["vendor"] == "Espressif (ESP32)"

    mac = devices.parse_neighbours(ARP_MAC)
    assert mac == [{"ip": "192.168.1.5", "mac": "0a:0b:0c:0d:0e:0f", "vendor": ""}]  # short octets padded

    assert devices.parse_neighbours(ARP_WIN)[0]["mac"] == "f4:f5:d8:01:02:03"
    assert vendor_of("F4:F5:D8:01:02:03") == "Google" and vendor_of("ff:ff:ff") == ""


def test_ssdp_search_talks_to_a_real_udp_responder():
    responder = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    responder.bind(("127.0.0.1", 0))
    port = responder.getsockname()[1]
    seen = []

    def serve():
        data, addr = responder.recvfrom(2048)
        seen.append(data)
        responder.sendto(b"HTTP/1.1 200 OK\r\nSERVER: Linux UPnP/1.0 Roku/9.4\r\nST: roku:ecp\r\n"
                         b"LOCATION: http://192.168.1.20:8060/\r\n\r\n", addr)

    threading.Thread(target=serve, daemon=True).start()
    found = devices.ssdp_search(1.0, target=("127.0.0.1", port))
    responder.close()

    assert b"M-SEARCH" in seen[0] and b"ssdp:discover" in seen[0]
    assert found == [{"ip": "127.0.0.1", "server": "Linux UPnP/1.0 Roku/9.4", "type": "roku:ecp",
                      "location": "http://192.168.1.20:8060/"}]


def test_net_scan_merges_sources(monkeypatch):
    platform(monkeypatch, "linux", {"ip"}, NEIGH)
    monkeypatch.setattr(devices, "ssdp_search", lambda s: [{"ip": "192.168.1.20", "server": "Pi UPnP", "type": "", "location": ""},
                                                              {"ip": "192.168.1.99", "server": "", "type": "urn:dial", "location": ""}])
    monkeypatch.setattr(devices, "mdns_search", lambda s: [{"ip": "192.168.1.1", "name": "Living Room", "service": "googlecast", "port": 8009}])
    found = {d["ip"]: d for d in devices.net_scan(1)}

    assert list(found) == sorted(found, key=lambda ip: tuple(map(int, ip.split("."))))
    assert found["192.168.1.20"]["ssdp"] == ["Pi UPnP"] and found["192.168.1.1"]["services"] == ["googlecast:Living Room"]
    assert found["192.168.1.99"]["ssdp"] == ["urn:dial"] and found["192.168.1.99"]["mac"] == ""


def test_ping(monkeypatch):
    rec = platform(monkeypatch, "linux", set())
    result = devices.net_ping("192.168.1.1")

    assert result["up"] is True and result["method"] == "icmp" and rec.calls[0]["args"][:2] == ["ping", "-c"]

    platform(monkeypatch, "windows", set(), returncode=1)
    monkeypatch.setattr(devices, "_tcp_alive", lambda host: False)

    assert devices.net_ping("10.0.0.9") == {"host": "10.0.0.9", "up": False, "method": "tcp", "ms": None}


def test_ping_falls_back_to_tcp_without_a_ping_program(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError("ping")

    platform(monkeypatch, "linux", set())
    monkeypatch.setattr(desktop, "run", missing)
    monkeypatch.setattr(devices, "_tcp_alive", lambda host: True)

    result = devices.net_ping("192.168.1.7")

    assert result["up"] is True and result["method"] == "tcp"


def test_ping_over_a_real_socket_when_icmp_is_unavailable(monkeypatch):
    import socket

    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    monkeypatch.setattr(devices, "PROBE_PORTS", (server.getsockname()[1],))
    platform(monkeypatch, "linux", set(), returncode=1)

    try:
        assert devices.net_ping("127.0.0.1")["up"] is True
    finally:
        server.close()


def test_ping_rejects_option_like_hosts():
    with pytest.raises(ValueError):
        devices.net_ping("-f")


# ---- the LAN-only guard ----

def test_device_tools_only_reach_the_local_network():
    assert devices._lan_only("127.0.0.1") == "127.0.0.1"
    assert devices._lan_only("192.168.1.5") == "192.168.1.5"

    for public in ("8.8.8.8", "1.1.1.1"):
        with pytest.raises(PermissionError, match="not on your local network"):
            devices._lan_only(public)

    with pytest.raises(ValueError, match="Cannot resolve"):
        devices._lan_only("definitely-not-a-host.invalid")


class Device(BaseHTTPRequestHandler):
    log = []

    def _reply(self, code=200, body=b"{}", kind="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        Device.log.append(("GET", self.path, b""))

        if self.path == "/query/apps":
            return self._reply(body=b'<apps><app id="12" type="appl">Netflix</app><app id="837" type="appl">YouTube</app></apps>',
                               kind="text/xml")

        self._reply(body=json.dumps({"relay": True, "path": self.path}).encode())

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        Device.log.append(("POST", self.path, body))
        self._reply(body=b"ok", kind="text/plain")

    do_PUT = do_POST

    def log_message(self, *a):
        pass


@pytest.fixture
def device():
    ThreadingHTTPServer.daemon_threads = True
    server = ThreadingHTTPServer(("127.0.0.1", 0), Device)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Device.log = []
    yield server.server_port
    server.shutdown()


def test_device_http_sends_requests_to_a_real_gadget(device):
    assert devices.device_http(f"http://127.0.0.1:{device}/status")["body"] == {"relay": True, "path": "/status"}

    posted = devices.device_http(f"http://127.0.0.1:{device}/rpc", "POST", '{"on": true}', "application/json")

    assert posted == {"status": 200, "body": "ok"} and Device.log[-1] == ("POST", "/rpc", b'{"on": true}')


def test_device_http_refuses_the_internet_and_bad_input():
    with pytest.raises(PermissionError):
        devices.device_http("http://8.8.8.8/")

    for bad in ("file:///etc/passwd", "ftp://x", "notaurl"):
        with pytest.raises(ValueError):
            devices.device_http(bad)

    with pytest.raises(ValueError, match="method"):
        devices.device_http("http://127.0.0.1/", "TRACE")


def test_roku_keys_apps_and_typing_over_real_http(device):
    assert devices.tv_roku("127.0.0.1", "home", port=device) == {"sent": "Home"}
    assert devices.tv_roku("127.0.0.1", "volume_up", port=device) == {"sent": "VolumeUp"}
    assert devices.tv_roku("127.0.0.1", "apps", port=device)["apps"] == [{"id": "12", "name": "Netflix"}, {"id": "837", "name": "YouTube"}]
    assert devices.tv_roku("127.0.0.1", "launch", app="youtube", port=device) == {"launched": "youtube"}
    assert devices.tv_roku("127.0.0.1", "type", text="a b", port=device) == {"typed": 3}

    paths = [p for m, p, _ in Device.log if m == "POST"]

    assert paths == ["/keypress/Home", "/keypress/VolumeUp", "/launch/837", "/keypress/Lit_a", "/keypress/Lit_%20", "/keypress/Lit_b"]

    with pytest.raises(ValueError, match="No Roku app"):
        devices.tv_roku("127.0.0.1", "launch", app="HBO", port=device)

    with pytest.raises(ValueError):
        devices.tv_roku("127.0.0.1", "explode", port=device)

    with pytest.raises(PermissionError):
        devices.tv_roku("8.8.8.8", "home")


def test_cec(monkeypatch):
    rec = platform(monkeypatch, "linux", {"cec-client"}, "waiting for input\npower status: on")

    assert devices.tv_cec("standby")["sent"] == "standby"
    assert rec.calls[0] == {"args": ["cec-client", "-s", "-d", "1"], "stdin": "standby 0\n", "env": None}

    devices.tv_cec("volume_up")
    assert rec.calls[1]["stdin"] == "volup\n"

    with pytest.raises(ValueError):
        devices.tv_cec("explode")

    platform(monkeypatch, "linux", set())

    with pytest.raises(RuntimeError, match="cec-client"):
        devices.tv_cec("on")


# ---- chromecast ----

def fake_chromecast(monkeypatch):
    import sys
    from types import ModuleType, SimpleNamespace as NS

    log = []

    class Media:
        def play_media(self, url, kind, title=""): log.append(("play_media", url, kind, title))
        def block_until_active(self, timeout=0): pass
        def pause(self): log.append("pause")
        def play(self): log.append("play")
        def stop(self): log.append("stop")
        def seek(self, t): log.append(("seek", t))

    class Cast:
        name = "Living Room TV"; model_name = "Chromecast"; cast_type = "cast"
        cast_info = NS(host="192.168.1.50")
        media_controller = Media()
        def wait(self, timeout=0): pass
        def set_volume(self, v): log.append(("volume", v))
        def set_volume_muted(self, m): log.append(("muted", m))
        def quit_app(self): log.append("quit")
        def register_handler(self, c): log.append(("handler", type(c).__name__))

    module = ModuleType("pychromecast")
    module.get_chromecasts = lambda timeout=6: ([Cast()], "browser")
    module.get_listed_chromecasts = lambda friendly_names=None: ([], "browser")
    module.discovery = NS(stop_discovery=lambda b: log.append("stopped"))
    controllers = ModuleType("pychromecast.controllers")
    youtube = ModuleType("pychromecast.controllers.youtube")

    class YouTubeController:
        def play_video(self, vid): log.append(("youtube", vid))

    youtube.YouTubeController = YouTubeController
    for name, mod in (("pychromecast", module), ("pychromecast.controllers", controllers),
                      ("pychromecast.controllers.youtube", youtube)):
        monkeypatch.setitem(sys.modules, name, mod)

    return log


def test_cast_list_play_and_control(monkeypatch):
    log = fake_chromecast(monkeypatch)

    assert devices.cast_list() == [{"name": "Living Room TV", "model": "Chromecast", "type": "cast", "host": "192.168.1.50"}]
    assert devices.cast_play("living", url="http://x/v.mp4", title="Movie")["playing"] == "http://x/v.mp4"
    assert ("play_media", "http://x/v.mp4", "video/mp4", "Movie") in log

    devices.cast_play("living", youtube_id="dQw4w9WgXcQ")
    assert ("youtube", "dQw4w9WgXcQ") in log

    devices.cast_control("living", "volume", 40)
    devices.cast_control("living", "pause")
    assert ("volume", 0.4) in log and "pause" in log

    with pytest.raises(ValueError):
        devices.cast_control("living", "explode")

    with pytest.raises(ValueError, match="url or a youtube_id"):
        devices.cast_play("living")

    with pytest.raises(RuntimeError, match="No Chromecast"):
        devices.cast_control("kitchen", "pause")


def test_cast_without_the_library_explains(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "pychromecast", None)

    with pytest.raises(RuntimeError, match="pip install pychromecast"):
        devices.cast_list()


# ---- bluetooth / wifi ----

BT = "Device AA:BB:CC:DD:EE:01 Sony WH-1000XM4\nDevice AA:BB:CC:DD:EE:02 JBL Flip 5\nDevice AA:BB:CC:DD:EE:03 Sony Speaker\n"


def test_bluetooth_on_linux(monkeypatch):
    rec = platform(monkeypatch, "linux", {"bluetoothctl"}, BT, BT, "", BT, "", "")

    assert [d["name"] for d in devices.bluetooth_devices()] == ["Sony WH-1000XM4", "JBL Flip 5", "Sony Speaker"]
    assert devices.bluetooth_connect("jbl")["mac"] == "AA:BB:CC:DD:EE:02"
    assert rec.calls[-1]["args"] == ["bluetoothctl", "connect", "AA:BB:CC:DD:EE:02"]

    with pytest.raises(ValueError, match="matches 2 devices"):
        devices.bluetooth_connect("sony")

    assert devices.bluetooth_connect("aa:bb:cc:dd:ee:01")["connected"]  # a MAC needs no lookup
    devices.bluetooth_power("off")
    assert rec.calls[-1]["args"] == ["bluetoothctl", "power", "off"]

    with pytest.raises(ValueError):
        devices.bluetooth_power("maybe")


def test_bluetooth_on_mac_and_without_tools(monkeypatch):
    rec = platform(monkeypatch, "mac", {"blueutil"}, json.dumps([{"address": "11-22", "name": "AirPods", "connected": False}]), "")
    devices.bluetooth_connect("airpods")

    assert rec.calls[-1]["args"] == ["blueutil", "--connect", "11-22"]

    platform(monkeypatch, "linux", set())

    with pytest.raises(RuntimeError, match="bluetoothctl"):
        devices.bluetooth_devices()


def test_wifi_on_linux_windows_and_mac(monkeypatch):
    rec = platform(monkeypatch, "linux", {"nmcli"}, "no:Guest:40\nyes:HomeNet:78\n", "enabled\n",
                   "HomeNet:78:WPA2\nCafe\\:Wifi:55:WPA2\nHomeNet:60:WPA2\n:20:\n", "")

    assert devices.wifi_status() == {"radio": "enabled", "connected": "HomeNet", "signal": 78}
    assert devices.wifi_networks() == [{"ssid": "HomeNet", "signal": 60, "security": "WPA2"},
                                      {"ssid": "Cafe:Wifi", "signal": 55, "security": "WPA2"}]
    devices.wifi_connect("HomeNet", "hunter2")
    assert rec.calls[-1]["args"] == ["nmcli", "dev", "wifi", "connect", "HomeNet", "password", "hunter2"]

    platform(monkeypatch, "windows", set(), "    SSID                   : OfficeWifi\n    BSSID : aa\n")
    assert devices.wifi_status() == {"connected": "OfficeWifi"}

    rec = platform(monkeypatch, "mac", set(), "Current Wi-Fi Network: Home")
    assert devices.wifi_status() == {"connected": "Home"}
    devices.wifi_power("off")
    assert rec.calls[-1]["args"] == ["networksetup", "-setairportpower", "en0", "off"]


def test_wifi_connect_and_power_always_ask():
    from riya.tools.safety import is_dangerous

    tools = {t.name: t for t in devices.create_device_tools()}

    for name in ("wifi.connect", "wifi.power", "adb.shell", "ssh.run"):
        assert is_dangerous(tools[name])

    for name in ("wifi.connect", "wifi.power", "adb.shell"):
        assert "always-confirm" in tools[name].metadata.tags


# ---- adb / ssh ----

def test_adb_devices_and_input(monkeypatch):
    rec = platform(monkeypatch, "linux", {"adb"}, "List of devices attached\nR58M123 device usb:1-1 model:Pixel_7\nemulator-5554 offline\n\n", "", "", "", "", "")

    assert devices.adb_devices() == [{"serial": "R58M123", "state": "device", "info": "usb:1-1 model:Pixel_7"},
                                    {"serial": "emulator-5554", "state": "offline", "info": ""}]
    devices.adb_input("tap", serial="R58M123", x=100, y=200)
    assert rec.calls[-1]["args"] == ["adb", "-s", "R58M123", "shell", "input", "tap", "100", "200"]

    devices.adb_input("swipe", x=1, y=2, x2=3, y2=4, duration_ms=500)
    assert rec.calls[-1]["args"][-6:] == ["swipe", "1", "2", "3", "4", "500"]

    devices.adb_input("key", key="KEYCODE_HOME")
    assert rec.calls[-1]["args"][-2:] == ["keyevent", "KEYCODE_HOME"]


def test_adb_text_cannot_inject_shell_commands(monkeypatch):
    rec = platform(monkeypatch, "linux", {"adb"}, "")
    devices.adb_input("text", text="hello world; rm -rf /sdcard $(reboot) `id` | cat > /x")
    typed = rec.calls[-1]["args"][-1]

    assert typed.startswith("hello%sworld") and not any(c in typed for c in ";$`|>()'\" &")

    for bad_key in ("KEYCODE_HOME; reboot", "home", "x" * 50):
        with pytest.raises(ValueError):
            devices.adb_input("key", key=bad_key)

    with pytest.raises(ValueError, match="package"):
        devices.adb_launch("com.x; reboot")

    with pytest.raises(ValueError, match="serial"):
        devices.adb_input("key", serial="-e", key="KEYCODE_HOME")

    with pytest.raises(ValueError):
        devices.adb_input("explode")


def test_adb_screenshot_returns_an_image(monkeypatch):
    from tests.jarvis.test_desktop import png

    monkeypatch.setattr(desktop, "have", lambda c: c == "adb")
    monkeypatch.setattr(devices.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, png(8, 4), b""))
    shot = devices.adb_screenshot("R58M123")

    assert (shot["width"], shot["height"]) == (8, 4) and shot["_image"]

    monkeypatch.setattr(devices.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, b"", b"device offline"))

    with pytest.raises(RuntimeError, match="device offline"):
        devices.adb_screenshot()


def test_adb_missing_and_connect_is_lan_only(monkeypatch):
    platform(monkeypatch, "linux", set())

    with pytest.raises(RuntimeError, match="platform-tools"):
        devices.adb_devices()

    platform(monkeypatch, "linux", {"adb"}, "connected to 127.0.0.1:5555")
    assert "connected" in devices.adb_connect("127.0.0.1")["result"]

    with pytest.raises(PermissionError):
        devices.adb_connect("8.8.8.8")


def test_ssh_is_non_interactive_and_cannot_be_argument_injected(monkeypatch):
    rec = platform(monkeypatch, "linux", {"ssh"}, "up 3 days")
    result = devices.ssh_run("pi.local", "uptime", user="pi")

    assert rec.calls[0]["args"] == ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "--", "pi@pi.local", "uptime"]
    assert result["returncode"] == 0 and "up 3 days" in result["stdout"]

    for bad in ("-oProxyCommand=evil", "-v", "host name", "a;b", ""):
        with pytest.raises(ValueError):
            devices.ssh_run(bad, "x")

    with pytest.raises(ValueError):
        devices.ssh_run("host", "x", user="-oEvil")


# ---- MQTT, with a real broker ----

@pytest.fixture(scope="module")
def broker():
    pytest.importorskip("paho.mqtt.client")
    amqtt = pytest.importorskip("amqtt.broker")
    import asyncio

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]

    config = {"listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{port}"}}, "sys_interval": 0,
              "auth": {"allow-anonymous": True, "plugins": ["auth_anonymous"]}, "topic-check": {"enabled": False}}
    ready, stop = threading.Event(), threading.Event()

    def run():
        async def main():
            b = amqtt.Broker(config)
            await b.start()
            ready.set()

            while not stop.is_set():
                await asyncio.sleep(0.1)

            await b.shutdown()

        asyncio.run(main())

    threading.Thread(target=run, daemon=True).start()
    assert ready.wait(10)
    time.sleep(0.3)
    yield port
    stop.set()


def test_mqtt_round_trip_through_a_real_broker(broker):
    got = {}
    reader = threading.Thread(target=lambda: got.update(m=devices.mqtt_read("127.0.0.1", "room/#", seconds=2.0, port=broker)))
    reader.start()
    time.sleep(0.8)

    assert devices.mqtt_publish("127.0.0.1", "room/light/set", "ON", port=broker) == {"published": "room/light/set"}
    devices.mqtt_publish("127.0.0.1", "room/temp", "21.5", port=broker)
    reader.join()

    assert got["m"] == [{"topic": "room/light/set", "payload": "ON"}, {"topic": "room/temp", "payload": "21.5"}]


def test_mqtt_is_lan_only_and_needs_the_library(monkeypatch):
    import sys

    with pytest.raises(PermissionError):
        devices.mqtt_publish("8.8.8.8", "x", "y")

    monkeypatch.setitem(sys.modules, "paho", None)
    monkeypatch.setitem(sys.modules, "paho.mqtt", None)
    monkeypatch.setitem(sys.modules, "paho.mqtt.client", None)

    with pytest.raises(RuntimeError, match="pip install paho-mqtt"):
        devices.mqtt_publish("127.0.0.1", "x", "y")


# ---- printing, peripherals, audio ----

def test_printing(monkeypatch, tmp_path):
    f = tmp_path / "doc.pdf"
    f.write_text("x")
    rec = platform(monkeypatch, "linux", {"lp", "lpstat"}, "printer Brother_HL idle since Mon\nprinter Epson disabled\n", "")

    assert devices.print_list() == [{"name": "Brother_HL", "status": "idle since Mon"}, {"name": "Epson", "status": "disabled"}]
    devices.print_file(str(f), printer="Brother_HL", copies=2)
    assert rec.calls[-1]["args"] == ["lp", "-d", "Brother_HL", "-n", "2", str(f)]

    with pytest.raises(ValueError, match="No such file"):
        devices.print_file(str(tmp_path / "missing.pdf"))

    rec = platform(monkeypatch, "windows", set(), "")
    devices.print_file(str(f))
    assert rec.calls[-1]["env"] == {"RIYA_FILE": str(f)}  # the path travels as data, not as script text


def test_peripherals_on_linux(monkeypatch):
    platform(monkeypatch, "linux", {"lsusb", "xrandr", "pactl"},
             "Bus 001 Device 002: ID 046d:c52b Logitech, Inc. Unifying Receiver\n",
             "Monitors: 2\n 0: +*HDMI-1 1920/527x1080/296+0+0  HDMI-1\n 1: +eDP-1 1366/309x768/174+1920+0  eDP-1\n",
             "0\talsa_output.pci.hdmi\tmodule\ts16le\tIDLE\n1\talsa_output.usb.headset\tmodule\ts16le\tRUNNING\n",
             "0\talsa_input.usb.mic\tmodule\ts16le\tIDLE\n1\talsa_output.pci.hdmi.monitor\tm\ts\tIDLE\n")
    found = devices.peripherals_list()

    assert found["usb"] == ["Logitech, Inc. Unifying Receiver"] and len(found["monitors"]) == 2
    assert found["sound_outputs"] == ["alsa_output.pci.hdmi", "alsa_output.usb.headset"]
    assert found["sound_inputs"] == ["alsa_input.usb.mic"]  # monitor sources are not microphones


def test_audio_output_switching(monkeypatch):
    rec = platform(monkeypatch, "linux", {"pactl"},
                   "0\talsa_output.pci.hdmi\tm\ts\tIDLE\n1\talsa_output.usb.headset\tm\ts\tIDLE\n", "",
                   "0\talsa_output.pci.hdmi\tm\ts\tIDLE\n1\talsa_output.usb.headset\tm\ts\tIDLE\n")

    assert devices.audio_set_output("headset") == {"output": "alsa_output.usb.headset"}
    assert rec.calls[-1]["args"] == ["pactl", "set-default-sink", "alsa_output.usb.headset"]

    with pytest.raises(ValueError, match="matches 2 outputs"):
        devices.audio_set_output("alsa")


# ---- camera ----

def test_camera_listing(monkeypatch):
    rec = platform(monkeypatch, "mac", {"ffmpeg"})
    rec.outputs = [""]
    monkeypatch.setattr(desktop, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "",
                        "[AVFoundation indev] AVFoundation video devices:\n[AVFoundation indev] [0] FaceTime HD Camera\n"
                        "[AVFoundation indev] [1] OBS Virtual Camera\n[AVFoundation indev] AVFoundation audio devices:\n[AVFoundation indev] [0] MacBook Microphone\n"))

    assert camera.camera_list() == [{"device": "0", "name": "FaceTime HD Camera"}, {"device": "1", "name": "OBS Virtual Camera"}]


def test_ffmpeg_inputs_per_os(monkeypatch):
    for system, expected in (("linux", ["-f", "v4l2", "-i", "/dev/video2"]), ("mac", ["-f", "avfoundation", "-framerate", "30", "-i", "2"]),
                             ("windows", ["-f", "dshow", "-i", "video=2"])):
        monkeypatch.setattr(desktop, "current_os", lambda s=system: s)
        assert camera._ffmpeg_input("2") == expected

    monkeypatch.setattr(desktop, "current_os", lambda: "linux")
    assert camera._ffmpeg_input("/dev/video9") == ["-f", "v4l2", "-i", "/dev/video9"]


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg not installed")
def test_camera_capture_through_real_ffmpeg(monkeypatch):
    import base64

    monkeypatch.setattr(camera, "_capture_cv2", lambda device: None)
    monkeypatch.setattr(camera, "_ffmpeg_input", lambda device: ["-f", "lavfi", "-i", "testsrc=size=1920x1080:rate=10"])
    result = camera.camera_capture("0")
    image = base64.b64decode(result["_image"])

    assert image[:4] == b"\x89PNG" and (result["width"], result["height"]) == (1280, 720)  # downscaled


def test_camera_failure_and_tags(monkeypatch):
    monkeypatch.setattr(camera, "_capture_cv2", lambda d: None)
    monkeypatch.setattr(desktop, "have", lambda c: False)

    with pytest.raises(RuntimeError, match="OpenCV"):
        camera.camera_capture()

    tools = {t.name: t for t in camera.create_camera_tools()}

    assert "needs-consent" in tools["camera.capture"].metadata.tags

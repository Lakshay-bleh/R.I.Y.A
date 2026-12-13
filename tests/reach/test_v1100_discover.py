from pathlib import Path

from riya.reach import discover
from riya.reach.discover import Discovery, kind_of, vendor_of


class Net:
    def neighbours(self):
        return {"devices": [{"ip": "192.168.1.1", "mac": "d8:78:c9:28:1c:5a", "name": "", "router": True},
                            {"ip": "192.168.1.20", "mac": "24:0a:c4:11:22:33", "name": "", "router": False},
                            {"ip": "192.168.1.30", "mac": "02:11:22:33:44:55", "name": "Asha-iPhone", "router": False},
                            {"ip": "192.168.1.40", "mac": "b8:e9:37:00:00:01", "name": "", "router": False}]}


AVAHI = ("=;wlo1;IPv4;Brother HL-L2350;_ipp._tcp;local;BRN123.local;192.168.1.50;631;\n"
         "=;wlo1;IPv4;Living Room TV;_googlecast._tcp;local;Chromecast.local;192.168.1.60;8009;\n"
         "=;wlo1;IPv6;ignored;_ipp._tcp;local;x.local;fe80::1;631;\n")


class FakeSock:
    def __init__(self):
        self.sent = []
        self.queue = [(b"HTTP/1.1 200 OK\r\nST: urn:schemas-upnp-org:device:MediaRenderer:1\r\nSERVER: Linux UPnP/1.0\r\nLOCATION: http://192.168.1.70:49152/d.xml\r\n\r\n", ("192.168.1.70", 1900))]

    def settimeout(self, t): pass
    def setsockopt(self, *a): pass
    def sendto(self, data, addr): self.sent.append((data, addr))
    def close(self): pass

    def recvfrom(self, n):
        if self.queue:
            return self.queue.pop(0)

        import socket

        raise socket.timeout()


def make(sock=None, avahi=True):
    return Discovery(network=Net(), runner=lambda cmd, t=12: AVAHI, which=lambda n: "/usr/bin/x" if avahi and n == "avahi-browse" else None, ssdp_socket=sock or FakeSock(),
                     fetch=lambda url: "<friendlyName>Bedroom Samsung TV</friendlyName><modelName>UA43</modelName>", zeroconf_module=False)


def test_scan_lists_names_and_kinds(monkeypatch):
    monkeypatch.setattr(discover, "_oui_files", lambda: [])
    sock = FakeSock()
    out = make(sock).scan(seconds=2.0)
    by_ip = {d["ip"]: d for d in out["devices"]}

    assert by_ip["192.168.1.1"]["kind"] == "router"
    assert by_ip["192.168.1.20"]["kind"] == "ESP board" and by_ip["192.168.1.20"]["vendor"] == "Espressif"
    assert by_ip["192.168.1.30"]["kind"] == "phone"
    assert by_ip["192.168.1.40"]["kind"] == "speaker"
    assert by_ip["192.168.1.50"]["kind"] == "printer" and by_ip["192.168.1.50"]["name"].startswith("Brother")
    assert by_ip["192.168.1.60"]["name"] == "Living Room TV" and "TV" in by_ip["192.168.1.60"]["kind"]
    assert by_ip["192.168.1.70"]["name"] == "Bedroom Samsung TV" and by_ip["192.168.1.70"]["kind"] == "TV or speaker"
    assert b"M-SEARCH" in sock.sent[0][0] and sock.sent[0][1] == ("239.255.255.250", 1900)
    assert "7 devices" in out["message"] or "devices on your network" in out["message"]


def test_without_avahi_or_zeroconf_it_says_what_to_install(monkeypatch):
    monkeypatch.setattr(discover, "_oui_files", lambda: [])
    monkeypatch.setitem(__import__("sys").modules, "zeroconf", None)
    out = make(avahi=False).scan(seconds=2.0)

    assert "avahi-utils" in out["message"]


def test_vendor_from_an_oui_file(tmp_path):
    f = tmp_path / "oui.txt"
    f.write_text("A8-BB-CC   (hex)\t\tAcme Gadgets Ltd\nA8BBCC     (base 16)\t\tAcme Gadgets Ltd\n")

    assert vendor_of("a8:bb:cc:00:00:01", [f]) == "Acme Gadgets Ltd"
    assert "private" in vendor_of("da:bb:cc:00:00:01", [f])


def test_kind_rules():
    assert kind_of({"services": ["_hap._tcp."]}) == "smart-home device"
    assert kind_of({"name": "ESP-1A2B3C"}) == "ESP board"
    assert kind_of({"vendor": "Canon Inc."}) == "printer"
    assert kind_of({}) == "unknown"

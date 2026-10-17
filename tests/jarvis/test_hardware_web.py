import socket
import sys
from types import ModuleType, SimpleNamespace

import pytest

from riya.tools.builtin import hardware, web


def test_magic_packet_layout():
    packet = hardware.magic_packet("AA:BB:CC:DD:EE:FF")

    assert len(packet) == 102 and packet[:6] == b"\xff" * 6
    assert packet[6:12] == bytes.fromhex("AABBCCDDEEFF") and packet.count(packet[6:12]) == 16
    assert hardware.magic_packet("aa-bb-cc-dd-ee-ff") == packet

    with pytest.raises(ValueError):
        hardware.magic_packet("nope")


def test_wake_on_lan_broadcasts_on_port_9(monkeypatch):
    sent = []

    class Sock:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def setsockopt(self, *a): pass
        def sendto(self, data, addr): sent.append((len(data), addr))

    monkeypatch.setattr(socket, "socket", lambda *a: Sock())
    hardware.wake_on_lan("AA:BB:CC:DD:EE:FF", "192.168.1.255")

    assert sent == [(102, ("192.168.1.255", 9))]


def fake_serial(monkeypatch, replies):
    log = {}
    module = ModuleType("serial")

    class Serial:
        def __init__(self, port, baud, timeout):
            log.update(port=port, baud=baud, timeout=timeout, written=[])
            self.lines = list(replies)

        def __enter__(self): return self
        def __exit__(self, *a): pass
        def write(self, data): log["written"].append(data)
        def flush(self): pass
        def readline(self): return self.lines.pop(0) if self.lines else b""

    tools = ModuleType("serial.tools")
    ports = ModuleType("serial.tools.list_ports")
    ports.comports = lambda: [SimpleNamespace(device="/dev/ttyUSB0", description="CH340")]
    tools.list_ports = ports
    module.Serial, module.tools = Serial, tools
    monkeypatch.setitem(sys.modules, "serial", module)
    monkeypatch.setitem(sys.modules, "serial.tools", tools)
    monkeypatch.setitem(sys.modules, "serial.tools.list_ports", ports)

    return log


def test_serial_send_and_ports(monkeypatch):
    log = fake_serial(monkeypatch, [b"OK\r\n", b"READY\n"])

    assert hardware.serial_ports() == [{"port": "/dev/ttyUSB0", "description": "CH340"}]
    result = hardware.serial_send("/dev/ttyUSB0", "LED ON", baud=115200, read_lines=3)

    assert log["written"] == [b"LED ON\n"] and log["baud"] == 115200
    assert result == {"sent": "LED ON", "replies": ["OK", "READY"]}


def test_serial_without_pyserial_explains(monkeypatch):
    monkeypatch.setitem(sys.modules, "serial", None)

    with pytest.raises(RuntimeError, match="pyserial"):
        hardware.serial_ports()


def test_serial_send_is_dangerous():
    from riya.tools.safety import is_dangerous

    tools = {t.name: t for t in hardware.create_hardware_tools()}

    assert is_dangerous(tools["hardware.serial_send"]) and not is_dangerous(tools["hardware.serial_ports"])


# ---- web ----

PAGE = """<html><head><title> Hello </title><style>p{}</style><script>evil()</script></head>
<body><nav>menu</nav><h1>Heading</h1><p>First <b>bold</b> para.</p><p>Second.</p>
<footer>copyright</footer></body></html>"""

RESULTS = """<div class="result"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fa&rut=x">Example <b>A</b></a>
<a class="result__snippet" href="x">About   A</a></div>
<div class="result"><a class="result__a" href="https://direct.example/b">B</a>
<a class="result__snippet" href="x">About B</a></div>"""


def test_html_to_text_drops_scripts_styles_and_chrome():
    title, text = web.html_to_text(PAGE)

    assert title == "Hello"
    assert "Heading" in text and "First bold para." in text and "Second." in text
    assert "evil" not in text and "menu" not in text and "copyright" not in text


class Resp:
    def __init__(self, text, kind="text/html"):
        self.text, self.headers = text, {"content-type": kind}

    def raise_for_status(self): pass


def test_fetch(monkeypatch):
    monkeypatch.setattr(web, "_get", lambda url, **k: Resp(PAGE))
    result = web.web_fetch("https://example.com", max_chars=20)

    assert result["title"] == "Hello" and len(result["text"]) == 20 and result["truncated"]


def test_fetch_rejects_non_http_schemes():
    for url in ("file:///etc/passwd", "ftp://x", "javascript:alert(1)"):
        with pytest.raises(ValueError):
            web.web_fetch(url)


def test_search_parses_results_and_unwraps_redirects(monkeypatch):
    import requests

    monkeypatch.setattr(requests, "post", lambda *a, **k: Resp(RESULTS))
    results = web.web_search("anything", limit=5)

    assert results == [
        {"title": "Example A", "url": "https://example.com/a", "snippet": "About A"},
        {"title": "B", "url": "https://direct.example/b", "snippet": "About B"},
    ]
    assert len(web.web_search("anything", limit=1)) == 1

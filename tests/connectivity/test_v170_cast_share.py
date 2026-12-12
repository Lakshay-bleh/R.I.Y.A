"""1.7 CONNECTIVITY: casting, sharing with the phone, printing, scanning, shares, Wake-on-LAN and SSH."""

import json

import pytest

from riya.connectivity import share as sharemod
from riya.connectivity.base import ConnError, Missing
from riya.connectivity.cast import Caster, parse_description, youtube_id
from riya.connectivity.share import Sharing, add_share, get_share

DESC = """<?xml version="1.0"?><root xmlns="urn:schemas-upnp-org:device-1-0"><device><friendlyName>Living Room TV</friendlyName><serviceList>
<service><serviceType>urn:schemas-upnp-org:service:RenderingControl:1</serviceType><controlURL>/rc</controlURL></service>
<service><serviceType>urn:schemas-upnp-org:service:AVTransport:1</serviceType><controlURL>/avt/ctl</controlURL></service></serviceList></device></root>"""


def test_parse_dlna_description():
    d = parse_description(DESC, "http://192.168.1.50:8080/desc.xml")

    assert d == {"kind": "dlna", "name": "Living Room TV", "control": "http://192.168.1.50:8080/avt/ctl", "host": "192.168.1.50"}
    assert parse_description("<nope", "http://x/") is None


def test_youtube_id():
    assert youtube_id("https://www.youtube.com/watch?v=abc123XYZ_-") == "abc123XYZ_-" and youtube_id("https://youtu.be/abc") == "abc" and youtube_id("https://example.com/v.mp4") is None


def caster(**kw):
    sent = []
    c = Caster(ssdp=lambda: kw.get("urls", ["http://192.168.1.50:8080/desc.xml"]), describe=lambda u: DESC, mdns=lambda: kw.get("mdns", []), post=lambda url, action, env: sent.append((url, action, env)),
               chromecast=kw.get("cc"))
    c.sent = sent

    return c


def test_devices_found_by_ssdp():
    r = caster().devices()

    assert r["count"] == 1 and "Living Room TV (DLNA)" in r["summary"]


def test_cast_url_to_dlna_tv_sends_set_uri_then_play():
    c = caster()
    r = c.play("http://example.com/a&b.mp4", "living")

    assert r["message"] == "Playing on Living Room TV." and [s[1] for s in c.sent] == ["SetAVTransportURI", "Play"]
    assert "a&amp;b.mp4" in c.sent[0][2] and c.sent[0][0] == "http://192.168.1.50:8080/avt/ctl"


def test_cast_to_the_tv_with_one_device_needs_no_name():
    assert caster().play("http://x/v.mp4", "the tv")["device"] == "Living Room TV"


def test_cast_with_two_devices_asks_which():
    c = Caster(ssdp=lambda: [], mdns=lambda: [{"kind": "chromecast", "name": "Bedroom", "host": "1.1.1.1", "port": 8009}, {"kind": "chromecast", "name": "Kitchen", "host": "1.1.1.2", "port": 8009}])

    with pytest.raises(ConnError, match="Bedroom, Kitchen"):
        c.pick(None)


def test_chromecast_without_pychromecast_says_what_is_missing(monkeypatch):
    import builtins

    real = builtins.__import__
    monkeypatch.setattr(builtins, "__import__", lambda n, *a, **k: (_ for _ in ()).throw(ImportError()) if n == "pychromecast" else real(n, *a, **k))
    c = caster(urls=[], mdns=[{"kind": "chromecast", "name": "Bedroom", "host": "1.1.1.1", "port": 8009}])

    assert "pip install pychromecast" in c.devices()["summary"]

    with pytest.raises(Missing, match="pip install pychromecast"):
        c.play("http://x/v.mp4")


def test_chromecast_plays_media_with_pychromecast():
    log = []

    class MC:
        def play_media(self, url, kind):
            log.append((url, kind))

        def block_until_active(self, t):
            pass

    class Cast:
        media_controller = MC()

        def wait(self):
            pass

    class Browser:
        def stop_discovery(self):
            log.append("stopped")

    class PyCC:
        @staticmethod
        def get_listed_chromecasts(friendly_names):
            return [Cast()], Browser()

    c = caster(urls=[], mdns=[{"kind": "chromecast", "name": "Bedroom", "host": "1.1.1.1", "port": 8009}], cc=PyCC)

    assert c.play("http://x/v.mp4")["device"] == "Bedroom" and log == [("http://x/v.mp4", "video/mp4"), "stopped"]


def test_nothing_to_cast_to_is_said():
    with pytest.raises(ConnError, match="no TVs"):
        caster(urls=[]).play("http://x/v.mp4")


# ------------------------------------------------------------------ sharing

def sharing(fake, answers, home, which=lambda t: "/x/" + t):
    return Sharing(fake(answers), which=which, system="linux", home=home, phone_url=lambda: "http://192.168.1.5:8723")


def test_send_file_prefers_kde_connect(fake, tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("hi")
    s = sharing(fake, {"kdeconnect-cli -a --id-name-only": "abc123 My Phone\n", "kdeconnect-cli -d abc123 --share": ""}, tmp_path)
    r = s.send(str(f))

    assert r["via"] == "KDE Connect" and s.run.ran(f"kdeconnect-cli -d abc123 --share {f}")


def test_send_link_text_and_clipboard_over_kde(fake, tmp_path, monkeypatch):
    s = sharing(fake, {"kdeconnect-cli -a --id-name-only": "abc My Phone\n", "kdeconnect-cli -d abc --share-text": "", "wl-paste": "copied words"}, tmp_path)
    monkeypatch.setattr(sharemod, "clipboard_text", lambda system, which, run: "copied words")
    s.send("https://example.com")
    s.send("clipboard")

    assert [c[-1] for c in s.run.calls if "--share-text" in c] == ["https://example.com", "copied words"]


def test_send_falls_back_to_adb_push(fake, tmp_path):
    f = tmp_path / "pic.png"
    f.write_bytes(b"x")
    s = sharing(fake, {"kdeconnect-cli": "", "adb devices": "List of devices attached\nR58M\tdevice\n", "adb -s R58M push": ""}, tmp_path, which=lambda t: None if t == "kdeconnect-cli" else "/x/" + t)
    r = s.send(str(f))

    assert r["via"] == "adb" and s.run.ran(f"adb -s R58M push {f} /sdcard/Download/pic.png")


def test_send_link_over_adb_opens_it(fake, tmp_path):
    s = sharing(fake, {"adb devices": "List of devices attached\nR58M\tdevice\n", "adb -s R58M shell am start": ""}, tmp_path, which=lambda t: None if t == "kdeconnect-cli" else "/x/" + t)

    assert "Opened the link" in s.send("https://example.com")["message"]


def test_send_falls_back_to_a_download_link_on_the_phone_app(fake, tmp_path):
    f = tmp_path / "doc.pdf"
    f.write_bytes(b"%PDF")
    s = sharing(fake, {}, tmp_path, which=lambda t: None)
    r = s.send(str(f))
    token = r["link"].rsplit("/", 1)[1]

    assert r["link"].startswith("http://192.168.1.5:8723/dl/") and get_share(token) == f.resolve()


def test_share_links_expire_and_unknown_tokens_are_refused(tmp_path):
    f = tmp_path / "x.txt"
    f.write_text("x")
    token = add_share(str(f), clock=lambda: 1000.0)

    assert get_share(token, clock=lambda: 1000.0 + 10) == f.resolve() and get_share(token, clock=lambda: 1000.0 + 4000) is None and get_share("nope") is None


def test_share_refuses_a_folder(tmp_path):
    with pytest.raises(ConnError):
        add_share(str(tmp_path))


def test_phone_app_serves_the_one_time_link(tmp_path):
    import http.client
    import threading

    from riya.phone.server import PhoneServer
    from riya.phone.store import PairingGate, PhoneStore

    f = tmp_path / "doc.txt"
    f.write_text("hello phone")
    token = add_share(str(f))
    server = PhoneServer(type("S", (), {})(), "127.0.0.1", 0, PhoneStore(tmp_path / "p.json"), PairingGate(), None)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    try:
        c = http.client.HTTPConnection("127.0.0.1", server.port)
        c.request("GET", f"/dl/{token}")
        r = c.getresponse()

        assert r.status == 200 and r.read() == b"hello phone" and "doc.txt" in r.getheader("Content-Disposition")
        c.request("GET", "/dl/not-a-token")
        assert c.getresponse().status == 404
        c.close()
    finally:
        server.shutdown()
        server.server_close()


def test_receive_pulls_the_newest_file(fake, tmp_path):
    s = sharing(fake, {"adb devices": "List of devices attached\nR58M\tdevice\n", "adb -s R58M shell ls -t": "new.jpg\nold.jpg\n", "adb -s R58M pull": ""}, tmp_path, which=lambda t: None if t == "kdeconnect-cli" else "/x/" + t)
    r = s.receive()

    assert r["path"].replace("\\", "/").endswith("from-phone/new.jpg") and s.run.ran("adb -s R58M pull /sdcard/Download/new.jpg")


def test_no_phone_anywhere_explains_the_options(fake, tmp_path):
    s = sharing(fake, {}, tmp_path, which=lambda t: None)

    with pytest.raises(ConnError, match="KDE Connect"):
        s.send("just some words")


# ------------------------------------------------------------------ print, scan, shares, wol, ssh

def test_printers_listing(fake, tmp_path):
    s = sharing(fake, {"lpstat -p -d": "printer HP-1005 is idle.  enabled since Mon\nsystem default destination: HP-1005\n"}, tmp_path)
    r = s.printers()

    assert r["default"] == "HP-1005" and r["printers"][0]["default"] and "HP-1005 (default)" in r["summary"]


def test_print_file_builds_the_lp_command(fake, tmp_path):
    f = tmp_path / "r.pdf"
    f.write_bytes(b"%PDF")
    s = sharing(fake, {"lp ": "request id is HP-1005-4 (1 file(s))\n"}, tmp_path)
    s.print_file(str(f), "HP-1005", 2)

    assert s.run.calls[-1] == ["lp", "-d", "HP-1005", "-n", "2", str(f)]

    with pytest.raises(ConnError, match="not a file"):
        s.print_file(str(tmp_path / "missing.pdf"))


def test_scan_page_lists_then_scans(fake, tmp_path):
    s = sharing(fake, {"scanimage -L": "device `epson2:net:1.2.3.4' is a Epson XP-4100\n", "scanimage -d": ""}, tmp_path)
    r = s.scan_page(str(tmp_path / "s.png"))

    assert r["path"].endswith("s.png") and s.run.calls[-1][:4] == ["scanimage", "-d", "epson2:net:1.2.3.4", "--format=png"]


def test_scan_with_no_scanner(fake, tmp_path):
    with pytest.raises(ConnError, match="no scanner"):
        sharing(fake, {"scanimage -L": "\n"}, tmp_path).scan_page()


def test_mount_smb_and_nfs(fake, tmp_path):
    s = sharing(fake, {"gio mount smb://nas/media": "", "sudo -n mount -t nfs nas:/export /mnt/nas": ""}, tmp_path)

    assert "Mounted smb://nas/media" in s.mount_share("smb://nas/media", None)["message"]
    assert s.mount_share("nas:/export", mount_point="/mnt/nas")["mounted"] == "nas:/export"

    with pytest.raises(ConnError, match="Where should it go"):
        s.mount_share("nas:/export")


def test_wake_on_lan_sends_the_magic_packet(fake, tmp_path):
    sent = []

    class Sock:
        def __init__(self, *a):
            pass

        def setsockopt(self, *a):
            pass

        def sendto(self, data, addr):
            sent.append((data, addr))

        def close(self):
            pass

    r = sharing(fake, {}, tmp_path).wake("AA-BB-CC-DD-EE-FF", sock_factory=Sock)

    assert r["mac"] == "aa:bb:cc:dd:ee:ff" and sent[0][0] == b"\xff" * 6 + bytes.fromhex("aabbccddeeff") * 16 and sent[0][1] == ("255.255.255.255", 9)

    with pytest.raises(ConnError, match="hardware address"):
        sharing(fake, {}, tmp_path).wake("nope")


def test_ssh_hosts_save_run_and_copy(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    (tmp_path / ".ssh").mkdir()
    (tmp_path / ".ssh" / "config").write_text("Host nas\n  HostName 10.0.0.9\nHost *\n  ForwardAgent no\n")
    s = sharing(fake, {"ssh ": "hello\n", "scp ": ""}, tmp_path)
    s.save_host("vm", "me@10.0.0.7", 2222, "/k/id")
    names = {h["name"]: h for h in s.hosts()["hosts"]}

    assert set(names) == {"vm", "nas"} and names["nas"]["source"] == "~/.ssh/config"
    r = s.ssh_run("vm", "uptime")

    assert r["message"] == "hello" and s.run.calls[-1] == ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "StrictHostKeyChecking=accept-new", "-p", "2222", "-i", "/k/id", "me@10.0.0.7", "uptime"]
    (tmp_path / "f.txt").write_text("x")
    s.ssh_copy("vm", str(tmp_path / "f.txt"), "/tmp/f.txt")

    assert s.run.calls[-1][:2] == ["scp", "-r"] and "-P" in s.run.calls[-1] and s.run.calls[-1][-1] == "me@10.0.0.7:/tmp/f.txt"


def test_ssh_refuses_odd_host_strings(fake, tmp_path):
    with pytest.raises(ConnError, match="not a host I know"):
        sharing(fake, {}, tmp_path).ssh_run("a b; rm -rf /", "ls")

    with pytest.raises(ConnError):
        sharing(fake, {}, tmp_path).save_host("bad name", "x")

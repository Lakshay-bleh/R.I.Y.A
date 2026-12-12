"""1.7 CONNECTIVITY: spoken commands reach the right tool, and every tool is registered with sensible risk."""

import pytest

from riya.wake.intents import match


@pytest.mark.parametrize("said,name", [
    ("connect to wifi Lakshay5G", "wifi connect"), ("connect to Lakshay5G wifi", "wifi connect"), ("join the Cafe network", "wifi connect"),
    ("turn on hotspot", "hotspot"), ("turn off the hotspot", "hotspot"), ("start a hotspot", "hotspot"),
    ("connect my earbuds", "bluetooth"), ("disconnect my earbuds", "bluetooth"), ("connect to bluetooth speaker", "bluetooth"),
    ("who's on my wifi", "network devices"), ("who is on my network", "network devices"),
    ("what's my IP", "local ip"), ("what is my ip address", "local ip"),
    ("send this to my phone", "send to phone"), ("send my clipboard to my phone", "send to phone"),
    ("print this", "print"), ("print report.pdf", "print"),
    ("cast YouTube to the TV", "cast"), ("cast lofi beats to the TV", "cast"), ("play despacito on my tv", "cast"),
    ("how fast is my internet", "speed test"), ("run a speed test", "speed test"),
    ("what wifi am i on", "wifi status"), ("how's my wifi signal", "wifi status"),
    ("scan for wifi", "wifi list"), ("what ports are open", "open ports"), ("list printers", "printers"), ("show my screens", "displays"),
    ("what's the battery of my earbuds", "bluetooth battery"),
])
def test_spoken_commands_are_recognised(said, name):
    found = match(said)

    assert found is not None and found.name == name


@pytest.mark.parametrize("said", ["what's my battery", "turn on wifi", "open youtube", "tell me a story", "connect the dots", "cast a spell", "print money", "what is the weather"])
def test_other_requests_are_left_alone(said):
    found = match(said)

    assert found is None or found.name not in {"wifi connect", "bluetooth", "cast", "print", "send to phone", "local ip", "hotspot", "network devices"}


def test_things_that_must_ask_first_never_get_a_fast_intent():
    for said in ("what's my public ip", "show the wifi password", "run uptime on my server", "forget the wifi cafe", "mount the nas"):
        found = match(said)

        assert found is None or found.name in {"local ip"} and "public" not in said


def runner(results):
    calls = []

    def run(tool, args):
        calls.append((tool, args))

        return results[tool]

    run.calls = calls

    return run


def test_wifi_connect_intent_passes_the_password_request_back():
    run = runner({"wifi.connect": {"needs": "password", "message": "What is the password for Cafe?"}})

    assert match("connect to wifi Cafe").run(run) == "What is the password for Cafe?" and run.calls == [("wifi.connect", {"ssid": "cafe"})]


def test_bluetooth_intents_call_audio_or_disconnect():
    run = runner({"bluetooth.audio": {"message": "Sound is now going to Buds."}, "bluetooth.disconnect": {"message": "Disconnected Buds."}})

    assert match("connect my earbuds").run(run) == "Sound is now going to Buds." and run.calls[-1] == ("bluetooth.audio", {"name": "earbuds"})
    assert match("disconnect my earbuds").run(run) == "Disconnected Buds."


def test_hotspot_intent_direction():
    run = runner({"wifi.hotspot": {"message": "ok"}})
    match("turn on hotspot").run(run)
    match("turn off the hotspot").run(run)
    match("start a hotspot").run(run)
    match("stop the hotspot").run(run)

    assert [c[1]["on"] for c in run.calls] == [True, False, True, False]


def test_local_ip_answer_points_to_public_ip_asking_first():
    run = runner({"net.status": {"main": "wlo1", "interfaces": [{"name": "wlo1", "ipv4": ["192.168.1.5/24"]}]}})
    said = match("what's my ip").run(run)

    assert "192.168.1.5" in said and "ask" in said and "public" in said


def test_cast_intent_finds_a_video_then_casts(monkeypatch):
    monkeypatch.setattr("riya.wake.intents.first_video", lambda q, get=None: "VIDEOID12345")
    run = runner({"cast.play": {"message": "Playing on Living Room TV."}})

    assert match("cast lofi beats to the tv").run(run) == "Playing on Living Room TV."
    assert run.calls[0] == ("cast.play", {"url": "https://www.youtube.com/watch?v=VIDEOID12345", "device": "tv"})
    assert "What should I play" in match("cast youtube to the tv").run(run)


def test_send_to_phone_uses_the_clipboard():
    run = runner({"share.send": {"message": "Sent it to your phone."}})

    assert match("send this to my phone").run(run) == "Sent it to your phone." and run.calls == [("share.send", {"what": "clipboard"})]


def test_print_this_without_a_file_asks_which(monkeypatch):
    monkeypatch.setattr("riya.connectivity.share.clipboard_text", lambda *a: "just words")
    run = runner({})

    assert "which file" in match("print this").run(run) and not run.calls


def test_print_this_prints_a_copied_file_path(monkeypatch, tmp_path):
    f = tmp_path / "a.pdf"
    f.write_bytes(b"%PDF")
    monkeypatch.setattr("riya.connectivity.share.clipboard_text", lambda *a: str(f))
    run = runner({"print.file": {"message": "Printing a.pdf."}})

    assert match("print this").run(run) == "Printing a.pdf." and run.calls == [("print.file", {"path": str(f)})]


def test_every_connectivity_tool_is_registered_in_the_agent_toolset():
    from riya.agent.toolset import build_tool_service

    names = {t.name for t in build_tool_service().list_tools()}
    wanted = {"wifi.scan", "wifi.status", "wifi.connect", "wifi.forget", "wifi.password", "wifi.hotspot", "wifi.speed_test", "bluetooth.scan", "bluetooth.pair", "bluetooth.connect",
              "bluetooth.disconnect", "bluetooth.trust", "bluetooth.remove", "bluetooth.battery", "bluetooth.audio", "net.status", "net.who", "net.ports", "net.public_ip", "vpn.list",
              "vpn.up", "vpn.down", "usb.recent", "usb.simulate", "display.list", "display.mirror", "display.extend", "display.restore", "cast.devices", "cast.play", "cast.stop",
              "share.send", "share.receive", "print.list", "print.file", "scan.list", "scan.page", "mount.share", "wol.wake", "ssh.hosts", "ssh.save", "ssh.run", "ssh.copy"}

    assert wanted <= names, wanted - names


def test_tool_runs_through_the_service_and_returns_data(tmp_path):
    from riya.connectivity.net import Network
    from riya.tools.builtin.connectivity import create_connectivity_tools

    tools = {t.name: t for t in create_connectivity_tools(network=Network(lambda *a, **k: "[]", which=lambda t: "/x", system="linux"))}

    assert tools["net.status"].handler()["online"] is False

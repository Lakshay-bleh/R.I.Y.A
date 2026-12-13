"""1.9 PHONE CONTROL: adb and KDE Connect are faked; no phone is needed."""

import pytest

from riya.connectivity.android import Android
from riya.connectivity.base import ConnError


class Fake:
    def __init__(self, answers=None):
        self.answers = answers or {}
        self.calls = []

    def __call__(self, cmd, timeout=20, input=None, check=True):
        self.calls.append(list(cmd))

        for prefix, out in self.answers.items():
            if " ".join(cmd).startswith(prefix):
                return out(cmd) if callable(out) else out

        return ""

    def ran(self, text):
        return any(text in " ".join(c) for c in self.calls)


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("RIYA_HOME", str(tmp_path / "riya"))
    (tmp_path / "riya").mkdir()


def phone(tmp_path, answers=None, kde=False, attached=True):
    base = {"adb devices": "List of devices attached\nPIXEL123\tdevice\n" if attached else "List of devices attached\n\n",
            "kdeconnect-cli -a": "abc123 Pixel\n" if kde else ""}
    base.update(answers or {})
    fake = Fake(base)
    tools = {"adb": "/usr/bin/adb", "kdeconnect-cli": "/usr/bin/kdeconnect-cli" if kde else None}

    return Android(fake, lambda t: tools.get(t), "linux", pictures=tmp_path / "pics", downloads=tmp_path / "dl", clock=lambda f: "20261213-120000"), fake


def test_no_phone_says_so_in_plain_words(tmp_path):
    a, _ = phone(tmp_path, attached=False)

    for call in (a.battery, a.status, a.notifications, a.ring):
        with pytest.raises(ConnError, match="Wireless debugging"):
            call()


def test_no_adb_at_all_says_to_install_it(tmp_path):
    a = Android(Fake(), lambda t: None, "linux")

    with pytest.raises(ConnError, match="adb is not installed"):
        a.battery()


def test_it_retries_the_last_wifi_address_before_giving_up(tmp_path):
    from riya.connectivity.android import save_config

    save_config(address="192.168.1.20:37215")
    seen = []

    def devices(cmd):
        return "List of devices attached\nPIXEL123\tdevice\n" if any("connect" in " ".join(c) for c in seen) else "List of devices attached\n"

    a, fake = phone(tmp_path, {"adb devices": devices, "adb connect": lambda c: seen.append(c) or "connected to 192.168.1.20:37215"})
    fake.calls = seen
    a.run = fake

    assert a.serial() == "PIXEL123" and fake.ran("adb connect 192.168.1.20:37215")


def test_connect_remembers_the_address_and_reports_the_phone(tmp_path):
    a, fake = phone(tmp_path, {"adb connect": "connected to 10.0.0.9:5555", "adb -s PIXEL123 shell getprop": "Pixel 8\n",
                               "adb -s PIXEL123 shell dumpsys battery": "  level: 64\n  status: 2\n"})
    out = a.connect("10.0.0.9")

    assert fake.ran("adb connect 10.0.0.9:5555") and "Pixel 8" in out["message"] and "64 percent, charging" in out["message"]


def test_connect_refuses_refusals_and_bad_addresses(tmp_path):
    a, _ = phone(tmp_path, {"adb connect": "failed to connect to '10.0.0.9:5555'"}, attached=False)

    with pytest.raises(ConnError, match="did not accept"):
        a.connect("10.0.0.9")

    with pytest.raises(ConnError, match="does not look like"):
        a.connect("10.0.0.9; rm -rf /")


def test_connect_finds_the_phone_on_the_network_when_no_address_is_given(tmp_path):
    a, fake = phone(tmp_path, {"adb mdns services": "List of discovered mdns services\nadb-XYZ\t_adb-tls-connect._tcp.\t192.168.1.7:41111\n",
                               "adb connect": "connected to 192.168.1.7:41111", "adb -s PIXEL123 shell dumpsys battery": "level: 50\n"}, attached=False)
    fake.answers["adb devices"] = lambda c: "List of devices attached\nPIXEL123\tdevice\n" if fake.ran("adb connect") else "List of devices attached\n"
    a.connect()

    assert fake.ran("adb connect 192.168.1.7:41111")


def test_pairing_needs_a_good_code(tmp_path):
    a, fake = phone(tmp_path, {"adb pair": "Successfully paired to 10.0.0.9:40000 [guid=x]"})

    assert "Paired" in a.pair("10.0.0.9:40000", "123456")["message"]

    with pytest.raises(ConnError):
        a.pair("10.0.0.9:40000", "12")


def test_battery_and_notifications(tmp_path):
    dump = """
  NotificationRecord(0x1: pkg=com.whatsapp user=UserHandle{0} id=1)
      extras={
        android.title=String (Mum)
        android.text=String (Dinner at eight?)
      }
  NotificationRecord(0x2: pkg=com.example.news user=UserHandle{0} id=2)
      extras={
        android.title=Breaking
        android.text=null
      }
"""
    a, _ = phone(tmp_path, {"adb -s PIXEL123 shell dumpsys battery": "  level: 20\n  status: 3\n", "adb -s PIXEL123 shell dumpsys notification": dump})

    assert a.battery()["message"] == "Your phone is at 20 percent."
    items = a.notifications()["notifications"]

    assert items[0] == {"app": "com.whatsapp", "title": "Mum", "text": "Dinner at eight?"} and items[1]["title"] == "Breaking"
    assert "Whatsapp: Mum" in a.notifications()["message"]


def test_open_app_by_name_package_or_search(tmp_path):
    a, fake = phone(tmp_path, {"adb -s PIXEL123 shell pm list packages": "package:com.foo.coolgame\npackage:com.x\n"})

    assert "Opened WhatsApp" in a.open_app("WhatsApp")["message"]
    assert fake.ran("monkey -p com.whatsapp")
    a.open_app("cool game")
    assert fake.ran("monkey -p com.foo.coolgame")

    with pytest.raises(ConnError, match="could not find an app"):
        a.open_app("nonexistent thing")


def test_an_app_that_is_not_installed_is_reported(tmp_path):
    a, _ = phone(tmp_path, {"adb -s PIXEL123 shell monkey": "** No activities found to run, monkey aborted."})

    with pytest.raises(ConnError, match="not installed"):
        a.open_app("whatsapp")


def test_urls_are_quoted_so_nothing_runs_on_the_phone(tmp_path):
    a, fake = phone(tmp_path)
    a.open_url("example.com/a?b=1&c=2")

    assert fake.ran("-d 'https://example.com/a?b=1&c=2'")

    with pytest.raises(ConnError):
        a.open_url("https://x.com/ ; reboot")


def test_media_volume_keys(tmp_path):
    a, fake = phone(tmp_path)
    a.media("play_pause")
    a.media("next")
    a.volume("up")
    a.volume("set", 50)
    a.key("home")

    for needle in ("keyevent 85", "keyevent 87", "keyevent 24", "--stream 3 --set 8", "keyevent 3"):
        assert fake.ran(needle)

    with pytest.raises(ConnError):
        a.media("explode")


def test_screenshot_is_saved_and_never_overwrites(tmp_path):
    a, fake = phone(tmp_path)
    first = a.screenshot()
    (tmp_path / "pics" / "phone-20261213-120000.png").write_text("x")
    second = a.screenshot()

    assert first["path"].endswith("phone-20261213-120000.png") and second["path"].endswith("(1).png")
    assert fake.ran("adb -s PIXEL123 pull /sdcard/riya-shot.png") and fake.ran("rm /sdcard/riya-shot.png")


def test_ring_prefers_kde_connect_else_says_it_is_best_effort(tmp_path):
    a, fake = phone(tmp_path, kde=True)

    assert a.ring()["via"] == "kdeconnect" and fake.ran("kdeconnect-cli -d abc123 --ring")
    b, fake2 = phone(tmp_path)
    out = b.ring()

    assert out["via"] == "adb" and "KDE Connect" in out["message"] and fake2.ran("alarm_alert")


def test_sms_is_sent_with_kde_connect_and_only_drafted_over_adb(tmp_path):
    a, fake = phone(tmp_path, kde=True)

    assert a.sms("+919999999999", "On my way")["sent"] is True and fake.ran("--send-sms On my way --destination +919999999999")
    b, fake2 = phone(tmp_path)
    out = b.sms("+919999999999", "hi; reboot")

    assert out["sent"] is False and "Tap send" in out["message"] and fake2.ran("sms_body 'hi; reboot'")

    with pytest.raises(ConnError):
        b.sms("12; reboot", "x")


def test_call_and_hangup(tmp_path):
    a, fake = phone(tmp_path)
    a.call("+91 98765 43210")
    a.hangup()

    assert fake.ran("android.intent.action.CALL -d 'tel:+91 98765 43210'") and fake.ran("keyevent 6")

    with pytest.raises(ConnError):
        a.call("*21#")


def test_files_list_pull_push(tmp_path):
    a, fake = phone(tmp_path, {"adb -s PIXEL123 shell ls": "total 8\ndrwxr-xr-x 2 u g 4096 2026-12-12 10:00 DCIM\n"})
    assert a.files("/sdcard")["entries"] == ["drwxr-xr-x 2 u g 4096 2026-12-12 10:00 DCIM"]
    out = a.pull("/sdcard/DCIM/a.jpg")

    assert out["path"] == str(tmp_path / "dl" / "a.jpg") and fake.ran("pull /sdcard/DCIM/a.jpg")
    source = tmp_path / "note.txt"
    source.write_text("hi")
    a.push(str(source))

    assert fake.ran(f"push {source} /sdcard/Download/")

    with pytest.raises(ConnError, match="cannot find"):
        a.push(str(tmp_path / "missing"))


def test_tools_are_registered_with_the_right_risk_and_ask_first():
    from riya.tools.builtin.android import create_android_tools

    tools = {t.name: t for t in create_android_tools()}

    assert {"phone.status", "phone.connect", "phone.ring", "phone.notifications", "phone.open_app", "phone.open_url", "phone.send_sms", "phone.call",
            "phone.media", "phone.volume", "phone.screenshot", "phone.files", "phone.pull", "phone.push", "phone.send_text"} <= set(tools)
    assert tools["phone.send_sms"].metadata.risk == "dangerous" and tools["phone.call"].metadata.risk == "dangerous"
    assert tools["phone.battery"].metadata.risk == "safe" and tools["phone.ring"].metadata.risk == "low"


def test_the_agent_registry_has_the_new_phone_tools_replacing_the_old_ones():
    from riya.agent.toolset import build_tool_service

    tools = {t.name: t for t in build_tool_service().list_tools()}

    assert {"phone.call", "phone.ring", "phone.notifications", "phone.tap"} <= set(tools)
    assert tools["phone.open_app"].input_schema["properties"]["name"]  # the new one (by app name), not the package-only old one


@pytest.mark.parametrize("said,name", [
    ("ring my phone", "phone ring"), ("find my phone", "phone ring"), ("where is my phone", "phone ring"),
    ("what's my phone battery", "phone battery"), ("how much battery does my phone have", "phone battery"),
    ("open WhatsApp on my phone", "phone open app"), ("open youtube.com on my phone", "phone open app"),
    ("pause the music on my phone", "phone media"), ("next song on my phone", "phone media"), ("phone volume up", "phone volume"),
    ("connect to my phone", "phone connect"), ("is my phone connected", "phone status"),
    ("what notifications do i have on my phone", "phone notifications"), ("take a screenshot of my phone", "phone screenshot"),
])
def test_spoken_phone_commands_are_recognised(said, name):
    from riya.wake.intents import match

    found = match(said)

    assert found is not None and found.name == name


def test_this_computers_own_requests_are_not_taken_for_the_phone_and_risky_ones_never_go_fast():
    from riya.wake.intents import match

    assert match("what's my battery").name == "battery" and match("open whatsapp").name == "open"

    for said in ("call mom on my phone", "text mom on my phone hello", "send a message to dad from my phone", "open whatsapp and call mom on my phone",
                 "delete the photos on my phone"):
        found = match(said)

        assert found is None or not found.name.startswith("phone")


def test_intents_use_the_tools_and_say_the_answer():
    from riya.wake.intents import match

    calls = []

    def run(tool, args):
        calls.append((tool, args))

        return {"message": f"{tool} ok"}

    assert match("open WhatsApp on my phone").run(run) == "phone.open_app ok" and calls[-1] == ("phone.open_app", {"name": "whatsapp"})
    assert match("open example.com on my phone").run(run) == "phone.open_url ok"
    assert match("ring my phone").run(run) == "phone.ring ok"

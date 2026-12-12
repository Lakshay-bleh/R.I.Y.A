import json
import threading
import time

import pytest

from riya.devices import auth
from riya.devices.client import DeviceClient, DeviceError
from riya.devices.phone import PhoneBridge, create_phone_tools
from riya.devices.registry import DeviceStore, Pairing
from riya.devices.server import DeviceServer, scan, serve_discovery
from riya.osctl.base import CmdResult, OSControlError, Unsupported


# -- signing ----------------------------------------------------------------------


def test_signature_round_trip_and_tampering():
    body = b'{"tool": "os.battery"}'
    hdrs = auth.headers("dev1", "s3cret", "POST", "/device/tool", body)
    verifier = auth.Verifier()

    assert verifier.check("s3cret", "POST", "/device/tool", body, hdrs) is None
    assert auth.Verifier().check("wrong", "POST", "/device/tool", body, hdrs) == "bad signature"
    assert auth.Verifier().check("s3cret", "POST", "/device/tool", b"{}", hdrs) == "bad signature"
    assert auth.Verifier().check("s3cret", "GET", "/device/tool", body, hdrs) == "bad signature"
    assert auth.Verifier().check("s3cret", "POST", "/device/other", body, hdrs) == "bad signature"
    assert auth.Verifier().check("s3cret", "POST", "/x", body, {}) == "missing or bad signature headers"


def test_replays_and_stale_requests_are_refused():
    body = b""
    hdrs = auth.headers("d", "k", "GET", "/device/info", body)
    verifier = auth.Verifier()

    assert verifier.check("k", "GET", "/device/info", body, hdrs) is None
    assert verifier.check("k", "GET", "/device/info", body, hdrs) == "replayed request"
    old = auth.headers("d", "k", "GET", "/device/info", body, now=time.time() - 600)
    assert "too old" in auth.Verifier().check("k", "GET", "/device/info", body, old)


# -- pairing codes --------------------------------------------------------------------


def test_pairing_code_is_single_use_expires_and_limits_guesses():
    clock = [1000.0]
    pairing = Pairing(lambda: clock[0])
    code = pairing.new_code()

    assert len(code) == 6 and code.isdigit()
    assert not pairing.redeem("000000" if code != "000000" else "111111")
    assert pairing.redeem(code) and not pairing.redeem(code)

    code = pairing.new_code()
    clock[0] += 301
    assert not pairing.redeem(code)

    pairing.new_code()
    for _ in range(5):
        pairing.redeem("bad")

    assert not pairing.redeem(pairing._code)  # too many wrong guesses burn the code


def test_store_identity_peers_and_secrets_in_the_vault(tmp_path):
    store = DeviceStore(tmp_path / "d.json")
    me = store.identity()

    assert me["id"] == store.identity()["id"] and me["os"]
    store.add_peer("p1", "laptop", "10.0.0.5", 9000, "shared-secret-1")

    assert store.find("laptop") == "p1" and store.find("p1") == "p1" and store.find("zzz") is None
    assert store.secret("p1") == "shared-secret-1" and "shared-secret-1" not in (tmp_path / "d.json").read_text()
    assert store.remove("p1") and store.secret("p1") is None and not store.remove("_me")


# -- two devices talking over real sockets ------------------------------------------------


class Node:
    def __init__(self, tmp_path, name):
        self.tmp = tmp_path / name
        self.tmp.mkdir()
        self.store = DeviceStore(self.tmp / "devices.json")
        self.store._file().write_text(json.dumps({"_me": {"id": name + "-id", "name": name, "os": "Linux"}}))
        self.ran, self.held, self.jobs = [], [], {}
        handlers = {
            "tool": self._tool, "tool_count": lambda: 5,
            "do": lambda goal, peer: self.jobs.setdefault("j1", goal) and "j1",
            "job": lambda jid: {"status": "done", "summary": f"did {self.jobs[jid]}"},
        }
        self.server = DeviceServer(handlers, self.store)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.client = DeviceClient(self.store)

    def _tool(self, name, args, peer):
        if name.startswith("danger"):
            self.held.append(name)

            return {"held": "abc123"}

        self.ran.append((name, args, peer))

        return {"value": f"ran {name}"}

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def nodes(tmp_path):
    a, b = Node(tmp_path, "alpha"), Node(tmp_path, "beta")
    yield a, b
    a.close()
    b.close()


def pair(a, b):
    code = b.server.pairing.new_code()

    return a.client.pair("127.0.0.1", b.server.port, code, a.server.port)


def test_pairing_is_mutual_and_secrets_match(nodes):
    a, b = nodes
    data = pair(a, b)

    assert data["name"] == "beta"
    assert a.store.find("beta") and b.store.find("alpha")
    assert a.store.secret(a.store.find("beta")) == b.store.secret(b.store.find("alpha"))


def test_wrong_or_reused_code_cannot_pair(nodes):
    a, b = nodes
    b.server.pairing.new_code()

    with pytest.raises(DeviceError, match="bad or expired"):
        a.client.pair("127.0.0.1", b.server.port, "123456")
    code = b.server.pairing.new_code()
    a.client.pair("127.0.0.1", b.server.port, code)
    with pytest.raises(DeviceError):
        a.client.pair("127.0.0.1", b.server.port, code)


def test_paired_devices_see_and_control_each_other(nodes):
    a, b = nodes
    pair(a, b)

    assert a.client.info("beta")["name"] == "beta" and a.client.info("beta")["tools"] == 5
    assert b.client.info("alpha")["name"] == "alpha"
    assert a.client.run_tool("beta", "os.battery", {"x": 1})["value"] == "ran os.battery"
    assert b.ran == [("os.battery", {"x": 1}, a.store.identity()["id"])]
    assert b.client.run_tool("alpha", "system.info")["value"] == "ran system.info" and a.ran
    assert a.client.run_goal("beta", "tidy up", poll=0.01)["summary"] == "did tidy up"


def test_dangerous_remote_requests_are_held_on_the_target(nodes):
    a, b = nodes
    pair(a, b)

    assert a.client.run_tool("beta", "danger.wipe") == {"held": "abc123"} and b.held == ["danger.wipe"]


def test_unpaired_unsigned_and_tampered_requests_are_refused(nodes):
    import requests

    a, b = nodes
    pair(a, b)
    url = f"http://127.0.0.1:{b.server.port}/device/tool"

    assert requests.post(url, json={"tool": "os.battery"}, timeout=5).status_code == 401
    bad = {**auth.headers(a.store.identity()["id"], "not-the-secret", "POST", "/device/tool", b"{}"), "Content-Type": "application/json"}
    assert requests.post(url, data=b"{}", headers=bad, timeout=5).status_code == 401
    stranger = auth.headers("stranger", "x", "GET", "/device/info", b"")
    assert requests.get(f"http://127.0.0.1:{b.server.port}/device/info", headers=stranger, timeout=5).status_code == 401
    assert b.ran == []


def test_a_replayed_signed_request_is_refused(nodes):
    import requests

    a, b = nodes
    pair(a, b)
    peer = a.store.find("beta")
    hdrs = auth.headers(a.store.identity()["id"], a.store.secret(peer), "GET", "/device/info", b"")
    url = f"http://127.0.0.1:{b.server.port}/device/info"

    assert requests.get(url, headers=hdrs, timeout=5).status_code == 200
    assert requests.get(url, headers=hdrs, timeout=5).status_code == 401


def test_unknown_peer_and_unreachable_peer_messages(nodes):
    a, b = nodes

    with pytest.raises(DeviceError, match="No paired device"):
        a.client.info("ghost")
    pair(a, b)
    b.close()
    with pytest.raises(DeviceError, match="not reachable"):
        a.client.info("beta")


def test_discovery_answers_on_loopback():
    # Let the OS pick the UDP port: a port free for TCP can sit in a reserved UDP range on Windows.
    responder = serve_discovery({"id": "x1", "name": "kitchen"}, 4242, listen_port=0, host="127.0.0.1")
    free = responder.getsockname()[1]

    try:
        found = scan(timeout=0.5, port=free, target="127.0.0.1")
    finally:
        responder.close()

    assert found == [{"riya": 1, "id": "x1", "name": "kitchen", "port": 4242, "host": "127.0.0.1"}]


# -- phone bridge ------------------------------------------------------------------------------


class Runner:
    def __init__(self, answers=None):
        self.answers, self.calls = answers or {}, []

    def __call__(self, cmd, timeout=30, input=None):
        self.calls.append(cmd)
        line = " ".join(cmd)

        for needle, out in self.answers.items():
            if needle in line:
                return CmdResult(0, out, "")

        return CmdResult(0, "", "")


def bridge(answers=None, tools=("kdeconnect-cli", "adb")):
    runner = Runner(answers)

    return PhoneBridge(runner, lambda n: n if n in tools else None), runner


def test_phone_devices_lists_kdeconnect_and_adb():
    b, _ = bridge({"-l": "- Pixel 8: abc123 (paired and reachable)\n- Old: zzz (paired)\n",
                   "adb devices": "List of devices attached\nR58M123\tdevice\nX\toffline\n"})
    devices = b.devices()

    assert {"via": "kdeconnect", "name": "Pixel 8", "id": "abc123", "reachable": True} in devices
    assert [d["reachable"] for d in devices if d["name"] == "Old"] == [False]
    assert {"via": "adb", "name": "R58M123", "id": "R58M123", "reachable": True} in devices and len(devices) == 3


def test_phone_commands_build_the_right_calls():
    b, runner = bridge({"dumpsys battery": "  AC powered: false\n  USB powered: true\n  level: 81\n"})
    b.ping("abc")
    b.share_text("abc", "hello")
    b.share_file("abc", "/tmp/a.txt")
    b.send_sms("abc", "+911234", "hi")
    b.tap(10, 20, "R58")
    b.type_text("open sesame", "R58")
    b.open_app("com.whatsapp")

    assert b.battery() == {"level": 81, "charging": True}
    assert ["kdeconnect-cli", "-d", "abc", "--ping"] in runner.calls
    assert ["kdeconnect-cli", "-d", "abc", "--send-sms", "hi", "--destination", "+911234"] in runner.calls
    assert ["adb", "-s", "R58", "shell", "input", "tap", "10", "20"] in runner.calls
    assert ["adb", "-s", "R58", "shell", "input", "text", "open%ssesame"] in runner.calls
    assert any(c[-2:] == ["android.intent.category.LAUNCHER", "1"] for c in runner.calls)


def test_phone_without_tools_explains_and_failures_surface():
    b, _ = bridge(tools=())

    with pytest.raises(Unsupported, match="KDE Connect"):
        b.devices()
    with pytest.raises(Unsupported, match="adb"):
        b.tap(1, 2)

    failing = PhoneBridge(lambda cmd, timeout=30, input=None: CmdResult(1, "", "no device"), lambda n: n)
    with pytest.raises(OSControlError, match="no device"):
        failing.ping("x")


def test_phone_tool_risks_gate_input_and_sms():
    tools = {t.name: t for t in create_phone_tools(bridge()[0])}

    assert tools["phone.devices"].metadata.risk == "safe"
    for name in ("phone.tap", "phone.type_text", "phone.send_sms"):
        assert tools[name].metadata.risk == "dangerous"
    assert "input:control" in tools["phone.tap"].metadata.capabilities


def test_cli_devices_list_and_unknown(capsys):
    from riya import cli_ext

    assert cli_ext.dispatch(["riya", "devices", "list"]) == 0
    assert "This device" in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "devices", "info", "ghost"]) == 1
    assert cli_ext.dispatch(["riya", "devices", "bogus"]) == 2
    assert cli_ext.dispatch(["riya", "devices", "add", "127.0.0.1", "--port", "1", "--code", "000000"]) == 1

import json
import os
import types

import pytest

from riya.connect import secrets
from riya.connect.manager import ConnectionManager
from riya.connect.services import (
    SENSITIVE_DOMAINS,
    _join,
    homeassistant_tools,
    list_serial_ports,
    mqtt_tools,
    rest_tools,
    serial_tools,
)
from riya.connect.store import ConnectionStore


class Resp:
    def __init__(self, payload=None, status=200, text=None):
        self.status_code = status
        self._payload = payload
        self.text = text if text is not None else json.dumps(payload)

    def json(self):
        return self._payload


class Http:
    def __init__(self, response=None):
        self.response = response or Resp({"ok": True})
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))

        return self.response

    def get(self, url, **kwargs):
        self.calls.append(("GET", url, kwargs))

        return self.response

    def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))

        return self.response


def by_name(tools):
    return {t.name.split(".")[-1]: t for t in tools}


# -- secrets -------------------------------------------------------------


@pytest.fixture
def no_keyring(monkeypatch):
    monkeypatch.setattr(secrets, "_keyring", lambda: None)


def test_secret_file_fallback_roundtrip(no_keyring):
    assert secrets.set_secret("conn.x", "s3cret") == "file"
    assert secrets.get_secret("conn.x") == "s3cret"
    assert secrets.delete_secret("conn.x") and secrets.get_secret("conn.x") is None


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_secret_file_is_owner_only(no_keyring):
    secrets.set_secret("a", "b")

    assert (secrets._enc_file().stat().st_mode & 0o777) == 0o600


def test_secret_uses_keyring_when_available(monkeypatch):
    saved = {}
    fake = types.SimpleNamespace(
        set_password=lambda s, n, v: saved.__setitem__((s, n), v),
        get_password=lambda s, n: saved.get((s, n)),
        delete_password=lambda s, n: saved.pop((s, n)),
    )
    monkeypatch.setattr(secrets, "_keyring", lambda: fake)

    assert secrets.set_secret("k", "v") == "keyring"
    assert secrets.get_secret("k") == "v"
    assert not secrets._enc_file().exists()


# -- store ------------------------------------------------------------------


def test_store_add_list_remove_and_keeps_secret_out_of_json(tmp_path, no_keyring):
    store = ConnectionStore(tmp_path / "c.json")

    store.add("api", "http", {"base_url": "https://x.test"}, secret="Bearer topsecret")

    assert "topsecret" not in (tmp_path / "c.json").read_text()
    assert store.secret("api") == "Bearer topsecret"
    assert store.get("api")["kind"] == "http"
    assert store.remove("api") and not store.remove("api")
    assert store.secret("api") is None


def test_store_validates_name_and_kind(tmp_path):
    store = ConnectionStore(tmp_path / "c.json")

    with pytest.raises(ValueError):
        store.add("bad name!", "http", {})
    with pytest.raises(ValueError):
        store.add("ok", "ftp", {})


# -- REST ---------------------------------------------------------------------


def test_rest_get_sends_auth_header_and_stays_on_base_url():
    http = Http(Resp(text="hello"))
    tools = by_name(rest_tools("svc", {"base_url": "https://api.test/v1", "auth_header": "X-Key"}, "abc", http))

    reply = tools["get"].execute(path="/things", query={"a": 1})

    method, url, kwargs = http.calls[0]
    assert (method, url) == ("GET", "https://api.test/v1/things")
    assert kwargs["headers"]["X-Key"] == "abc" and kwargs["params"] == {"a": 1}
    assert reply == {"status": 200, "body": "hello"}


@pytest.mark.parametrize("path", ["https://evil.test/x", "//evil.test/x", "../etc/passwd", "a/../../b"])
def test_rest_refuses_to_leave_the_base_url(path):
    with pytest.raises(ValueError):
        _join("https://api.test", path)


def test_rest_request_posts_json_and_rejects_bad_methods():
    http = Http()
    tools = by_name(rest_tools("svc", {"base_url": "https://api.test"}, None, http))

    tools["request"].execute(method="post", path="x", body={"n": 1})

    assert http.calls[0][0] == "POST" and http.calls[0][2]["json"] == {"n": 1}
    assert "Authorization" not in http.calls[0][2]["headers"]
    with pytest.raises(ValueError):
        tools["request"].execute(method="TRACE", path="x")


def test_rest_risks_read_is_low_write_is_dangerous():
    tools = by_name(rest_tools("svc", {"base_url": "https://api.test"}, None, Http()))

    assert tools["get"].metadata.risk == "low" and tools["request"].metadata.risk == "dangerous"


# -- Home Assistant ------------------------------------------------------------


def test_home_assistant_states_and_service_calls():
    http = Http(Resp([{"entity_id": "light.a", "state": "on", "attributes": {"friendly_name": "Lamp"}}]))
    tools = by_name(homeassistant_tools("home", {"base_url": "http://ha.local:8123/"}, "tok", http))

    assert tools["states"].execute() == [{"entity_id": "light.a", "state": "on", "name": "Lamp"}]
    assert http.calls[0][1] == "http://ha.local:8123/api/states"
    assert http.calls[0][2]["headers"] == {"Authorization": "Bearer tok"}

    http.response = Resp([{"x": 1}])
    tools["call_service"].execute(domain="light", service="turn_on", entity_id="light.a", data={"brightness": 9})
    method, url, kwargs = http.calls[-1]
    assert url == "http://ha.local:8123/api/services/light/turn_on"
    assert kwargs["json"] == {"brightness": 9, "entity_id": "light.a"}


def test_home_assistant_sensitive_domains_need_the_confirmed_tool():
    http = Http(Resp([]))
    tools = by_name(homeassistant_tools("home", {"base_url": "http://ha"}, "t", http))

    for domain in SENSITIVE_DOMAINS:
        with pytest.raises(ValueError, match="sensitive"):
            tools["call_service"].execute(domain=domain, service="x")

    assert http.calls == []
    tools["call_sensitive_service"].execute(domain="lock", service="unlock", entity_id="lock.front")
    assert http.calls[0][1].endswith("/api/services/lock/unlock")
    assert tools["call_sensitive_service"].metadata.risk == "dangerous"
    assert tools["call_service"].metadata.risk == "moderate"


def test_home_assistant_http_error_is_raised():
    tools = by_name(homeassistant_tools("home", {"base_url": "http://ha"}, "bad", Http(Resp(text="nope", status=401))))

    with pytest.raises(RuntimeError, match="401"):
        tools["states"].execute()


# -- MQTT -----------------------------------------------------------------------


class FakeMqtt:
    def __init__(self):
        self.published = []
        self.on_message = None
        self.subscribed = None
        self.connected = None
        self.auth = None

    def username_pw_set(self, user, password):
        self.auth = (user, password)

    def connect(self, host, port, keepalive):
        self.connected = (host, port)

    def loop_start(self):
        if self.subscribed:
            self.on_message(self, None, types.SimpleNamespace(payload=b"21.5"))

    def loop_stop(self):
        pass

    def disconnect(self):
        pass

    def subscribe(self, topic):
        self.subscribed = topic

    def publish(self, topic, payload, retain=False):
        self.published.append((topic, payload, retain))

        return types.SimpleNamespace(wait_for_publish=lambda t=None: True)


def test_mqtt_publish_and_read():
    client = FakeMqtt()
    tools = by_name(mqtt_tools("bus", {"host": "broker", "port": 1884, "username": "u"}, "pw", lambda: client))

    tools["publish"].execute(topic="home/light", payload="on", retain=True)

    assert client.published == [("home/light", "on", True)]
    assert client.connected == ("broker", 1884) and client.auth == ("u", "pw")
    assert tools["read"].execute(topic="home/temp", timeout=1) == "21.5"


def test_mqtt_without_paho_explains_how_to_install(monkeypatch):
    import builtins

    real = builtins.__import__

    def deny(name, *a, **k):
        if name.startswith("paho"):
            raise ImportError(name)

        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", deny)
    tools = by_name(mqtt_tools("bus", {"host": "h"}, None))

    with pytest.raises(RuntimeError, match="paho-mqtt"):
        tools["publish"].execute(topic="t", payload="p")


# -- serial -----------------------------------------------------------------------


class FakeSerial:
    opened = []

    class Serial:
        def __init__(self, port, baud, timeout=None):
            FakeSerial.opened.append((port, baud, timeout))
            self.written = b""

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def write(self, data):
            self.written = data

        def flush(self):
            pass

        def read(self, n):
            return b"OK\n"[:n]


def test_serial_send_and_read():
    tools = by_name(serial_tools("arduino", {"port": "COM3", "baud": 115200}, serial_module=FakeSerial))

    assert tools["send"].execute(data="LED ON", read_bytes=3) == {"sent": 6, "reply": "OK\n"}
    assert tools["read"].execute(read_bytes=2) == "OK"
    assert FakeSerial.opened[0][:2] == ("COM3", 115200)
    assert tools["send"].metadata.risk == "dangerous" and tools["read"].metadata.risk == "low"


def test_serial_without_pyserial_explains(monkeypatch):
    import builtins

    real = builtins.__import__
    monkeypatch.setattr(builtins, "__import__",
                        lambda n, *a, **k: (_ for _ in ()).throw(ImportError(n)) if n == "serial" else real(n, *a, **k))
    tools = by_name(serial_tools("x", {"port": "p"}))

    with pytest.raises(RuntimeError, match="pyserial"):
        tools["read"].execute()
    assert list_serial_ports() == []


# -- manager over mixed kinds ---------------------------------------------------------


def test_manager_builds_tools_for_every_kind_and_tests_them(tmp_path, no_keyring):
    store = ConnectionStore(tmp_path / "c.json")
    store.add("api", "http", {"base_url": "https://api.test", "auth_header": "Authorization"}, secret="Bearer x")
    store.add("ha", "homeassistant", {"base_url": "http://ha"}, secret="tok")
    store.add("bus", "mqtt", {"host": "h", "port": 1883})
    store.add("dev", "serial", {"port": "/dev/ttyUSB0", "baud": 9600})
    manager = ConnectionManager(store, http_session=Http(Resp([{"entity_id": "a", "state": "on"}])))

    names = {t.name for t in manager.tools()}

    assert {"rest.api.get", "ha.ha.states", "mqtt.bus.publish", "serial.dev.send"} <= names
    assert manager.test("ha") == (True, "Home Assistant answered (1 entities)")
    ok, message = manager.test("api")
    assert ok and "HTTP 200" in message
    assert manager.test("dev")[0]

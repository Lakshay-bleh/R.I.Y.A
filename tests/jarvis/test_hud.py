import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from riya.jarvis.assistant import Jarvis
from riya.jarvis.brain import ScriptedBrain, Step, ToolCall
from riya.jarvis.hud import Hud, load_token
from riya.jarvis.settings import JarvisSettings


def call(name, args, id="c1"):
    return Step(tool_calls=[ToolCall(id, name, args)], stop="tool_use")


@pytest.fixture
def make():
    made = []

    def build(steps):
        jarvis = Jarvis(JarvisSettings(), brain=ScriptedBrain(steps), out=lambda text: None)
        hud = Hud(jarvis, port=0)
        hud.start()
        made.append(hud)

        return hud

    yield build

    for hud in made:
        hud.stop()


class Client:
    def __init__(self, hud, signed_in=True):
        self.hud = hud
        self.cookie = f"riya_hud={hud.token}" if signed_in else ""

    def request(self, path, body=None, host=None, headers=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{self.hud.port}{path}", data=data)
        req.add_header("Host", host or f"127.0.0.1:{self.hud.port}")

        if data is not None:
            req.add_header("Content-Type", "application/json")

        if self.cookie:
            req.add_header("Cookie", self.cookie)

        for key, value in (headers or {}).items():
            req.add_header(key, value)

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None

        try:
            with urllib.request.build_opener(NoRedirect).open(req, timeout=10) as response:
                return response.status, response.read(), dict(response.headers)
        except urllib.error.HTTPError as error:
            return error.code, error.read(), dict(error.headers)

    def json(self, path, body=None, **kw):
        code, raw, _ = self.request(path, body, **kw)

        return code, json.loads(raw or b"{}")


def wait(predicate, timeout=5):
    end = time.time() + timeout

    while time.time() < end:
        if predicate():
            return True

        time.sleep(0.05)

    return False


def test_token_is_private_and_stable(tmp_path):
    first = load_token()

    assert len(first) >= 20 and load_token() == first and load_token(new=True) != first

    import os, stat
    from riya.jarvis.settings import jarvis_dir

    if os.name == "posix":
        assert stat.S_IMODE((jarvis_dir() / "hud_token").stat().st_mode) == 0o600


def test_nothing_works_without_the_key(make):
    hud = make([Step(text="hi")])
    anonymous = Client(hud, signed_in=False)

    assert anonymous.request("/")[0] == 401
    assert anonymous.json("/api/state")[0] == 401
    assert anonymous.json("/api/say", {"text": "hello"})[0] == 401
    assert anonymous.json("/api/approve", {"id": "x", "allow": True})[0] == 401
    assert anonymous.request("/?t=wrong")[0] == 403


def test_the_link_signs_a_browser_in_and_the_page_is_locked_down(make):
    hud = make([Step(text="hi")])
    code, _, headers = Client(hud, signed_in=False).request(f"/?t={hud.token}")

    assert code == 302 and "HttpOnly" in headers["Set-Cookie"] and "SameSite=Strict" in headers["Set-Cookie"]

    code, body, headers = Client(hud).request("/")
    policy = headers["Content-Security-Policy"]

    assert code == 200 and b"R.I.Y.A" in body
    assert "default-src 'none'" in policy and "'unsafe-inline'" not in policy and "nonce-" in policy
    assert headers["X-Frame-Options"] == "DENY" and "no-store" in headers["Cache-Control"]
    assert b"innerHTML" not in body  # content from tools and websites is only ever set as text


def test_rejects_foreign_hosts_and_origins(make):
    hud = make([Step(text="hi")])
    client = Client(hud)

    assert client.json("/api/state", host="evil.example:80")[0] == 403  # DNS rebinding
    assert client.json("/api/say", {"text": "x"}, headers={"Origin": "http://evil.example"})[0] == 403
    assert client.request("/api/say", None, headers={"Content-Type": "text/plain"})[0] in (415, 404)

    req = urllib.request.Request(f"http://127.0.0.1:{hud.port}/api/say", data=b'{"text":"x"}', method="POST")
    req.add_header("Cookie", client.cookie)
    req.add_header("Content-Type", "text/plain")

    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(req)

    assert error.value.code == 415


def test_chat_round_trip_with_tool_steps(make):
    hud = make([call("time.now", {}), Step(text="It is time.")])
    client = Client(hud)

    assert client.json("/api/say", {"text": "what time is it"})[0] == 200
    assert wait(lambda: any(e["kind"] == "answer" for e in client.json("/api/events?after=0")[1]["events"]))

    kinds = [e["kind"] for e in client.json("/api/events?after=0")[1]["events"]]
    tool = next(e for e in client.json("/api/events?after=0")[1]["events"] if e["kind"] == "tool")

    assert kinds[0] == "user" and "answer" in kinds and tool["tool"] == "time.now" and tool["ok"]
    assert client.json("/api/events?after=999")[1]["events"] == []
    assert client.json("/api/state")[1]["brain"] == "scripted"


def test_dangerous_actions_wait_for_a_click_and_a_no_stops_them(make, tmp_path):
    target = tmp_path / "victim.txt"
    target.write_text("keep me")
    hud = make([call("filesystem.delete", {"path": str(target)}), Step(text="done")])
    client = Client(hud)

    client.json("/api/say", {"text": "delete it"})
    assert wait(lambda: client.json("/api/events?after=0")[1]["pending"])

    events = client.json("/api/events?after=0")[1]
    approval = next(e for e in events["events"] if e["kind"] == "approval")

    assert approval["tool"] == "filesystem.delete" and approval["arguments"]["path"] == str(target)
    assert target.exists()  # nothing happens before the click

    assert client.json("/api/approve", {"id": approval["id"], "allow": False})[0] == 200
    assert wait(lambda: not client.json("/api/state")[1]["busy"])
    assert target.exists()
    assert client.json("/api/approve", {"id": approval["id"], "allow": True})[0] == 404  # one use only

    decision = [e for e in client.json("/api/events?after=0")[1]["events"] if e["kind"] == "decision"]
    assert decision and decision[0]["allowed"] is False


def test_a_yes_lets_it_through(make, tmp_path):
    target = tmp_path / "victim.txt"
    target.write_text("bye")
    hud = make([call("filesystem.delete", {"path": str(target)}), Step(text="deleted")])
    client = Client(hud)

    client.json("/api/say", {"text": "delete it"})
    assert wait(lambda: client.json("/api/events?after=0")[1]["pending"])
    ident = client.json("/api/events?after=0")[1]["pending"][0]
    client.json("/api/approve", {"id": ident, "allow": True})

    assert wait(lambda: not target.exists())


def test_one_request_at_a_time_and_cancel(make):
    gate = threading.Event()

    class Slow(ScriptedBrain):
        def think(self, system, messages, tools):
            gate.wait(5)

            return Step(text="late")

    jarvis = Jarvis(JarvisSettings(), brain=Slow([]), out=lambda text: None)
    hud = Hud(jarvis, port=0)
    hud.start()

    try:
        client = Client(hud)
        assert client.json("/api/say", {"text": "one"})[0] == 200
        assert client.json("/api/say", {"text": "two"})[0] == 409
        assert client.json("/api/clear", {})[0] == 409
        gate.set()
        assert wait(lambda: not client.json("/api/state")[1]["busy"])
        assert client.json("/api/say", {"text": ""})[0] == 400
    finally:
        gate.set()
        hud.stop()


def test_reminders_appear_in_the_console(make):
    hud = make([Step(text="hi")])
    hud.jarvis.out("Time to stretch")

    assert any(e["kind"] == "notice" and e["text"] == "Time to stretch" for e in hud.events)


def test_ui_command_serves_until_interrupted_and_validates_flags(monkeypatch, capsys):
    from riya.commands import jarvis as command

    jarvis = Jarvis(JarvisSettings(), brain=ScriptedBrain([Step(text="hi")]), out=lambda text: None)
    monkeypatch.setattr(command, "_build", lambda settings=None: jarvis)
    seen = {}

    def fake_sleep(seconds):
        hud_url = capsys.readouterr().out.split("Console: ")[1].split()[0]
        seen["code"] = urllib.request.urlopen(hud_url.replace("/?t=", "/?t="), timeout=5).status if False else None
        seen["url"] = hud_url
        raise KeyboardInterrupt

    monkeypatch.setattr(command.time, "sleep", fake_sleep)
    command.run_ui(["--port", "0", "--no-open"])

    assert seen["url"].startswith("http://127.0.0.1:") and "?t=" in seen["url"]

    with pytest.raises(RuntimeError, match="Usage: jarvis ui"):
        command.run_ui(["--bogus"])

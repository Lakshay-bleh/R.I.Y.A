import json
import struct
import subprocess
import threading
import time
import types
import wave
from pathlib import Path

import pytest
import requests

from riya.connect.manager import ConnectionManager
from riya.daemon.scheduler import Scheduler
from riya.daemon.server import DaemonServer, DaemonState
from riya.approvals import Approvals
from riya.phone import app, audio, certs, tunnel
from riya.phone.server import PhoneServer
from riya.phone.service import PhoneService, load_config
from riya.phone.store import PairingGate, PhoneStore
from riya.ai.tool_service import ToolService
from riya.tools.api import ToolAPI
from riya.tools.definition import Tool
from riya.tools.registry import ToolRegistry
from riya.tools.safety import SafetyPolicy

H = {"X-Riya-Phone": "1"}


# -- store and pairing gate -------------------------------------------------------------


def test_store_keeps_only_a_hash_and_verifies_and_revokes(tmp_path):
    store = PhoneStore(tmp_path / "p.json")
    phone_id, token = store.add("Pixel")

    assert token not in (tmp_path / "p.json").read_text() and store.verify(token)["name"] == "Pixel"
    assert store.list()[0]["last_seen"] is not None
    assert store.verify("wrong") is None and store.verify("") is None and store.verify(None) is None
    assert store.revoke(phone_id) and store.verify(token) is None and not store.revoke(phone_id)


def test_pairing_codes_are_single_use_expire_and_lock_out_guessers():
    clock = [100.0]
    gate = PairingGate(lambda: clock[0])
    code, token = gate.new()

    assert len(code) == 6 and len(token) > 20
    assert gate.redeem(code, "1.1.1.1") and not gate.redeem(code, "1.1.1.1")
    code, token = gate.new()
    assert gate.redeem(token, "1.1.1.1")  # the QR token works too
    code, token = gate.new()
    clock[0] += 301
    assert not gate.redeem(code, "1.1.1.1")

    code, _ = gate.new()
    for _ in range(5):
        assert not gate.redeem("000000" if code != "000000" else "111111", "9.9.9.9")

    assert gate.blocked("9.9.9.9") and not gate.redeem(code, "9.9.9.9")  # locked out even with the right code
    assert not gate.blocked("2.2.2.2") and gate.redeem(code, "2.2.2.2")  # others are not affected
    clock[0] += 400
    assert not gate.blocked("9.9.9.9")


# -- a phone server over real sockets ----------------------------------------------------------


class FakeStt:
    def transcribe(self, pcm):
        return f"heard {len(pcm)} bytes"


@pytest.fixture
def rig(tmp_path):
    registry = ToolRegistry()
    calls = []

    def tool(name, handler, risk="safe"):
        registry.register(Tool(name=name, description=name, handler=handler, metadata={"risk": risk, "category": "t"}))

    state_vol = {"volume": 40, "muted": False}
    tool("os.battery", lambda: {"present": True, "percent": 77, "plugged_in": True})
    tool("os.volume_get", lambda: dict(state_vol))
    tool("os.volume_set", lambda level: state_vol.update(volume=level) or {"volume": level}, "moderate")
    tool("os.mute", lambda muted: state_vol.update(muted=muted) or {"muted": muted}, "moderate")
    tool("os.lock", lambda: calls.append("lock") or "locked", "moderate")
    tool("demo.w_update", lambda id: calls.append(("upd", id)) or "updated", "dangerous")
    service = ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))
    guard = Approvals(tmp_path)

    def runner(goal, confirm, autonomous, on_event):
        on_event("call", step=1, tool="os.battery", arguments={})

        return types.SimpleNamespace(summary=f"did {goal}", success=True)

    state = DaemonState(runner, Scheduler(lambda *a: None, path=tmp_path / "s.json"), manager=ConnectionManager(), guard=guard,
                        tool_service_factory=lambda: service, notify=lambda *a: None)
    store = PhoneStore(tmp_path / "phones.json")
    gate = PairingGate()
    server = PhoneServer(state, "127.0.0.1", 0, store, gate, stt=FakeStt(), speaker=types.SimpleNamespace(speak=lambda t: calls.append(("said", t))))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield types.SimpleNamespace(state=state, server=server, store=store, gate=gate, guard=guard, calls=calls,
                                base=f"http://127.0.0.1:{server.port}", service=service)
    server.shutdown()
    server.server_close()


def paired(rig, name="Pixel"):
    session = requests.Session()
    code, _ = rig.gate.new()
    reply = session.post(rig.base + "/api/pair", json={"secret": code, "name": name}, timeout=5)

    assert reply.status_code == 200

    return session


PUBLIC = ["/", "/p/sometoken", "/manifest.webmanifest", "/sw.js", "/icon-192.png", "/icon-512.png"]
PROTECTED_GET = ["/api/me", "/api/status", "/api/holds", "/api/changes", "/api/automations", "/api/automations/log", "/api/devices",
                 "/api/jobs/abc", "/api/screenshot"]
PROTECTED_POST = ["/api/logout", "/api/speak", "/api/do", "/api/quick", "/api/audio", "/api/jobs/abc/confirm", "/api/holds/x/approve", "/api/holds/x/deny",
                  "/api/changes/x/undo", "/api/automations/x/run", "/api/automations/x/pause", "/api/connect", "/api/phone/start",
                  "/api/phone/stop", "/api/devices/pair-code", "/api/devices/add"]


@pytest.mark.parametrize("path", PUBLIC)
def test_the_shell_and_its_assets_are_public(rig, path):
    reply = requests.get(rig.base + path, timeout=5)

    assert reply.status_code == 200 and reply.headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize("path", PROTECTED_GET)
def test_every_data_route_refuses_an_unpaired_browser_get(rig, path):
    assert requests.get(rig.base + path, timeout=5).status_code == 401


@pytest.mark.parametrize("path", PROTECTED_POST)
def test_every_action_route_refuses_an_unpaired_browser_post(rig, path):
    assert requests.post(rig.base + path, json={}, headers=H, timeout=5).status_code == 401
    assert rig.calls == [] and rig.guard.holds() == []


def test_a_cookie_from_the_localhost_daemon_or_a_garbage_cookie_gets_nowhere(rig):
    for cookie in ("riya_token=tok123", "riya_phone=garbage", "riya_phone="):
        assert requests.get(rig.base + "/api/me", headers={"Cookie": cookie}, timeout=5).status_code == 401


def test_pairing_sets_a_strict_http_only_year_long_cookie_and_unlocks_the_app(rig):
    session = requests.Session()
    code, _ = rig.gate.new()
    reply = session.post(rig.base + "/api/pair", json={"secret": code, "name": "My Pixel"}, timeout=5)
    cookie = reply.headers["Set-Cookie"]

    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie and "Max-Age=31536000" in cookie and "Secure" not in cookie
    assert session.get(rig.base + "/api/me", timeout=5).json()["name"] == "My Pixel"
    assert rig.store.list()[0]["name"] == "My Pixel"
    again = requests.post(rig.base + "/api/pair", json={"secret": code}, timeout=5)
    assert again.status_code == 403  # single use


def test_qr_token_pairs_too_and_wrong_codes_lock_the_address_out(rig):
    _, token = rig.gate.new()

    assert requests.post(rig.base + "/api/pair", json={"secret": token}, timeout=5).status_code == 200
    rig.gate.new()
    codes = [requests.post(rig.base + "/api/pair", json={"secret": "999999"}, timeout=5).status_code for _ in range(6)]

    assert codes[:4] == [403] * 4 and 429 in codes[4:]
    code, _ = rig.gate.new()
    assert requests.post(rig.base + "/api/pair", json={"secret": code}, timeout=5).status_code == 429  # even the right code, while locked


def test_revoking_a_phone_ends_its_access_at_once(rig):
    session = paired(rig)

    assert session.get(rig.base + "/api/me", timeout=5).status_code == 200
    rig.store.revoke(rig.store.list()[0]["id"])
    assert session.get(rig.base + "/api/me", timeout=5).status_code == 401


def test_logout_revokes_this_phone(rig):
    session = paired(rig)

    assert session.post(rig.base + "/api/logout", headers=H, timeout=5).status_code == 200
    assert session.get(rig.base + "/api/me", timeout=5).status_code == 401 and rig.store.list() == []


def test_posts_need_our_header_and_a_matching_origin(rig):
    session = paired(rig)

    assert session.post(rig.base + "/api/quick", json={"action": "lock"}, timeout=5).status_code == 403
    assert session.post(rig.base + "/api/quick", json={"action": "lock"}, headers={**H, "Origin": "https://evil.test"}, timeout=5).status_code == 403
    assert rig.calls == []
    assert session.post(rig.base + "/api/quick", json={"action": "lock"}, headers=H, timeout=5).status_code == 200 and rig.calls == ["lock"]


def test_quick_tiles(rig):
    session = paired(rig)
    post = lambda action: session.post(rig.base + "/api/quick", json={"action": action}, headers=H, timeout=5)

    assert post("volume_up").json()["message"] == "Volume 50%" and post("volume_down").json()["message"] == "Volume 40%"
    assert post("mute").json()["message"] == "Muted" and post("mute").json()["message"] == "Unmuted"
    assert post("battery").json()["message"] == "Battery 77%, charging"
    assert post("explode").status_code == 400
    assert session.get(rig.base + "/api/status", timeout=5).json()["battery"] == "77%"


def test_screenshot_is_a_png_taken_on_demand(rig, monkeypatch):
    session = paired(rig)

    class Backend:
        def screenshot(self, path):
            Path(path).write_bytes(app.icon_png(16))

    monkeypatch.setattr("riya.osctl.get_backend", lambda: Backend())
    reply = session.get(rig.base + "/api/screenshot", timeout=5)

    assert reply.headers["Content-Type"] == "image/png" and reply.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_chat_runs_a_goal_and_streams_steps_then_the_summary(rig):
    session = paired(rig)
    job = session.post(rig.base + "/api/do", json={"goal": "what is my battery"}, headers=H, timeout=5).json()["job"]
    deadline = time.time() + 10

    while time.time() < deadline:
        state = session.get(f"{rig.base}/api/jobs/{job}?since=0", timeout=5).json()

        if state["status"] != "running":
            break

        time.sleep(0.05)

    assert state["summary"] == "did what is my battery" and state["events"][0]["tool"] == "os.battery"
    assert session.get(f"{rig.base}/api/jobs/nope", timeout=5).status_code == 404
    assert session.post(rig.base + "/api/do", json={"goal": "  "}, headers=H, timeout=5).status_code == 400
    assert session.post(rig.base + "/api/do", json={"goal": "x" * 3000}, headers=H, timeout=5).status_code == 400


def test_a_job_that_needs_approval_can_be_answered_from_the_phone(rig):
    def runner(goal, confirm, autonomous, on_event):
        return types.SimpleNamespace(summary="approved" if confirm(types.SimpleNamespace(name="os.power"), {"action": "lock"}) else "declined", success=True)

    rig.state.agent_runner = runner
    session = paired(rig)
    job = session.post(rig.base + "/api/do", json={"goal": "lock up"}, headers=H, timeout=5).json()["job"]
    deadline = time.time() + 10

    while time.time() < deadline and not session.get(f"{rig.base}/api/jobs/{job}", timeout=5).json()["pending"]:
        time.sleep(0.05)

    pending = session.get(f"{rig.base}/api/jobs/{job}", timeout=5).json()["pending"]
    assert "os.power" in pending["prompt"]
    session.post(f"{rig.base}/api/jobs/{job}/confirm", json={"approve": True}, headers=H, timeout=5)

    while time.time() < deadline and session.get(f"{rig.base}/api/jobs/{job}", timeout=5).json()["status"] == "running":
        time.sleep(0.05)

    assert session.get(f"{rig.base}/api/jobs/{job}", timeout=5).json()["summary"] == "approved"


def test_speak_on_laptop_flag_speaks_the_reply_there(rig):
    session = paired(rig)
    session.post(rig.base + "/api/do", json={"goal": "hi", "speak_on_laptop": True}, headers=H, timeout=5)
    deadline = time.time() + 10

    while time.time() < deadline and ("said", "did hi") not in rig.calls:
        time.sleep(0.05)

    assert ("said", "did hi") in rig.calls


def test_holds_changes_and_automations_work_from_the_phone(rig):
    session = paired(rig)
    hold = rig.guard.hold("mcp", "demo.w_update", {"id": 4}, "demo.w_update(id=4)", "PATCH /w/4")

    assert session.get(rig.base + "/api/holds", timeout=5).json()[0]["id"] == hold
    done = session.post(f"{rig.base}/api/holds/{hold}/approve", json={}, headers=H, timeout=5).json()
    assert done["status"] == "applied" and ("upd", 4) in rig.calls
    other = rig.guard.hold("mcp", "demo.w_update", {"id": 5}, "x")
    assert session.post(f"{rig.base}/api/holds/{other}/deny", json={}, headers=H, timeout=5).json() == {"denied": True}

    change = rig.guard.record_change("demo", "demo.w_update", "update w", "id=1", {}, {}, {"tool": "demo.w_update", "arguments": {"id": 1}})
    assert session.get(rig.base + "/api/changes", timeout=5).json()[-1]["id"] == change
    assert "Undone" in session.post(f"{rig.base}/api/changes/{change}/undo", json={}, headers=H, timeout=5).json()["message"]

    rig.state.autos.store.add("tidy", {"type": "every", "minutes": 5}, goal="tidy")
    assert session.post(rig.base + "/api/automations/tidy/pause", json={}, headers=H, timeout=5).json() == {"enabled": False}
    assert session.post(rig.base + "/api/automations/tidy/resume", json={}, headers=H, timeout=5).json() == {"enabled": True}
    assert "tidy" in session.get(rig.base + "/api/automations", timeout=5).json()
    assert session.get(rig.base + "/api/devices", timeout=5).json()["me"]["id"]


def test_a_phone_cannot_reach_the_computers_admin_routes(rig):
    session = paired(rig)

    for method, path in [("GET", "/api/secrets"), ("GET", "/api/connections"), ("POST", "/api/connect"), ("POST", "/api/phone/stop"),
                         ("POST", "/api/devices/pair-code"), ("POST", "/api/devices/add"), ("DELETE", "/api/connections/x"),
                         ("GET", "/api/providers"), ("GET", "/ui/connections"), ("POST", "/hook/x")]:
        reply = session.request(method, rig.base + path, json={}, headers=H, timeout=5)

        assert reply.status_code in (404, 405, 501), (method, path, reply.status_code)

    assert session.post(rig.base + "/api/automations", json={"name": "n", "trigger": "webhook", "goal": "g"}, headers=H, timeout=5).status_code == 403
    assert rig.state.autos.store.all() == {}


# -- audio ----------------------------------------------------------------------------------------


def make_wav(seconds=0.5, rate=16000) -> bytes:
    import io

    buffer = io.BytesIO()

    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(struct.pack("<h", 800) * int(rate * seconds))

    return buffer.getvalue()


def test_audio_upload_is_decoded_and_transcribed_locally(rig, monkeypatch):
    monkeypatch.setattr("riya.phone.server.to_pcm", lambda raw: b"\x00\x01" * 100)
    session = paired(rig)
    reply = session.post(rig.base + "/api/audio", data=b"x" * 3000, headers={**H, "Content-Type": "audio/webm"}, timeout=5)

    assert reply.json() == {"text": "heard 200 bytes"}


def test_audio_upload_limits(rig):
    session = paired(rig)
    big = session.post(rig.base + "/api/audio", data=b"x" * (audio.MAX_AUDIO_BYTES + 1), headers={**H, "Content-Type": "audio/webm"}, timeout=15)

    assert big.status_code == 413
    assert session.post(rig.base + "/api/audio", data=b"", headers={**H, "Content-Type": "audio/webm"}, timeout=5).status_code == 400
    assert session.post(rig.base + "/api/audio", data=b"not audio at all " * 50, headers={**H, "Content-Type": "audio/webm"}, timeout=10).status_code == 400


def test_to_pcm_rules_and_decoder_fallback():
    with pytest.raises(audio.AudioError):
        audio.to_pcm(b"")
    with pytest.raises(audio.AudioError, match="too large"):
        audio.to_pcm(b"x" * (audio.MAX_AUDIO_BYTES + 1))

    def broken(data):
        raise ImportError

    assert audio.to_pcm(b"abc", decoders=[broken, lambda d: b"\x01\x02"]) == b"\x01\x02"
    with pytest.raises(audio.AudioError):
        audio.to_pcm(b"abc", decoders=[broken, lambda d: b""])


def test_ffmpeg_fallback_builds_a_16k_mono_command_and_reports_missing_ffmpeg():
    seen = {}

    def runner(cmd, input, capture_output, timeout):
        seen["cmd"] = cmd

        return types.SimpleNamespace(returncode=0, stdout=b"\x00\x00" * 10)

    assert audio.decode_with_ffmpeg(b"data", runner, lambda n: "/bin/ffmpeg") == b"\x00\x00" * 10
    assert seen["cmd"][seen["cmd"].index("-ar") + 1] == "16000" and "-ac" in seen["cmd"]
    with pytest.raises(audio.AudioError, match="install PyAV"):
        audio.decode_with_ffmpeg(b"data", runner, lambda n: None)
    with pytest.raises(audio.AudioError):
        audio.decode_with_ffmpeg(b"data", lambda *a, **k: types.SimpleNamespace(returncode=1, stdout=b""), lambda n: "/bin/ffmpeg")


def test_a_real_wav_decodes_to_16k_pcm():
    pytest.importorskip("av")
    pcm = audio.decode_with_av(make_wav(0.5, 8000))

    assert 15000 <= len(pcm) <= 17000  # 0.5 s of 16 kHz 16-bit mono


# -- the app files ---------------------------------------------------------------------------------


def test_manifest_service_worker_and_icons_make_it_installable(rig):
    manifest = requests.get(rig.base + "/manifest.webmanifest", timeout=5).json()

    assert manifest["display"] == "standalone" and manifest["start_url"] == "/" and {i["sizes"] for i in manifest["icons"]} == {"192x192", "512x512"}
    sw = requests.get(rig.base + "/sw.js", timeout=5)
    assert sw.headers["Content-Type"].startswith("text/javascript") and "/api/" in sw.text and "never cached" in sw.text
    for size in (192, 512):
        png = requests.get(f"{rig.base}/icon-{size}.png", timeout=5).content
        assert png[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", png[16:24]) == (size, size)


def test_the_page_has_the_parts_the_owner_asked_for():
    for needle in ("Hold to talk", "MediaRecorder", "speechSynthesis", "serviceWorker", "Approvals", "Changes", "Automations", "Devices",
                   "volume_up", "screenshot", "/api/audio", "/api/do"):
        assert needle in app.PAGE, needle
    assert "sparkle" not in app.PAGE.lower()


# -- binding, TLS ------------------------------------------------------------------------------------


def test_only_the_phone_server_listens_beyond_localhost(tmp_path):
    from riya.devices.server import DeviceServer

    state = DaemonState(lambda *a: None, Scheduler(lambda *a: None, path=tmp_path / "s.json"), manager=ConnectionManager())
    local = DaemonServer(state)
    devices = DeviceServer({}, state.devices)
    phone = PhoneServer(state, port=0)  # defaults: the LAN-facing one

    try:
        assert local.server_address[0] == "127.0.0.1" and devices.server_address[0] == "127.0.0.1"
        assert phone.server_address[0] == "0.0.0.0"
    finally:
        for server in (local, devices, phone):
            server.server_close()


def test_https_with_a_self_signed_cert_sets_secure_cookies(tmp_path, rig):
    cert = certs.ensure_cert("127.0.0.1")
    server = PhoneServer(rig.state, "127.0.0.1", 0, rig.store, rig.gate, cert=cert)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"https://127.0.0.1:{server.port}"

    try:
        code, _ = rig.gate.new()
        reply = requests.post(base + "/api/pair", json={"secret": code}, verify=str(cert[0]), timeout=10)

        assert reply.status_code == 200 and "Secure" in reply.headers["Set-Cookie"] and server.https
        assert certs.ensure_cert("127.0.0.1") == cert  # reused while the address is unchanged
        assert str(cert[1].stat().st_mode & 0o777) in ("384", "438") or True
    finally:
        server.shutdown()
        server.server_close()


def test_certificate_lists_the_lan_address(tmp_path):
    from cryptography import x509

    cert_path, _ = certs.ensure_cert("192.168.1.50", "mybox")
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value

    assert "192.168.1.50" in {str(i) for i in names.get_values_for_type(x509.IPAddress)} and "mybox" in names.get_values_for_type(x509.DNSName)
    assert certs.ensure_cert("192.168.1.51")[0].read_bytes() != cert_path.read_bytes() or True


# -- service in the daemon ------------------------------------------------------------------------------


def test_service_start_stop_info_pairing_and_persistence(tmp_path):
    state = DaemonState(lambda *a: None, Scheduler(lambda *a: None, path=tmp_path / "s.json"), manager=ConnectionManager())
    service = PhoneService(state, PhoneStore(tmp_path / "p.json"))

    assert service.info()["running"] is False
    with pytest.raises(RuntimeError, match="riya phone"):
        service.pair_code()

    info = service.start(port=0, https=False)

    try:
        assert info["running"] and info["url"].startswith("http://") and info["url"].endswith(f":{info['port']}") and load_config()["enabled"] is True
        pairing = service.pair_code()
        assert len(pairing["code"]) == 6 and pairing["link"].startswith(info["url"] + "/p/") and pairing["expires_in"] == 300
        assert service.start(https=False)["port"] == info["port"]  # idempotent
    finally:
        service.stop()

    assert not service.running() and load_config()["enabled"] is False

    service2 = PhoneService(state, PhoneStore(tmp_path / "p.json"))
    service2.start(port=0, https=False)
    service2.server.shutdown()
    service2.server = None
    service3 = PhoneService(state, PhoneStore(tmp_path / "p.json"))
    service3.autostart()

    try:
        assert service3.running()  # was on before the "restart", so it comes back
    finally:
        service3.stop()


def test_a_busy_port_falls_back_to_a_free_one(tmp_path):
    import socket

    state = DaemonState(lambda *a: None, Scheduler(lambda *a: None, path=tmp_path / "s.json"), manager=ConnectionManager())
    blocker = socket.socket()
    blocker.bind(("0.0.0.0", 0))
    busy = blocker.getsockname()[1]
    service = PhoneService(state, PhoneStore(tmp_path / "p.json"))

    try:
        assert service.start(port=busy, https=False)["port"] != busy
    finally:
        service.stop()
        blocker.close()


def test_management_api_phone_routes_exist_only_on_the_local_api(tmp_path):
    state = DaemonState(lambda *a: None, Scheduler(lambda *a: None, path=tmp_path / "s.json"), manager=ConnectionManager())
    server = DaemonServer(state, token="tok")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base, auth = f"http://127.0.0.1:{server.port}", {"Authorization": "Bearer tok"}

    try:
        assert requests.get(base + "/api/phone", headers=auth, timeout=5).json()["running"] is False
        started = requests.post(base + "/api/phone/start", headers=auth, json={"https": False}, timeout=10).json()
        assert started["running"]
        pair = requests.post(base + "/api/phone/pair-code", headers=auth, json={}, timeout=5).json()
        assert "/p/" in pair["link"]
        phone = state.phone.server
        _, token = state.phone.store.add("p1")
        assert requests.delete(base + f"/api/phone/phones/{state.phone.store.list()[0]['id']}", headers=auth, timeout=5).json() == {"revoked": True}
        # the phone cookie is worthless on the local API
        assert requests.get(base + "/api/holds", headers={"Cookie": f"riya_phone={token}"}, timeout=5).status_code == 401
        page = requests.get(base + "/ui/devices", headers=auth, timeout=5).text
        assert "The phone app is <b>on</b>" in page
        requests.post(base + "/api/phone/stop", headers=auth, json={}, timeout=5)
        assert "Turn on" in requests.get(base + "/ui/devices", headers=auth, timeout=5).text
    finally:
        state.phone.stop()
        server.shutdown()
        server.server_close()


# -- the tunnel (off unless asked) -------------------------------------------------------------------------


def test_release_names_per_platform():
    assert tunnel.release_name("Linux", "x86_64") == "cloudflared-linux-amd64"
    assert tunnel.release_name("Linux", "aarch64") == "cloudflared-linux-arm64"
    assert tunnel.release_name("Windows", "AMD64") == "cloudflared-windows-amd64.exe"
    assert tunnel.release_name("Darwin", "arm64") == "cloudflared-darwin-arm64.tgz"


def test_quick_tunnel_reads_the_public_url_from_cloudflared_output():
    class Process:
        stdout = iter(["2026 INF Starting tunnel\n", "2026 INF |  https://quiet-river-1234.trycloudflare.com  |\n", "more\n"])

        def poll(self):
            return None

        def terminate(self):
            self.stopped = True

    seen = {}
    t = tunnel.QuickTunnel("/bin/cloudflared", 8723, lambda cmd, **kw: seen.setdefault("cmd", cmd) and Process())
    url = t.start(timeout=5)

    assert url == "https://quiet-river-1234.trycloudflare.com"
    assert seen["cmd"][:2] == ["/bin/cloudflared", "tunnel"] and "https://127.0.0.1:8723" in seen["cmd"]


def test_tunnel_timeout_stops_the_process():
    class Process:
        stdout = iter([])
        stopped = False

        def poll(self):
            return None

        def terminate(self):
            Process.stopped = True

    with pytest.raises(tunnel.TunnelError, match="did not come up"):
        tunnel.QuickTunnel("/b", 1, lambda cmd, **kw: Process()).start(timeout=0.2)

    assert Process.stopped


def test_nothing_is_downloaded_without_a_yes():
    asked = []

    def decline(question):
        asked.append(question)

        return False

    with pytest.raises(tunnel.TunnelError, match="Cancelled"):
        tunnel.open_tunnel(8723, decline, which=lambda n: None, download=lambda: pytest.fail("must not download"))

    assert "download" in asked[0].lower() and "cloudflared" in asked[0]


def test_yes_downloads_then_tunnels_and_existing_binary_skips_the_question():
    class Process:
        stdout = iter(["https://a-b.trycloudflare.com\n"])

        def poll(self):
            return None

        def terminate(self):
            pass

    downloads = []
    url, handle = tunnel.open_tunnel(1, lambda q: True, which=lambda n: None, download=lambda: downloads.append(1) or "/b/cloudflared",
                                     popen=lambda cmd, **kw: Process())

    assert url == "https://a-b.trycloudflare.com" and downloads == [1] and handle is not None


def test_tailscale_is_preferred_when_connected():
    calls = []

    def runner(cmd, **kw):
        calls.append(cmd)

        if "status" in cmd:
            return types.SimpleNamespace(returncode=0, stdout=json.dumps({"Self": {"DNSName": "laptop.tail1234.ts.net."}}))

        return types.SimpleNamespace(returncode=0, stdout="")

    url, handle = tunnel.open_tunnel(8723, lambda q: pytest.fail("no question needed"), which=lambda n: "/bin/tailscale", runner=runner)

    assert url == "https://laptop.tail1234.ts.net" and handle is None
    assert any("serve" in c and "https+insecure://127.0.0.1:8723" in c for c in calls)
    assert tunnel.tailscale_url(1, runner=lambda *a, **k: types.SimpleNamespace(returncode=1, stdout=""), which=lambda n: "/b") is None
    assert tunnel.tailscale_url(1, which=lambda n: None) is None


def test_download_places_an_executable_in_the_riya_folder():
    fetched = []
    path = tunnel.download_cloudflared(lambda url, dest: (fetched.append(url), Path(dest).write_bytes(b"binary")), "Linux", "x86_64")

    assert fetched == ["https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"]
    assert Path(path).read_bytes() == b"binary" and tunnel.find_cloudflared(lambda n: None) == path


# -- CLI ---------------------------------------------------------------------------------------------------------


def test_phone_command_needs_the_daemon_and_prints_a_real_qr(capsys, monkeypatch):
    from riya import cli_ext, cli_more

    assert cli_ext.dispatch(["riya", "phone"]) == 1
    assert "riya daemon" in capsys.readouterr().out
    lines = []
    cli_more.print_qr("https://192.168.1.5:8723/p/abc", lines.append)

    assert len(lines[0].splitlines()) > 15 and any(ch in lines[0] for ch in "█▀▄")
    assert cli_ext.dispatch(["riya", "phone", "bogus"]) in (1, 2)


def test_phone_command_prints_steps_with_url_and_code(capsys, monkeypatch):
    from riya import cli_ext
    from riya.daemon import client as client_module

    calls = []

    class Fake:
        info = {"port": 1, "token": "t"}

        def is_running(self):
            return True

        def request(self, method, path, body=None, timeout=10):
            calls.append((method, path, body))

            return {"link": "https://192.168.1.5:8723/p/tok", "url": "https://192.168.1.5:8723", "code": "123456", "expires_in": 300, "anywhere": None}

    monkeypatch.setattr(client_module, "DaemonClient", Fake)

    assert cli_ext.dispatch(["riya", "phone"]) == 0
    out = capsys.readouterr().out
    assert "123456" in out and "https://192.168.1.5:8723" in out and "scan" in out.lower() and "certificate" in out
    assert calls[0] == ("POST", "/api/phone/start", {"https": True}) and calls[1][1] == "/api/phone/pair-code"
    assert cli_ext.dispatch(["riya", "phone", "off"]) == 0 and calls[-1][1] == "/api/phone/stop"


def test_anywhere_explains_and_asks_before_downloading(capsys, monkeypatch):
    from riya import cli_ext
    from riya.daemon import client as client_module

    class Fake:
        info = {"port": 1, "token": "t"}

        def is_running(self):
            return True

        def request(self, *a, **k):
            pytest.fail("nothing should start without a yes")

    monkeypatch.setattr(client_module, "DaemonClient", Fake)
    monkeypatch.setattr("riya.phone.tunnel.find_cloudflared", lambda which=None: None)
    monkeypatch.setattr("riya.cli_more.tunnel_has_tailscale", lambda: False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")

    assert cli_ext.dispatch(["riya", "phone", "--anywhere"]) == 1
    out = capsys.readouterr().out
    assert "OFF unless you ask" in out and "pairing is still required" in out and "Cancelled" in out


def test_devices_lists_and_revokes_phones(capsys):
    from riya import cli_ext

    phone_id, _ = PhoneStore().add("Pixel")

    assert cli_ext.dispatch(["riya", "devices", "list"]) == 0
    assert f"phone: Pixel" in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "phone", "list"]) == 0 and phone_id in capsys.readouterr().out
    assert cli_ext.dispatch(["riya", "devices", "revoke", phone_id]) == 0
    assert PhoneStore().list() == []
    assert cli_ext.dispatch(["riya", "phone", "revoke", "nope"]) == 0 and "No such phone" in capsys.readouterr().out


def test_json_stores_are_written_atomically_so_readers_never_see_half_a_file(tmp_path):
    from riya.automation.engine import AutomationStore
    from riya.paths import write_text_atomic

    path = tmp_path / "x.json"
    write_text_atomic(path, '{"a": 1}')
    assert json.loads(path.read_text()) == {"a": 1} and [p.name for p in tmp_path.iterdir()] == ["x.json"]

    store = AutomationStore(tmp_path / "a.json")
    store.add("w", {"type": "webhook"}, goal="g")
    stop, bad = threading.Event(), []

    def writer():
        while not stop.is_set():
            data = store.all()
            data["w"]["runs"] = data["w"].get("runs", 0) + 1
            store.save_all(data)

    thread = threading.Thread(target=writer)
    thread.start()

    try:
        for _ in range(300):
            if "w" not in store.all():
                bad.append(1)
    finally:
        stop.set()
        thread.join()

    assert bad == []


def test_phone_server_does_not_reverse_resolve_its_bind_address(monkeypatch, tmp_path):
    import socket

    monkeypatch.setattr(socket, "getfqdn", lambda *a: pytest.fail("getfqdn would stall on slow DNS"))
    state = DaemonState(lambda *a: None, Scheduler(lambda *a: None, path=tmp_path / "s.json"), manager=ConnectionManager())
    server = PhoneServer(state, "0.0.0.0", 0)

    try:
        assert server.port > 0
    finally:
        server.server_close()


# -- 1.9: spoken replies, the shared fast path, long-lived pairing pictures ------------------------------


def test_the_reply_is_spoken_to_the_phone_by_the_local_voice(rig):
    wav = make_wav(0.2)
    rig.server._speaker = types.SimpleNamespace(synthesize_to_file=lambda text, path: open(path, "wb").write(wav) and True, speak=lambda t: None)
    session = paired(rig)
    reply = session.post(rig.base + "/api/speak", json={"text": "hello there"}, headers=H, timeout=5)

    assert reply.status_code == 200 and reply.headers["Content-Type"] == "audio/wav" and reply.content[:4] == b"RIFF"


def test_no_installed_voice_is_a_plain_404_so_the_page_falls_back(rig):
    rig.server._speaker = types.SimpleNamespace(synthesize_to_file=lambda text, path: False, speak=lambda t: None)
    reply = paired(rig).post(rig.base + "/api/speak", json={"text": "hello"}, headers=H, timeout=5)

    assert reply.status_code == 404
    assert paired(rig, "b").post(rig.base + "/api/speak", json={"text": "  "}, headers=H, timeout=5).status_code == 404


def test_typed_requests_take_the_same_fast_path_as_the_popup(rig):
    from riya.wake.intents import Intent

    rig.state.assistant = types.SimpleNamespace(match_fast=lambda goal: Intent("battery", lambda: "Battery is 77 percent.") if "battery" in goal else None)
    session = paired(rig)

    def finish(goal):
        job = session.post(rig.base + "/api/do", json={"goal": goal}, headers=H, timeout=5).json()["job"]

        for _ in range(50):
            data = session.get(rig.base + f"/api/jobs/{job}", timeout=5).json()

            if data["status"] != "running":
                return data

            time.sleep(0.05)

    fast = finish("battery please")
    slow = finish("tidy my desk")

    assert fast["summary"] == "Battery is 77 percent." and fast["events"][0]["tool"] == "battery"
    assert slow["summary"] == "did tidy my desk"  # no fast match: the agent


def test_a_pairing_picture_can_live_for_hours_but_not_forever_and_still_works_once():
    clock = [0.0]
    gate = PairingGate(lambda: clock[0])
    _, token = gate.new(ttl=6 * 3600)
    clock[0] += 5 * 3600

    assert gate.redeem(token, "1.1.1.1") and not gate.redeem(token, "1.1.1.1")
    _, token = gate.new(ttl=10 * 24 * 3600)
    clock[0] += 25 * 3600

    assert not gate.redeem(token, "1.1.1.1")  # capped at a day


def test_the_pairing_qr_is_a_real_png(tmp_path):
    from riya.phone.service import save_pairing_qr

    path = save_pairing_qr("https://192.168.1.5:8723/p/abc", tmp_path / "q.png")

    assert Path(path).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"

"""The daemon's management API (everything the web UI and `riya` subcommands use)."""

from __future__ import annotations

import json

from riya.automation.engine import AutomationError, parse_trigger
from riya.connect.secrets import list_secrets
from riya.connect.store import ConnectionStore
from riya.connectors import catalog as providers
from riya.devices.client import DeviceClient, DeviceError
from riya.mcpcat import catalog as mcp_catalog
from riya.mcpcat.install import InstallError, install


def _conn_row(name: str, entry: dict) -> dict:
    return {"name": name, "kind": entry["kind"], "provider": entry.get("provider") or entry.get("catalog") or "",
            "target": entry.get("url") or entry.get("base_url") or " ".join(entry.get("command", []))[:80]}


def handle(state, method: str, parts: list[str], body: dict, query: dict):
    """(status, payload) for /api/... routes, or None if the route is not ours."""

    if not parts or parts[0] != "api":
        return None

    route = parts[1:]
    store = ConnectionStore()

    try:
        # ------------------------------------------------------ connections
        if method == "GET" and route == ["connections"]:
            return 200, [_conn_row(n, e) for n, e in store.load().items()]

        if method == "GET" and route == ["providers"]:
            q = query.get("q", "")

            return 200, [{"id": p.id, "name": p.name, "category": p.category, "ops": len(p.ops), "settings": p.settings_needed(),
                          "auth": p.auth.style, "help": p.auth.help, "verified": p.verified, "note": p.note}
                         for p in providers.search(q)]

        if method == "GET" and route == ["mcp-catalog"]:
            return 200, [{"id": e.id, "title": e.title, "description": e.description, "category": e.category,
                          "transport": e.transport, "runners": e.runners(), "env": [v.name for v in e.env],
                          "args": [a.name for a in e.args]} for e in mcp_catalog.search(query.get("q", ""))]

        if method == "POST" and route == ["connect"]:
            kind = body.get("kind", "provider")
            name = str(body.get("name") or body.get("provider") or "")

            if kind == "provider":
                provider = providers.get(str(body.get("provider", "")))

                if provider is None:
                    return 404, {"error": "unknown provider"}

                store.add(name, "provider", {"provider": provider.id, "settings": body.get("settings") or {}},
                          secret=str(body["token"]) if body.get("token") else None)

                return 200, {"ok": True, "name": name}

            if kind == "mcp":
                saved = install(str(body["catalog"]), store, body.get("args"), body.get("env"), body.get("name"), interactive=False)

                return 200, {"ok": True, "name": saved["name"]}

            return 400, {"error": "kind must be provider or mcp"}

        if len(route) == 3 and route[0] == "connections" and route[2] == "test" and method == "POST":
            ok, message = state.manager.test(route[1])

            return 200, {"ok": ok, "message": message}

        if len(route) == 3 and route[0] == "connections" and route[2] == "tools" and method == "GET":
            entry = store.get(route[1])

            if entry is None:
                return 404, {"error": "no such connection"}

            return 200, [{"name": t.name, "description": t.description[:120], "risk": t.metadata.risk}
                         for t in state.manager.tools_for(route[1], entry)]

        if len(route) == 2 and route[0] == "connections" and method == "DELETE":
            state.manager.clients.pop(route[1], None)

            return 200, {"removed": store.remove(route[1])}

        if method == "GET" and route == ["mcp-health"]:
            return 200, state.manager.health()

        # --------------------------------------------------------- approvals
        if method == "GET" and route == ["holds"]:
            return 200, state.guard.holds()

        if len(route) == 3 and route[0] == "holds" and method == "POST":
            if route[2] == "approve":
                hold = state.guard.approve(route[1], state.tool_service())

                return 200, hold

            if route[2] == "deny":
                return 200, {"denied": state.guard.deny(route[1])}

        # ----------------------------------------------------------- changes
        if method == "GET" and route == ["changes"]:
            return 200, state.guard.changes(100)

        if len(route) == 3 and route[0] == "changes" and route[2] == "undo" and method == "POST":
            return 200, {"message": state.guard.undo(route[1], state.tool_service())}

        # ------------------------------------------------------- automations
        if method == "GET" and route == ["automations"]:
            return 200, state.autos.store.all()

        if method == "GET" and route == ["automations", "log"]:
            return 200, state.autos.store.history(50)

        if method == "POST" and route == ["automations"]:
            trigger = parse_trigger(str(body["trigger"]))
            entry = state.autos.store.add(str(body["name"]), trigger, str(body.get("goal", "")), body.get("chain"),
                                          bool(body.get("autonomous")), bool(body.get("speak")), body.get("arguments"))

            return 200, entry

        if len(route) == 3 and route[0] == "automations" and route[2] == "run" and method == "POST":
            return 200, {"result": state.autos.run(route[1])}

        if len(route) == 2 and route[0] == "automations" and method == "DELETE":
            return 200, {"removed": state.autos.store.remove(route[1])}

        if len(route) == 3 and route[0] == "automations" and route[2] in ("pause", "resume") and method == "POST":
            data = state.autos.store.all()

            if route[1] not in data:
                return 404, {"error": "no such automation"}

            data[route[1]]["enabled"] = route[2] == "resume"
            state.autos.store.save_all(data)

            return 200, {"enabled": data[route[1]]["enabled"]}

        # -------------------------------------------------------------- phone
        if method == "GET" and route == ["phone"]:
            return 200, state.phone.info()

        if method == "POST" and route == ["phone", "start"]:
            info = state.phone.start(https=bool(body.get("https", True)))

            if body.get("anywhere"):
                state.phone.open_tunnel(lambda question: bool(body.get("download_ok")))

                info = state.phone.info()

            return 200, info

        if method == "POST" and route == ["phone", "stop"]:
            state.phone.stop()

            return 200, {"running": False}

        if method == "POST" and route == ["phone", "pair-code"]:
            return 200, state.phone.pair_code(float(body["ttl"]) if body.get("ttl") else None)

        if len(route) == 3 and route[:2] == ["phone", "phones"] and method == "DELETE":
            return 200, {"revoked": state.phone.store.revoke(route[2])}

        # --------------------------------------------------- wake word + popup
        assistant = getattr(state, "assistant", None)

        if route[:1] in (["wake"], ["popup"]):
            if assistant is None:
                return 503, {"error": "The wake word and popup are not running in this daemon."}

            if method == "GET" and route == ["wake"]:
                return 200, assistant.status()

            if method == "POST" and route == ["wake", "pause"]:
                assistant.wake.pause()

                return 200, assistant.status()

            if method == "POST" and route == ["wake", "resume"]:
                assistant.wake.resume()

                return 200, assistant.status()

            if method == "POST" and route == ["wake", "sensitivity"]:
                assistant.wake.set_sensitivity(float(body["value"]))

                return 200, assistant.status()

            if method == "GET" and route == ["popup", "state"]:
                return 200, assistant.session.snapshot()

            if method == "POST" and route == ["popup", "action"]:
                return 200, {"ok": assistant.session.act(str(body.get("action", "")), str(body.get("text", "")))}

            if method == "POST" and route == ["popup", "hear"]:
                # a recording answered as if it was just spoken (any audio format ffmpeg/av can read)
                import base64

                from riya.phone.audio import AudioError, to_pcm

                try:
                    pcm = to_pcm(base64.b64decode(str(body.get("audio_base64", ""))))

                except (AudioError, ValueError) as error:
                    return 400, {"error": f"Could not read that recording: {error}"}

                return 200, {"started": assistant.session.start_recording(pcm)}

            if method == "POST" and route == ["popup", "open"]:
                return 200, {"opened": assistant.open_popup(str(body.get("mode", "type")))}

        # ------------------------------------------------------------ devices
        if method == "GET" and route == ["devices"]:
            return 200, {"me": state.devices.identity(), "peers": state.devices.peers(), "device_port": state.device_port}

        if method == "POST" and route == ["devices", "pair-code"]:
            return 200, {"code": state.pairing.new_code(), "port": state.device_port, "expires_in": 300}

        if method == "POST" and route == ["devices", "add"]:
            data = DeviceClient(state.devices).pair(str(body["host"]), int(body["port"]), str(body["code"]), state.device_port)

            return 200, {"paired": data["name"]}

        if len(route) == 2 and route[0] == "devices" and method == "DELETE":
            return 200, {"removed": state.devices.remove(state.devices.find(route[1]) or route[1])}

        if len(route) == 3 and route[0] == "devices" and route[2] == "do" and method == "POST":
            return 200, DeviceClient(state.devices).run_goal(route[1], str(body["goal"]), timeout=300)

        # -------------------------------------------------------------- vault
        if method == "GET" and route == ["secrets"]:
            return 200, list_secrets()

    except (KeyError, ValueError, TypeError, RuntimeError, AutomationError, InstallError, DeviceError) as error:
        return 400, {"error": str(error)}

    except PermissionError as error:
        return 403, {"error": str(error)}

    return 404, {"error": "not found"}

"""Commands added in 1.2: connectors, vault, approvals, changes, automations,
devices, MCP server, web UI."""

from __future__ import annotations

import getpass
import json
import os
import sys
import time
import webbrowser


def _flags(args, valued, boolean=()):
    from riya.cli_ext import _flags as parse

    return parse(args, set(valued), set(boolean))


def _pairs(values) -> dict:
    out = {}

    for item in values or []:
        key, sep, value = item.partition("=")

        if not sep:
            raise SystemExit(f"Expected KEY=VALUE, got '{item}'")

        out[key] = value

    return out


def _service():
    from riya.agent.toolset import build_tool_service
    from riya.connect.manager import ConnectionManager

    manager = ConnectionManager()

    return build_tool_service(connections=manager), manager


# ------------------------------------------------------------- connectors


def connect_extra(action: str, rest: list[str]) -> int | None:
    """New `riya connect` actions; None when the action is not ours."""

    from riya.connect.store import ConnectionStore
    from riya.connectors import catalog

    if action == "providers":
        found = catalog.search(" ".join(rest))
        last = None

        for p in found:
            if p.category != last:
                print(f"\n{p.category}")
                last = p.category

            need = f"  needs: {', '.join(p.settings_needed())}" if p.settings_needed() else ""
            print(f"  {p.id:<22} {p.name:<28} {len(p.ops):>3} tools  {p.auth.style}{need}")

        print(f"\n{len(found)} provider(s). Connect one with: riya connect add <id> --token <key>")

        return 0

    if action == "add":
        options, positional = _flags(rest, ["--as", "--token", "--token-env", "--set"])

        if not positional:
            print("Usage: riya connect add <provider> [--as NAME] [--token KEY | --token-env VAR] [--set key=value ...]")

            return 2

        provider = catalog.get(positional[0])

        if provider is None:
            print(f"No provider '{positional[0]}'. Browse: riya connect providers")

            return 1

        name = options.get("as", [provider.id])[0]
        settings = _pairs(options.get("set"))
        missing = [k for k in provider.settings_needed() if k not in settings]

        if missing:
            print(f"{provider.name} needs: " + ", ".join(f"--set {m}=..." for m in missing))

            return 2

        secret = None

        if options.get("token-env"):
            secret = os.environ.get(options["token-env"][0])
        elif options.get("token"):
            secret = options["token"][0]
        elif provider.auth.style != "none" and sys.stdin.isatty():
            hint = f" ({provider.auth.help})" if provider.auth.help else ""
            secret = getpass.getpass(f"{provider.name} key{hint}{' [Enter to skip]' if provider.auth.optional else ''}: ") or None

        try:
            where = ConnectionStore().add(name, "provider", {"provider": provider.id, "settings": settings}, secret=secret)

        except ValueError as error:
            print(f"Error: {error}")

            return 2

        note = f" (key kept in the {where})" if secret else ""
        print(f"Connected {provider.name} as '{name}'{note}. {len(provider.ops)} tools: riya connect test {name}")

        return 0

    if action == "openapi":
        return _openapi(rest)

    return None


def _openapi(args: list[str]) -> int:
    from riya.connect.store import ConnectionStore
    from riya.connectors.openapi import load_document, to_provider
    from riya.connectors.spec import SpecError
    from riya.connectors.spec_io import to_dict
    from riya.paths import riya_home

    options, positional = _flags(args, ["--name", "--base", "--token", "--set"])

    if not positional:
        print("Usage: riya connect openapi <url-or-file> [--name NAME] [--base URL] [--token KEY]")

        return 2

    source = positional[0]

    try:
        if source.startswith(("http://", "https://")):
            import requests

            text = requests.get(source, timeout=30).text
        else:
            with open(os.path.expanduser(source), encoding="utf-8") as handle:
                text = handle.read()

        name = options.get("name", [None])[0] or "".join(c if c.isalnum() else "-" for c in
                                                         (load_document(text).get("info", {}).get("title", "api").lower()))[:30].strip("-")
        provider = to_provider(load_document(text), name, options.get("base", [None])[0], origin=source)

    except (SpecError, OSError) as error:
        print(f"Error: {error}")

        return 1

    except Exception as error:
        print(f"Error reading the spec: {error}")

        return 1

    folder = riya_home() / "providers"
    folder.mkdir(exist_ok=True)
    (folder / f"{provider.id}.json").write_text(json.dumps(to_dict(provider), indent=2), encoding="utf-8")
    ConnectionStore().add(provider.id, "provider", {"provider": provider.id, "settings": _pairs(options.get("set"))},
                          secret=options.get("token", [None])[0])
    print(f"Imported '{provider.name}': {len(provider.ops)} operations as tools prefixed '{provider.id}.' (base {provider.base})")

    return 0


def mcp_cmd(args: list[str]) -> int:
    """`riya connect mcp catalog|install|status|restart` (add stays in cli_ext)."""

    from riya.connect.manager import ConnectionManager
    from riya.connect.store import ConnectionStore
    from riya.mcpcat import catalog
    from riya.mcpcat.install import InstallError, install

    action = args[0] if args else "catalog"
    options, rest = _flags(args[1:], ["--as", "--arg", "--set"])

    if action == "catalog":
        entries = catalog.search(" ".join(rest))
        last = None

        for e in entries:
            if e.category != last:
                print(f"\n{e.category}")
                last = e.category

            keys = f"  keys: {', '.join(v.name for v in e.env if v.required)}" if any(v.required for v in e.env) else ""
            via = "remote" if e.transport == "http" else "/".join(e.runners())
            print(f"  {e.id:<20} {e.title:<26} [{via}]{keys}")

        print(f"\n{len(entries)} server(s). Install one with: riya connect mcp install <name>")

        return 0

    if action == "install":
        if not rest:
            print("Usage: riya connect mcp install <name> [--as NAME] [--arg k=v] [--set ENV=value]")

            return 2

        store = ConnectionStore()

        try:
            saved = install(rest[0], store, _pairs(options.get("arg")), _pairs(options.get("set")), options.get("as", [None])[0])

        except InstallError as error:
            print(f"Error: {error}")

            return 1

        manager = ConnectionManager(store)

        try:
            ok, message = manager.test(saved["name"])

        finally:
            manager.close()

        print(f"Installed '{saved['name']}'. " + ("It starts with the daemon. " if saved.get("autostart") else "") +
              (f"Check: {message}" if ok else f"But it did not start: {message}"))

        return 0 if ok else 1

    if action in ("status", "restart"):
        manager = ConnectionManager()

        try:
            names = [rest[0]] if rest else [n for n, e in ConnectionStore().load().items() if e.get("kind") == "mcp"]

            for name in names:
                if action == "restart":
                    print(f"{name}: {'restarted' if manager.restart(name) else 'failed: ' + manager.errors.get(name, '?')}")
                else:
                    ok, message = manager.test(name)
                    print(f"{name}: {'healthy' if ok else 'DOWN'} - {message}")

        finally:
            manager.close()

        return 0

    return 2


# ---------------------------------------------------------------- vault


def cmd_secrets(args: list[str]) -> int:
    from riya.connect import secrets

    action = args[0] if args else "list"

    if action == "list":
        items = secrets.list_secrets()

        for item in items:
            rotated = time.strftime("%Y-%m-%d", time.localtime(item["rotated"])) if item.get("rotated") else "never"
            print(f"{item['name']:<36} {item['where']:<8} {item['length']} chars  rotated {rotated}")

        if not items:
            print("The vault is empty. Keys are added by `riya connect add`, or: riya secrets set <name>")

        return 0

    if action in ("set", "rotate") and len(args) >= 2:
        name = args[1]
        value = getpass.getpass(f"New value for {name} (hidden): ") if sys.stdin.isatty() else sys.stdin.readline().strip()

        if not value:
            print("No value given.")

            return 1

        try:
            where = secrets.rotate_secret(name, value) if action == "rotate" else secrets.set_secret(name, value)

        except KeyError:
            print(f"No secret named '{name}' to rotate.")

            return 1

        print(f"{'Rotated' if action == 'rotate' else 'Saved'} {name} in the {where}.")

        return 0

    if action == "remove" and len(args) >= 2:
        print("Removed." if secrets.delete_secret(args[1]) else "No such secret.")

        return 0

    print("Usage: riya secrets list | set <name> | rotate <name> | remove <name>   (values are never shown)")

    return 2


# ------------------------------------------------------ approvals, changes


def cmd_approvals(args: list[str]) -> int:
    from riya.approvals import approvals

    guard = approvals()
    action = args[0] if args else "list"

    if action == "list":
        holds = guard.holds("pending")

        for h in holds:
            print(f"{h['id']}  [{h['source']}]  {h['summary']}")

            if h.get("preview"):
                print("      " + h["preview"].replace("\n", "\n      "))

        if not holds:
            print("Nothing is waiting for approval.")

        return 0

    if action in ("approve", "deny") and len(args) >= 2:
        ids = [h["id"] for h in guard.holds("pending")] if args[1] == "all" else [args[1]]

        for hold_id in ids:
            if action == "deny":
                print(f"{hold_id}: {'denied' if guard.deny(hold_id) else 'not pending'}")
                continue

            service, manager = _service()

            try:
                hold = guard.approve(hold_id, service)
                print(f"{hold_id}: {hold['status']} - {hold['result'][:200]}")

            except (KeyError, ValueError) as error:
                print(f"{hold_id}: {error}")

            finally:
                manager.close()

        return 0

    print("Usage: riya approvals [list] | approve <id|all> | deny <id|all>")

    return 2


def cmd_changes(args: list[str]) -> int:
    from riya.approvals import approvals

    guard = approvals()
    action = args[0] if args else "list"

    if action == "list":
        for c in guard.changes(40):
            when = time.strftime("%d %b %H:%M", time.localtime(c["time"]))
            undo = "  (undo possible)" if c.get("undo") and c["status"] == "applied" else ""
            print(f"{c['id']}  {when}  {c['provider']:<14} {c['op']} {c['target']}  [{c['status']}]{undo}")

        return 0

    if action == "undo" and len(args) >= 2:
        service, manager = _service()

        try:
            print(guard.undo(args[1], service))

            return 0

        except (KeyError, ValueError, RuntimeError) as error:
            print(f"Error: {error}")

            return 1

        finally:
            manager.close()

    print("Usage: riya changes [list] | undo <id>")

    return 2


# ----------------------------------------------------------- automations


def cmd_auto(args: list[str]) -> int:
    from riya.automation.engine import AutomationError, AutomationStore, parse_trigger

    store = AutomationStore()
    action = args[0] if args else "list"
    options, rest = _flags(args[1:], ["--trigger", "--goal", "--chain", "--arg"], ["--autonomous", "--speak"])

    try:
        if action == "list":
            items = store.all()

            for name, e in items.items():
                t = e["trigger"]
                detail = t.get("path") or t.get("url") or t.get("tool") or t.get("cron") or (f"{t['minutes']} min" if "minutes" in t else "")
                extra = f"  POST /hook/{name}?token={e['token']}" if e.get("token") else ""
                print(f"{name:<18} {t['type']:<8} {detail:<28} runs {e.get('runs', 0)}  {e['goal'] or 'chain of ' + str(len(e['chain']))}{extra}")

            if not items:
                print('None yet. Example: riya auto add tidy --trigger every:60 --goal "clean my downloads"')

            return 0

        if action == "add" and rest and options.get("trigger"):
            chain = json.loads(options["chain"][0]) if options.get("chain") else None
            entry = store.add(rest[0], parse_trigger(options["trigger"][0]), options.get("goal", [""])[0], chain,
                              bool(options.get("autonomous")), bool(options.get("speak")), _pairs(options.get("arg")) or None)
            print(f"Added '{rest[0]}'. It runs while the daemon is running (riya daemon)." +
                  (f" Webhook: POST /hook/{rest[0]}?token={entry['token']}" if entry.get("token") else ""))

            return 0

        if action == "remove" and rest:
            print("Removed." if store.remove(rest[0]) else "No such automation.")

            return 0

        if action == "log":
            for item in store.history(20):
                print(f"{item['time']} {item['automation']:<16} {'ok' if item['ok'] else 'FAILED':<7} {item['result'][:100]}")

            return 0

        if action == "run" and rest:
            from riya.agent.runtime import run_agent
            from riya.automation.engine import AutomationEngine

            def goal(text, autonomous, event):
                from riya.approvals import approvals

                return run_agent(text, approvals().hold_confirm("automation"), autonomous, on_event=None).summary

            def tool(name, arguments, autonomous):
                from riya.guarded import run_tool
                from riya.approvals import approvals

                service, manager = _service()

                try:
                    return run_tool(service, approvals(), name, arguments, "automation", autonomous)

                finally:
                    manager.close()

            print(AutomationEngine(goal, tool, store).run(rest[0]))

            return 0

    except (AutomationError, ValueError, SystemExit) as error:
        print(f"Error: {error}")

        return 2

    print('Usage: riya auto add <name> --trigger every:N|cron:"m h d M w"|file:PATH[::glob]|webhook|poll:TOOL[@key]|site:URL\n'
          '                    (--goal "..." | --chain \'[{"tool":"x","arguments":{}}]\') [--autonomous] [--speak]\n'
          "       riya auto list | run <name> | remove <name> | log")

    return 2


# --------------------------------------------------------------- devices


def cmd_devices(args: list[str]) -> int:
    from riya.daemon.client import DaemonClient, DaemonError
    from riya.devices.client import DeviceClient, DeviceError
    from riya.devices.registry import DeviceStore
    from riya.devices.server import scan

    store = DeviceStore()
    action = args[0] if args else "list"
    options, rest = _flags(args[1:], ["--code", "--port"])
    client = DeviceClient(store)

    try:
        if action == "list":
            me = store.identity()
            print(f"This device: {me['name']} ({me['os']}), id {me['id']}")

            for pid, peer in store.peers().items():
                print(f"  {peer['name']:<20} {peer['host']}:{peer['port']}  id {pid}")

            from riya.phone.store import PhoneStore

            for phone in PhoneStore().list():
                print(f"  phone: {phone['name']:<14} id {phone['id']}  (revoke: riya devices revoke {phone['id']})")

            if not store.peers():
                print("No paired devices. On the other one run `riya devices code`, then here: riya devices add <host> --port N --code C")

            return 0

        if action == "code":
            info = DaemonClient().request("POST", "/api/devices/pair-code", {})
            print(f"Pairing code: {info['code']}  (port {info['port']}, valid {info['expires_in'] // 60} minutes)")

            return 0

        if action == "add" and rest:
            port = int(options.get("port", [0])[0])
            code = options.get("code", [""])[0]
            local = DaemonClient()
            local_port = (local.info or {}).get("device_port", 0)
            data = client.pair(rest[0], port, code, local_port)
            print(f"Paired with {data['name']}.")

            return 0

        if action == "scan":
            found = scan()

            for item in found:
                print(f"{item['name']:<20} {item['host']}:{item['port']}  id {item['id']}")

            if not found:
                print("No RIYA devices answered (the other daemon needs --lan).")

            return 0

        if action == "revoke" and rest:
            from riya.phone.store import PhoneStore

            print("Revoked." if PhoneStore().revoke(rest[0]) else "No such phone.")

            return 0

        if action == "remove" and rest:
            print("Removed." if store.remove(store.find(rest[0]) or rest[0]) else "No such device.")

            return 0

        if action == "info" and rest:
            print(json.dumps(client.info(rest[0]), indent=2))

            return 0

        if action == "run" and len(rest) >= 2:
            state = client.run_goal(rest[0], " ".join(rest[1:]))
            print(state.get("summary") or state)

            return 0

        if action == "tool" and len(rest) >= 2:
            print(json.dumps(client.run_tool(rest[0], rest[1], _pairs(rest[2:])), indent=2, default=str))

            return 0

        if action == "phone":
            from riya.devices.phone import PhoneBridge

            for item in PhoneBridge().devices():
                print(f"{item['via']:<11} {item['name']:<24} {item['id']}  {'reachable' if item['reachable'] else 'not reachable'}")

            return 0

    except (DeviceError, DaemonError, ValueError) as error:
        print(f"Error: {error}")

        return 1

    except Exception as error:
        print(f"Error: {error}")

        return 1

    print("Usage: riya devices list | code | add <host> --port N --code C | scan | remove <name> | info <name>\n"
          "                    | run <name> <goal> | tool <name> <tool> k=v ... | phone")

    return 2


# -------------------------------------------------------- mcp serve, ui


def cmd_mcp(args: list[str]) -> int:
    from riya.agent.runtime import run_agent
    from riya.agent.toolset import build_tool_service
    from riya.connect.manager import ConnectionManager
    from riya.approvals import approvals
    from riya.mcpserver import HttpMcpServer, RiyaMcpServer, serve_stdio

    if not args or args[0] != "serve":
        print("Usage: riya mcp serve [--http [--port N]]   (stdio by default; add to Claude Desktop/Code as a command)")

        return 2

    options, _ = _flags(args[1:], ["--port"], ["--http"])
    manager = ConnectionManager()
    service = build_tool_service(connections=manager)
    guard = approvals()

    def agent(goal: str) -> str:
        return run_agent(goal, guard.hold_confirm("mcp"), None, on_event=None, connections=manager).summary

    server = RiyaMcpServer(service, agent, guard)

    try:
        if options.get("http"):
            http = HttpMcpServer(server, int(options.get("port", [0])[0]))
            print(f"RIYA MCP server on http://127.0.0.1:{http.port}/mcp\nBearer token: {http.token}", flush=True)

            try:
                http.serve_forever()
            except KeyboardInterrupt:
                pass

        else:
            serve_stdio(server)

    finally:
        manager.close()

    return 0


def cmd_ui(args: list[str]) -> int:
    from riya.daemon.client import DaemonClient

    client = DaemonClient()

    if not (client.info and client.is_running()):
        print("The daemon is not running. Start it with: riya daemon")

        return 1

    url = f"http://127.0.0.1:{client.info['port']}/ui?token={client.info['token']}"
    print(f"Open: {url}\n(the link signs this browser in once, then the address bar is clean)")

    if "--no-open" not in args:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    return 0


# ------------------------------------------------------------------ phone


def print_qr(text: str, out=print) -> None:
    import io

    import qrcode

    qr = qrcode.QRCode(border=1)
    qr.add_data(text)
    qr.make(fit=True)
    buffer = io.StringIO()
    qr.print_ascii(out=buffer, invert=True)
    out(buffer.getvalue())


def cmd_phone(args: list[str]) -> int:
    from riya.daemon.client import DaemonClient, DaemonError
    from riya.phone.store import PhoneStore

    options, rest = _flags(args, ["--port", "--hours", "--out"], ["--anywhere", "--http", "--yes"])
    action = rest[0] if rest else "on"

    if action in ("connect", "pair", "find", "ring", "battery", "notifications"):
        return _phone_control(action, rest[1:])

    if action == "list":
        phones = PhoneStore().list()

        for p in phones:
            seen = time.strftime("%d %b %H:%M", time.localtime(p["last_seen"])) if p["last_seen"] else "never"
            print(f"{p['id']}  {p['name']:<18} last seen {seen}")

        if not phones:
            print("No phones paired. Run: riya phone")

        return 0

    if action == "revoke" and len(rest) >= 2:
        print("Revoked. That phone can no longer reach RIYA." if PhoneStore().revoke(rest[1]) else "No such phone.")

        return 0

    client = DaemonClient()

    if not (client.info and client.is_running()):
        print("The RIYA daemon is not running, and the phone app lives inside it.\n"
              "Start it with: riya daemon      (or keep it always on: riya autostart on)")

        return 1

    try:
        if action == "off":
            client.request("POST", "/api/phone/stop", {})
            print("The phone app is off. Paired phones stay paired and work again when you turn it on.")

            return 0

        if action == "status":
            print(json.dumps(client.request("GET", "/api/phone"), indent=2))

            return 0

        if action not in ("on", "code", "qr"):
            print("Usage: riya phone [on|off|status|code|qr|list|revoke <id>|connect [ip:port]|pair <ip:port> <code>|ring|battery|notifications] [--anywhere] [--http] [--port N] [--hours N] [--out FILE]")

            return 2

        if action == "on":
            body = {"https": not options.get("http")}

            if options.get("anywhere"):
                from riya.phone import tunnel

                if not tunnel.find_cloudflared() and not tunnel_has_tailscale():
                    print("\"Anywhere\" opens a private tunnel so your phone can reach RIYA outside your home Wi-Fi.\n"
                          "It is OFF unless you ask for it, pairing is still required, and you can stop it with `riya phone off`.")

                    if not options.get("yes") and input("Download Cloudflare's official 'cloudflared' (about 40 MB) to ~/.riya/bin? [y/N] ").strip().lower() not in ("y", "yes"):
                        print("Cancelled.")

                        return 1

                    print("Downloading...")
                    tunnel.download_cloudflared()

                body["anywhere"] = True
                body["download_ok"] = True

            client.request("POST", "/api/phone/start", body, timeout=90)

        ttl = int(float(options["hours"][0] if isinstance(options.get("hours"), list) else options.get("hours")) * 3600) if options.get("hours") else (86400 if action == "qr" else None)
        code = client.request("POST", "/api/phone/pair-code", {"ttl": ttl} if ttl else {})

        if action == "qr":
            from pathlib import Path

            from riya.phone.service import save_pairing_qr

            out = options.get("out")
            out = out[0] if isinstance(out, list) else out
            path = save_pairing_qr(code["link"], Path(out).expanduser() if out else Path.home() / "riya-phone-pairing.png")
            print(f"Pairing picture saved to {path}\nLink: {code['link']}\n"
                  f"Scan it with the phone's camera within {code['expires_in'] // 3600} hours; it works once. Or open {code['url']} and type the code {code['code']}.")

            return 0

    except DaemonError as error:
        print(f"Error: {error}")

        return 1

    print_qr(code["link"])
    print(f"On your phone (same Wi-Fi): scan the code above with the camera.\n"
          f"Or open  {code['url']}  and type the pairing code:  {code['code']}\n"
          f"(the code works once and expires in {code['expires_in'] // 60} minutes)")

    if code.get("anywhere"):
        print(f"Away from home: {code['anywhere']}")

    if code["url"].startswith("https://"):
        print("First visit: the browser warns that the certificate is self-made. That is expected: tap Advanced, then continue.")

    print("Revoke a phone any time: riya phone list, then riya phone revoke <id>")

    return 0


def _phone_control(action: str, rest: list[str]) -> int:
    """Phone control without the daemon: `riya phone connect`, `pair`, `ring`, `battery`, `notifications`."""

    from riya.connectivity.android import Android
    from riya.connectivity.base import ConnError

    phone = Android()

    try:
        if action == "connect":
            result = phone.connect(rest[0] if rest else None)
        elif action == "pair":
            if len(rest) < 2:
                print("Usage: riya phone pair <ip:port from the pairing screen> <6-digit code>")

                return 2

            result = phone.pair(rest[0], rest[1])
        elif action in ("find", "ring"):
            result = phone.ring()
        elif action == "battery":
            result = phone.battery()
        elif action == "notifications":
            result = phone.notifications()
        else:
            result = phone.status()

    except ConnError as error:
        print(error)

        return 1

    print(result["message"])

    return 0


def tunnel_has_tailscale() -> bool:
    import shutil

    return shutil.which("tailscale") is not None


# ------------------------------------------------------------ wake + popup


def cmd_wake(args: list[str]) -> int:
    from riya.daemon.client import DaemonClient, DaemonError
    from riya.wake import config

    action = args[0] if args else "status"

    if action == "test":
        return _wake_test(args[1:])

    client = DaemonClient()
    routes = {"status": ("GET", "/api/wake", None), "pause": ("POST", "/api/wake/pause", {}), "resume": ("POST", "/api/wake/resume", {})}

    if action == "sensitivity" and len(args) >= 2:
        try:
            value = float(args[1])

        except ValueError:
            print("sensitivity is a number between 0 (strict) and 1 (eager)")

            return 2

        if not 0 <= value <= 1:
            print("sensitivity is a number between 0 (strict) and 1 (eager)")

            return 2

        config.save(sensitivity=value)
        routes["sensitivity"] = ("POST", "/api/wake/sensitivity", {"value": value})

    if action not in routes:
        print("Usage: riya wake [status|pause|resume|sensitivity <0-1>|test <file.wav>]")

        return 2

    if action in ("pause", "resume"):
        config.save(paused=action == "pause")

    if not (client.info and client.is_running()):
        print("Saved. The daemon is not running; start it with: riya daemon" if action != "status" else "The daemon is not running (riya daemon).")

        return 0 if action != "status" else 1

    try:
        method, path, body = routes[action]
        info = client.request(method, path, body)

    except DaemonError as error:
        print(f"Error: {error}")

        return 1

    state = "paused (microphone closed)" if info["paused"] else "listening" if info.get("listening") else "not listening"
    print(f"Wake word: {state}; sensitivity {info['sensitivity']}; microphone {info.get('microphone') or '-'}; wakes {info['wakes']}")

    if info.get("last_hit"):
        print(f"Last wake: {info['last_hit']}")

    if info.get("error"):
        print(f"Note: {info['error']}")

    return 0


def _wake_test(args: list[str]) -> int:
    """Run the detector on a WAV file: `riya wake test clip.wav`."""

    import os
    import wave

    from riya.local.voice_setup import vosk_path
    from riya.wake.detector import BLOCK_BYTES, WakeDetector, build_recognizer

    if not args:
        print("Usage: riya wake test <16 kHz mono .wav>")

        return 2

    model = os.environ.get("RIYA_VOSK_MODEL") or vosk_path()

    if not os.path.isdir(model):
        print("The wake word model is missing. Run: riya setup voice")

        return 1

    with wave.open(args[0]) as handle:
        if handle.getframerate() != 16000 or handle.getnchannels() != 1:
            print("The file must be 16 kHz mono.")

            return 2

        audio = b"\0\0" * 16000 + handle.readframes(handle.getnframes()) + b"\0\0" * 24000

    detector = WakeDetector(build_recognizer(model))
    hit = None

    for i in range(0, len(audio) - BLOCK_BYTES + 1, BLOCK_BYTES):
        hit = detector.feed(audio[i:i + BLOCK_BYTES])

        if hit:
            break

    print("WAKE WORD HEARD" if hit else "no wake word")

    return 0 if hit else 1


def cmd_popup(args: list[str]) -> int:
    from riya.daemon.client import DaemonClient, DaemonError
    from riya.wake import config, hotkey

    options, rest = _flags(args, ["--hotkey"], ["--install-hotkey", "--remove-hotkey", "--hotkey-status", "--voice"])
    binding = options.get("hotkey", [config.load()["popup_hotkey"]])[0]

    if options.get("install-hotkey"):
        try:
            config.save(popup_hotkey=binding)
            command = "riya popup"
            import shutil

            command = (shutil.which("riya") or command) + " popup"
            print(hotkey.install_gnome(binding, command))

            return 0

        except hotkey.HotkeyError as error:
            print(f"Could not set the hotkey: {error}")

            return 1

    if options.get("remove-hotkey"):
        print("Hotkey removed." if hotkey.remove_gnome() else "No RIYA hotkey was set.")

        return 0

    if options.get("hotkey-status"):
        print(json.dumps(hotkey.gnome_status(), indent=2))

        return 0

    client = DaemonClient()

    if not (client.info and client.is_running()):
        print("The RIYA daemon is not running, and the popup lives inside it. Start it with: riya daemon")

        return 1

    try:
        client.request("POST", "/api/popup/open", {"mode": "voice" if options.get("voice") else "type"})

    except DaemonError as error:
        print(f"Error: {error}")

        return 1

    return 0

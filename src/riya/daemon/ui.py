"""The local web UI: calm, text first, plain names. Served by the daemon on 127.0.0.1."""

from __future__ import annotations

import html

PAGES = [("connections", "Connections"), ("approvals", "Approvals"), ("changes", "Changes"),
         ("automations", "Automations"), ("devices", "Devices"), ("chat", "Chat")]

CSS = """
body{font:16px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#1c1c1c;background:#fbfaf8;margin:0}
main{max-width:760px;margin:0 auto;padding:24px 20px 80px}
nav{display:flex;gap:18px;flex-wrap:wrap;border-bottom:1px solid #e4e0d8;padding:14px 20px;max-width:760px;margin:0 auto}
nav a{color:#555;text-decoration:none}nav a.on{color:#000;border-bottom:2px solid #000}
h1{font-size:22px;margin:8px 0 18px;font-weight:600}h2{font-size:16px;margin:28px 0 8px;font-weight:600}
table{border-collapse:collapse;width:100%}td,th{text-align:left;padding:7px 10px 7px 0;border-bottom:1px solid #ece8e0;vertical-align:top;font-size:15px}
th{font-weight:500;color:#777}
button,input,select,textarea{font:inherit}button{background:#1c1c1c;color:#fff;border:0;border-radius:4px;padding:5px 12px;cursor:pointer}
button.quiet{background:none;color:#1c1c1c;border:1px solid #cfc9bc}
input,select,textarea{border:1px solid #cfc9bc;border-radius:4px;padding:5px 8px;background:#fff}
.muted{color:#777}.ok{color:#2b6b3a}.bad{color:#9a2c2c}pre{background:#f1eee8;padding:10px;border-radius:4px;overflow:auto;font-size:13px;white-space:pre-wrap}
form.row{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0}#log{white-space:pre-wrap}
"""

JS = """
async function call(method, url, body){
  const r = await fetch(url, {method, headers:{'Content-Type':'application/json','X-Riya-UI':'1'}, body: body?JSON.stringify(body):undefined});
  let j = {}; try { j = await r.json() } catch(e) {}
  if(!r.ok) throw new Error(j.error || r.status);
  return j;
}
async function act(method, url, body, msg){
  try { const j = await call(method, url, body); if(msg){alert(typeof j.message==='string'?j.message:msg)} location.reload(); }
  catch(e){ alert(e.message) }
}
function val(id){return document.getElementById(id).value}
"""


def e(value) -> str:
    return html.escape(str(value))


def shell(title: str, body: str, active: str) -> str:
    nav = "".join(f'<a href="/ui/{key}" class="{"on" if key == active else ""}">{label}</a>' for key, label in PAGES)

    return (f"<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>RIYA - {e(title)}</title><style>{CSS}</style></head><body><nav>{nav}</nav><main><h1>{e(title)}</h1>{body}</main>"
            f"<script>{JS}</script></body></html>")


def table(head: list[str], rows: list[list[str]], empty: str) -> str:
    if not rows:
        return f'<p class="muted">{e(empty)}</p>'

    return ("<table><tr>" + "".join(f"<th>{e(h)}</th>" for h in head) + "</tr>" +
            "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows) + "</table>")


def connections(state) -> str:
    from riya.connect.store import ConnectionStore
    from riya.connectors import catalog
    from riya.mcpcat import catalog as mcp

    rows = []

    for name, entry in ConnectionStore().load().items():
        what = entry.get("provider") or entry.get("catalog") or entry["kind"]
        rows.append([e(name), e(what), f'<button class="quiet" onclick="act(\'POST\',\'/api/connections/{e(name)}/test\',null,\'Tested\')">Test</button> '
                     f'<a href="/ui/tools?c={e(name)}">Tools</a> '
                     f'<button class="quiet" onclick="if(confirm(\'Remove {e(name)}?\'))act(\'DELETE\',\'/api/connections/{e(name)}\')">Remove</button>'])

    options = "".join(f"<option value='{e(p.id)}'>{e(p.name)} ({e(p.category)})</option>" for p in catalog.search())
    mcp_opts = "".join(f"<option value='{e(m.id)}'>{e(m.title)} ({e(m.category)})</option>" for m in mcp.search())

    return (
        "<h2>Connected</h2>" + table(["Name", "Service", ""], rows, "Nothing connected yet.") +
        "<h2>Connect a service</h2><form class=row onsubmit=\"event.preventDefault();act('POST','/api/connect',"
        "{kind:'provider',provider:val('p'),token:val('k'),settings:Object.fromEntries(val('s').split(',').filter(x=>x.includes('=')).map(x=>x.split('=')))},'Connected')\">"
        f"<select id=p>{options}</select><input id=k type=password placeholder='API key or token'>"
        "<input id=s placeholder='extra, e.g. subdomain=acme'><button>Connect</button></form>"
        "<h2>Add an MCP server</h2><form class=row onsubmit=\"event.preventDefault();act('POST','/api/connect',"
        "{kind:'mcp',catalog:val('m'),env:val('me')?Object.fromEntries(val('me').split(',').map(x=>x.split('='))):{},args:val('ma')?Object.fromEntries(val('ma').split(',').map(x=>x.split('='))):{}},'Installed')\">"
        f"<select id=m>{mcp_opts}</select><input id=me placeholder='KEY=value, ...'><input id=ma placeholder='arg=value, ...'><button>Install</button></form>"
        f"<p class=muted>{len(catalog.search())} services and {len(mcp.search())} MCP servers available. Keys go to your vault, not to the page.</p>")


def tools_page(state, name: str) -> str:
    from riya.connect.store import ConnectionStore

    entry = ConnectionStore().get(name)

    if entry is None:
        return "<p>No such connection.</p>"

    try:
        tools = state.manager.tools_for(name, entry)
        rows = [[e(t.name), e(t.metadata.risk), e(t.description[:90])] for t in tools]

        return table(["Tool", "Risk", "What it does"], rows, "No tools.")

    except Exception as error:
        return f'<p class="bad">{e(error)}</p>'


def approvals(state) -> str:
    rows = []

    for hold in reversed(state.guard.holds()[-50:]):
        buttons = ""

        if hold["status"] == "pending":
            buttons = (f'<button onclick="act(\'POST\',\'/api/holds/{e(hold["id"])}/approve\',null,\'Done\')">Approve</button> '
                       f'<button class="quiet" onclick="act(\'POST\',\'/api/holds/{e(hold["id"])}/deny\')">Deny</button>')

        detail = f"<pre>{e(hold['preview'])}</pre>" if hold.get("preview") else ""
        result = f'<div class="muted">{e(hold["result"][:200])}</div>' if hold.get("result") else ""
        rows.append([e(hold["id"]), f"{e(hold['summary'])}{detail}{result}", e(hold["source"]), e(hold["status"]), buttons])

    return table(["Id", "Waiting to do", "From", "State", ""], rows, "Nothing waiting for you.")


def changes(state) -> str:
    import time

    rows = []

    for change in reversed(state.guard.changes(60)):
        undo = ""

        if change.get("undo") and change["status"] == "applied":
            undo = f'<button class="quiet" onclick="act(\'POST\',\'/api/changes/{e(change["id"])}/undo\',null,\'Undone\')">Undo</button>'

        rows.append([e(time.strftime("%d %b %H:%M", time.localtime(change["time"]))), e(change["provider"]),
                     f"{e(change['op'])}<div class=muted>{e(change['target'])}</div>", e(change["status"]), undo])

    return table(["When", "Service", "Change", "State", ""], rows, "No changes yet.")


def automations(state) -> str:
    rows = []

    for name, entry in state.autos.store.all().items():
        trig = entry["trigger"]
        what = entry["goal"] or f"{len(entry['chain'])} step chain"
        rows.append([e(name), e(trig["type"]), e(what[:70]), e(entry.get("runs", 0)),
                     f'<button class="quiet" onclick="act(\'POST\',\'/api/automations/{e(name)}/run\',null,\'Ran\')">Run</button> '
                     f'<button class="quiet" onclick="act(\'DELETE\',\'/api/automations/{e(name)}\')">Remove</button>'])

    log = [[e(item["time"]), e(item["automation"]), ('<span class=ok>ok</span>' if item["ok"] else '<span class=bad>failed</span>'),
            e(item["result"][:90])] for item in reversed(state.autos.store.history(12))]

    return ("<h2>Automations</h2>" + table(["Name", "When", "Does", "Runs", ""], rows, "None yet. Add one with: riya auto add") +
            "<h2>Recent runs</h2>" + table(["Time", "Name", "", "Result"], log, "Nothing has run yet."))


def devices(state) -> str:
    me = state.devices.identity()
    rows = [[e(p["name"]), e(f"{p['host']}:{p['port']}"),
             f'<button class="quiet" onclick="act(\'DELETE\',\'/api/devices/{e(pid)}\')">Forget</button>']
            for pid, p in state.devices.peers().items()]

    phone = state.phone.info()
    phones = "".join(f"<tr><td>{e(p['name'])}</td><td class=muted>paired</td><td><button class=quiet onclick=\"act('DELETE','/api/phone/phones/{e(p['id'])}')\">Revoke</button></td></tr>"
                     for p in phone["phones"])
    phone_block = (
        "<h2>Phone</h2>" +
        (f"<p>The phone app is <b>on</b>: <code>{e(phone['url'])}</code></p>"
         "<button onclick=\"call('POST','/api/phone/pair-code').then(j=>{document.getElementById('pc').textContent='Code '+j.code+' (5 minutes). Link: '+j.link})\">Show a pairing code</button> "
         "<button class=quiet onclick=\"act('POST','/api/phone/stop')\">Turn off</button><p id=pc class=muted></p>"
         if phone["running"] else
         "<p class=muted>Off. Turning it on lets phones on your Wi-Fi reach RIYA after pairing.</p>"
         "<button onclick=\"act('POST','/api/phone/start',{https:true})\">Turn on</button>") +
        (f"<table>{phones}</table>" if phones else ""))

    return (f"<p>This device: <b>{e(me['name'])}</b> ({e(me['os'])}), listening on port {e(state.device_port)}.</p>"
            "<h2>Paired devices</h2>" + table(["Name", "Address", ""], rows, "No other devices paired.") +
            "<h2>Pair another device</h2><form class=row onsubmit=\"event.preventDefault();call('POST','/api/devices/pair-code').then(j=>"
            "{document.getElementById('code').textContent=j.code+' (valid 5 minutes, port '+j.port+')'})\"><button>Show a pairing code</button></form>"
            "<p id=code></p><form class=row onsubmit=\"event.preventDefault();act('POST','/api/devices/add',"
            "{host:val('h'),port:parseInt(val('pt')),code:val('c')},'Paired')\"><input id=h placeholder=address><input id=pt placeholder=port size=6>"
            "<input id=c placeholder='code' size=8><button>Pair</button></form>" + phone_block)


def chat(state) -> str:
    return ("<form class=row onsubmit=\"event.preventDefault();send()\"><input id=g placeholder='What should RIYA do?' style='flex:1;min-width:260px'>"
            "<button>Go</button></form><div id=log class=muted></div>"
            "<script>async function send(){const g=val('g');if(!g)return;const L=document.getElementById('log');L.textContent='Working...';"
            "const {job}=await call('POST','/do',{goal:g});let seen=0;"
            "for(;;){const j=await (await fetch('/jobs/'+job+'?since='+seen)).json();seen=j.event_count;"
            "j.events.forEach(ev=>{if(ev.tool)L.textContent+='\\n'+ev.tool+' '+(ev.ok===undefined?'':(ev.ok?'ok':'failed'))});"
            "if(j.pending){L.textContent+='\\nWaiting for approval: see Approvals'}"
            "if(j.status!=='running'){L.textContent=j.summary;break}await new Promise(r=>setTimeout(r,700))}}</script>")


RENDERERS = {"connections": connections, "approvals": approvals, "changes": changes, "automations": automations,
             "devices": devices, "chat": chat}


def render(page: str, state, query: dict | None = None) -> tuple[int, str]:
    query = query or {}

    if page == "tools":
        return 200, shell(f"Tools of {query.get('c', '')}", tools_page(state, query.get("c", "")), "connections")

    if page not in RENDERERS:
        return 404, shell("Not found", "<p>No such page.</p>", "")

    titles = dict(PAGES)

    return 200, shell(titles[page], RENDERERS[page](state), page)

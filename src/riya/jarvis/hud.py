"""A local web console for RIYA: chat, a live view of what it is doing, and
approve/deny buttons for anything that needs your permission.

It listens on this machine only, behind a private key stored in
~/.riya/jarvis/hud_token. Open the printed link once; the browser then holds
the key as a cookie. Phone or another PC: use an SSH tunnel (ssh -L).
"""

from __future__ import annotations

import hmac
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .settings import jarvis_dir

APPROVAL_TIMEOUT = 180
MAX_EVENTS = 400
MAX_BODY = 20_000


def load_token(new: bool = False) -> str:
    path = jarvis_dir() / "hud_token"

    if not new:
        try:
            token = path.read_text(encoding="utf-8").strip()

            if len(token) >= 20:
                return token
        except OSError:
            pass

    token = secrets.token_urlsafe(24)
    path.write_text(token, encoding="utf-8")

    try:
        path.chmod(0o600)
    except OSError:
        pass

    return token


def _short(value, limit: int = 400) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)

    return text if len(text) <= limit else text[:limit] + "..."


class Hud:
    def __init__(self, jarvis, host: str = "127.0.0.1", port: int = 8765, token: str | None = None):
        self.jarvis = jarvis
        self.host = host
        self.token = token or load_token()
        self.events: list[dict] = []
        self.pending: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._counter = 0
        self._busy = False
        self.agent = jarvis.new_agent(confirm=self.confirm, on_event=self.on_event)

        # Reminders and watchers speak up in the console as well.
        previous = jarvis.out

        def out(text):
            self.add("notice", text=text)
            previous(text)

        jarvis.out = out
        hud = self

        class Handler(_Handler):
            owner = hud

        self.server = ThreadingHTTPServer((host, port), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.hosts = {f"127.0.0.1:{self.port}", f"localhost:{self.port}", f"[::1]:{self.port}"}
        self._thread: threading.Thread | None = None

    # -- addresses -------------------------------------------------------

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?t={self.token}"

    def start(self) -> None:
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True, name="riya-hud")
        self._thread.start()

    def stop(self) -> None:
        with self._lock:
            waiting = list(self.pending.values())

        for item in waiting:
            item["allow"] = False
            item["event"].set()

        self.server.shutdown()
        self.server.server_close()

    # -- events ----------------------------------------------------------

    def add(self, kind: str, **fields) -> int:
        with self._lock:
            self._counter += 1
            self.events.append({"n": self._counter, "kind": kind, "t": time.strftime("%H:%M:%S"), **fields})
            del self.events[:-MAX_EVENTS]

            return self._counter

    def on_event(self, kind: str, payload: dict) -> None:
        if kind == "thinking":
            self.add("thinking", step=payload.get("step"))
        elif kind == "tool":
            self.add("tool", tool=payload["tool"], ok=payload["success"],
                     arguments=_short(payload["arguments"], 300), result=_short(payload.get("result", ""), 500),
                     approved=payload.get("approved", ""))
        elif kind == "answer":
            self.add("answer", text=payload["answer"])

    def confirm(self, tool, arguments) -> bool:
        """Called on the agent thread: block until a person clicks, or deny."""

        ident = secrets.token_hex(8)
        item = {"event": threading.Event(), "allow": False}

        with self._lock:
            self.pending[ident] = item

        # Arguments are shown in full: never approve something truncated on screen.
        self.add("approval", id=ident, tool=tool.name, description=tool.description,
                 risk=str(getattr(tool.metadata, "risk", "")),
                 arguments={k: v if isinstance(v, (str, int, float, bool)) or v is None else json.dumps(v, default=str)
                            for k, v in arguments.items()})
        item["event"].wait(APPROVAL_TIMEOUT)

        with self._lock:
            self.pending.pop(ident, None)

        allowed = bool(item["allow"])
        self.add("decision", id=ident, tool=tool.name, allowed=allowed)

        return allowed

    def resolve(self, ident: str, allow: bool) -> bool:
        with self._lock:
            item = self.pending.get(ident)

        if item is None:
            return False

        item["allow"] = bool(allow)
        item["event"].set()

        return True

    # -- actions ---------------------------------------------------------

    def say(self, text: str) -> bool:
        with self._lock:
            if self._busy:
                return False

            self._busy = True

        self.add("user", text=text)

        def work():
            try:
                self.agent.run(text)
            except Exception as error:
                self.add("error", text=f"{type(error).__name__}: {error}")
            finally:
                with self._lock:
                    self._busy = False

                self.add("idle")

        threading.Thread(target=work, daemon=True, name="riya-hud-run").start()

        return True

    def state(self) -> dict:
        j = self.jarvis
        settings = j.settings

        def lines(items):
            return [item.describe() for item in items]

        try:
            tasks = lines(j.scheduler.list())
        except Exception:
            tasks = []

        try:
            watchers = lines(list(j.watchers.items))
        except Exception:
            watchers = []

        with self._lock:
            busy = self._busy

        return {
            "busy": busy,
            "brain": j.brain.name,
            "vision": j.vision.model.id if j.vision is not None else ("same model" if j.brain.vision else "none"),
            "background": j.fast.name if j.fast is not j.brain else "same model",
            "autonomy": settings.autonomy,
            "tools": len(j.tools.list_tools()),
            "smart_home": bool(settings.ha_url and settings.ha_token),
            "tasks": tasks,
            "watchers": watchers,
        }

    def events_after(self, after: int) -> dict:
        with self._lock:
            fresh = [e for e in self.events if e["n"] > after]
            pending = [e["id"] for e in self.events if e["kind"] == "approval" and e["id"] in self.pending]

        return {"events": fresh, "pending": pending}


class _Handler(BaseHTTPRequestHandler):
    owner: Hud
    server_version = "RIYA-HUD"

    def log_message(self, *args):
        pass

    # -- plumbing --------------------------------------------------------

    def _send(self, code: int, body: bytes, content_type: str = "application/json", headers: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")

        for key, value in (headers or {}).items():
            self.send_header(key, value)

        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, code: int = 200):
        self._send(code, json.dumps(data).encode())

    def _host_ok(self) -> bool:
        # Refuses requests whose Host is not us: DNS-rebinding defence.
        return self.headers.get("Host", "") in self.owner.hosts

    def _authed(self) -> bool:
        cookies = {}

        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            cookies[name] = value

        return hmac.compare_digest(cookies.get("riya_hud", ""), self.owner.token)

    def _guard(self, post: bool = False) -> bool:
        if not self._host_ok():
            self._json({"error": "bad host"}, 403)
            return False

        if not self._authed():
            self._json({"error": "not signed in; open the link RIYA printed"}, 401)
            return False

        if post:
            origin = self.headers.get("Origin")

            if origin and origin.split("://", 1)[-1] not in self.owner.hosts:
                self._json({"error": "bad origin"}, 403)
                return False

            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                self._json({"error": "send JSON"}, 415)
                return False

        return True

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0

        if length > MAX_BODY:
            raise ValueError("too large")

        data = json.loads(self.rfile.read(length) or b"{}")

        if not isinstance(data, dict):
            raise ValueError("expected an object")

        return data

    # -- routes ----------------------------------------------------------

    def do_GET(self):
        url = urlparse(self.path)

        if url.path == "/":
            if not self._host_ok():
                return self._json({"error": "bad host"}, 403)

            given = parse_qs(url.query).get("t", [""])[0]

            if given:
                if not hmac.compare_digest(given, self.owner.token):
                    return self._json({"error": "wrong key"}, 403)

                return self._send(302, b"", headers={
                    "Location": "/",
                    "Set-Cookie": f"riya_hud={self.owner.token}; HttpOnly; SameSite=Strict; Path=/",
                })

            if not self._authed():
                return self._send(401, b"Open the link RIYA printed in the terminal (it contains the key).",
                                  "text/plain; charset=utf-8")

            nonce = secrets.token_urlsafe(12)
            page = PAGE.replace("__NONCE__", nonce).encode()

            return self._send(200, page, "text/html; charset=utf-8", {
                "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{nonce}'; "
                                           f"style-src 'nonce-{nonce}'; connect-src 'self'; base-uri 'none'; form-action 'none'",
            })

        if not self._guard():
            return None

        if url.path == "/api/state":
            return self._json(self.owner.state())

        if url.path == "/api/events":
            after = parse_qs(url.query).get("after", ["0"])[0]

            return self._json(self.owner.events_after(int(after) if after.isdigit() else 0))

        return self._json({"error": "not found"}, 404)

    def do_POST(self):
        if not self._guard(post=True):
            return None

        try:
            data = self._body()
        except (ValueError, json.JSONDecodeError) as error:
            return self._json({"error": f"bad request: {error}"}, 400)

        path = urlparse(self.path).path

        if path == "/api/say":
            text = str(data.get("text", "")).strip()[:4000]

            if not text:
                return self._json({"error": "empty message"}, 400)

            if not self.owner.say(text):
                return self._json({"error": "RIYA is still working on the last request"}, 409)

            return self._json({"ok": True})

        if path == "/api/approve":
            found = self.owner.resolve(str(data.get("id", "")), bool(data.get("allow")))

            return self._json({"ok": found}, 200 if found else 404)

        if path == "/api/cancel":
            self.owner.agent.cancel()

            return self._json({"ok": True})

        if path == "/api/clear":
            if self.owner.state()["busy"]:
                return self._json({"error": "busy"}, 409)

            self.owner.agent.reset()
            self.owner.add("notice", text="Conversation cleared.")

            return self._json({"ok": True})

        return self._json({"error": "not found"}, 404)


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RIYA</title>
<style nonce="__NONCE__">
:root{--bg:#0b1117;--panel:#121b24;--line:#223140;--text:#dbe7f0;--dim:#7d93a5;--accent:#35c2ff;--ok:#3ddc97;--bad:#ff6b6b;--warn:#ffc857}
@media (prefers-color-scheme:light){:root{--bg:#f4f7fa;--panel:#fff;--line:#d5dee6;--text:#16222c;--dim:#5b6f80;--accent:#0a7bb5;--ok:#13875a;--bad:#c2372f;--warn:#9a6b00}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 system-ui,sans-serif;height:100vh;display:flex;flex-direction:column}
header{display:flex;align-items:center;gap:12px;padding:10px 16px;border-bottom:1px solid var(--line);background:var(--panel)}
header h1{font-size:17px;margin:0;letter-spacing:.2em;color:var(--accent)}#dot{width:10px;height:10px;border-radius:50%;background:var(--ok)}#dot.busy{background:var(--warn);animation:p 1s infinite}
@keyframes p{50%{opacity:.3}}header span{color:var(--dim);font-size:13px}header button{margin-left:auto}
main{flex:1;display:grid;grid-template-columns:1fr 280px;min-height:0}
#feed{overflow-y:auto;padding:16px;display:flex;flex-direction:column;gap:8px}
.msg{padding:8px 12px;border-radius:10px;max-width:760px;white-space:pre-wrap;word-break:break-word}
.user{align-self:flex-end;background:var(--accent);color:#04202e}.answer{background:var(--panel);border:1px solid var(--line)}
.step{font:12.5px ui-monospace,monospace;color:var(--dim);padding:2px 6px;border-left:3px solid var(--line)}.step.ok{border-color:var(--ok)}.step.fail{border-color:var(--bad)}
.step details summary{cursor:pointer}.step pre{margin:4px 0;white-space:pre-wrap;word-break:break-word}
.notice{color:var(--warn);font-style:italic}.error{color:var(--bad)}
aside{border-left:1px solid var(--line);background:var(--panel);padding:14px;overflow-y:auto;font-size:13px}
aside h2{font-size:12px;letter-spacing:.12em;color:var(--dim);margin:14px 0 4px;text-transform:uppercase}aside h2:first-child{margin-top:0}aside p{margin:2px 0;word-break:break-word}
form{display:flex;gap:8px;padding:12px 16px;border-top:1px solid var(--line);background:var(--panel)}
input[type=text]{flex:1;background:var(--bg);color:var(--text);border:1px solid var(--line);border-radius:8px;padding:10px 12px;font:inherit}
button{background:var(--accent);color:#04202e;border:0;border-radius:8px;padding:9px 16px;font:inherit;font-weight:600;cursor:pointer}button.ghost{background:transparent;color:var(--text);border:1px solid var(--line)}button.deny{background:var(--bad);color:#fff}
#approvals{position:fixed;inset:0;background:#000a;display:none;align-items:center;justify-content:center;padding:16px}#approvals.show{display:flex}
.card{background:var(--panel);border:1px solid var(--warn);border-radius:12px;padding:18px;max-width:640px;width:100%;max-height:85vh;overflow:auto}
.card h3{margin:0 0 4px}.card .risk{color:var(--warn);font-size:12px;text-transform:uppercase;letter-spacing:.1em}.card pre{background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:8px;white-space:pre-wrap;word-break:break-word;max-height:40vh;overflow:auto}.card .row{display:flex;gap:10px;margin-top:14px}
@media (max-width:760px){main{grid-template-columns:1fr}aside{display:none}}
</style></head><body>
<header><div id="dot"></div><h1>R.I.Y.A</h1><span id="brain">connecting...</span><button class="ghost" id="clear">Clear</button><button class="ghost" id="stop">Stop</button></header>
<main><div id="feed"></div><aside id="side"></aside></main>
<form id="form"><input type="text" id="box" placeholder="Ask RIYA to do something..." autocomplete="off" autofocus><button>Send</button></form>
<div id="approvals"><div class="card" id="card"></div></div>
<script nonce="__NONCE__">
const $=id=>document.getElementById(id);let last=0,queue=[];
async function api(path,body){const r=await fetch(path,body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  if(r.status===401){$("brain").textContent="not signed in: open the link from the terminal";throw new Error("401")}return r.json()}
function el(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e}
const feed=$("feed");
function push(node){const bottom=feed.scrollHeight-feed.scrollTop-feed.clientHeight<80;feed.appendChild(node);if(bottom)feed.scrollTop=feed.scrollHeight}
function render(e){
  if(e.kind==="user")push(el("div","msg user",e.text));
  else if(e.kind==="answer")push(el("div","msg answer",e.text));
  else if(e.kind==="notice")push(el("div","msg notice",e.text));
  else if(e.kind==="error")push(el("div","msg error",e.text));
  else if(e.kind==="tool"){const s=el("div","step "+(e.ok?"ok":"fail")),d=el("details"),sum=el("summary",null,e.tool+" "+(e.ok?"ok":"failed")+(e.approved?" ("+e.approved+")":""));
    d.appendChild(sum);d.appendChild(el("pre",null,"args: "+e.arguments));d.appendChild(el("pre",null,e.result));s.appendChild(d);push(s)}
  else if(e.kind==="decision")push(el("div","step "+(e.allowed?"ok":"fail"),e.tool+(e.allowed?" allowed":" denied")+" by you"));
  else if(e.kind==="approval")queue.push(e);
}
function showApproval(){const card=$("card");card.replaceChildren();
  if(!queue.length){$("approvals").classList.remove("show");return}
  const e=queue[0];card.appendChild(el("div","risk","Needs your permission - "+e.risk));card.appendChild(el("h3",null,e.tool));card.appendChild(el("p",null,e.description));
  for(const [k,v] of Object.entries(e.arguments)){card.appendChild(el("b",null,k));card.appendChild(el("pre",null,String(v)))}
  const row=el("div","row"),yes=el("button",null,"Allow"),no=el("button","deny","Deny");
  const decide=async a=>{queue.shift();await api("/api/approve",{id:e.id,allow:a});showApproval()};
  yes.onclick=()=>decide(true);no.onclick=()=>decide(false);row.append(yes,no);card.appendChild(row);$("approvals").classList.add("show")}
async function poll(){try{
  const r=await api("/api/events?after="+last);
  for(const e of r.events){last=e.n;render(e)}
  queue=queue.filter(a=>r.pending.includes(a.id));showApproval();
  const s=await api("/api/state");$("dot").className=s.busy?"busy":"";
  $("brain").textContent=s.brain+" - "+s.autonomy+" - "+s.tools+" tools";
  const side=$("side");side.replaceChildren();
  const sec=(t,items)=>{side.appendChild(el("h2",null,t));if(!items.length)side.appendChild(el("p",null,"none"));items.forEach(i=>side.appendChild(el("p",null,i)))};
  sec("Models",["brain: "+s.brain,"vision: "+s.vision,"background: "+s.background]);sec("Smart home",[s.smart_home?"connected":"not set up"]);sec("Reminders",s.tasks);sec("Watching",s.watchers);
 }catch(x){}setTimeout(poll,700)}
$("form").onsubmit=async ev=>{ev.preventDefault();const t=$("box").value.trim();if(!t)return;$("box").value="";
  const r=await api("/api/say",{text:t});if(r.error)push(el("div","msg error",r.error))};
$("stop").onclick=()=>api("/api/cancel",{});$("clear").onclick=async()=>{feed.replaceChildren();await api("/api/clear",{})};
poll();
</script></body></html>
"""

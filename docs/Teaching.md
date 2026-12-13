# Teaching RIYA yourself

You started RIYA, so you should be able to add to it. There are two ways, depending on what you want:

| Want to add… | Use | Needs the repo? | Restart? |
|---|---|---|---|
| A REST API, a web service, a data/calculation tool | **Your own tool** (`riya tools new`) | No | No |
| Screen control, mouse/keyboard, pixel clicks, hardware, a new voice phrase | **A built‑in tool** (edit the repo) | Yes | Yes (`riya` reinstall) |

---

## 1) The quick way — your own tool (no repo, no restart)

A tool is one Python file in `~/.riya/tools/`. RIYA loads it automatically; the agent can call it; its first
real run asks you to approve. Scaffold one:

```bash
riya tools new weather --api      # REST API template (can use the network)
riya tools new notes   --file     # reads a file/folder (reads are always allowed)
riya tools new hello   --basic    # a plain function
```

That writes two files:

- `~/.riya/tools/weather.py`  — the code. Must define `def run(**kwargs)`, returning anything JSON‑able.
- `~/.riya/tools/weather.json` — the manifest (name, description, the arguments schema, `network`, `changes_system`).

Edit `run()` to do what you want, then test it from the terminal:

```bash
riya tools run weather query="delhi"      # runs it in the sandbox and prints the result
riya tools mine                           # lists your tools and their state
riya tools show weather                   # prints the manifest + code
riya tools delete weather
```

### Example: wrap any REST API

```python
# ~/.riya/tools/stock.py
import json, urllib.request

def run(symbol="AAPL"):
    url = f"https://api.example.com/quote?symbol={symbol}"
    req = urllib.request.Request(url, headers={"Authorization": "Bearer YOUR_TOKEN"})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.loads(r.read().decode())
    return {"symbol": symbol, "price": data["price"]}

def test():          # optional, kept offline so it always passes
    assert callable(run)
```

In `~/.riya/tools/stock.json` set `"network": true` (the sandbox blocks the network unless you declare it) and
describe the arguments:

```json
{
  "name": "stock",
  "description": "Get the live price of a stock symbol.",
  "parameters": {"symbol": {"type": "string", "description": "ticker, e.g. AAPL"}},
  "required": ["symbol"],
  "network": true,
  "changes_system": false
}
```

**The sandbox rules (so a tool can't hurt the machine):** every run is a separate process with a time, memory and
file‑size limit. It **cannot open the network** unless the manifest says `"network": true`, and **cannot write,
move, delete or run programs** unless it says `"changes_system": true`. Reads are always allowed. A tool stays
*DANGEROUS* (asks you every time) until its first real run is approved.

### Point to your own server

If you run your own REST service, a tool is just an HTTP client to it:

```python
def run(text=""):
    import json, urllib.request
    req = urllib.request.Request("http://localhost:8099/do", data=json.dumps({"text": text}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())
```

Set `"network": true`. Your server can do anything you like (control other hardware, call paid APIs, run heavy
jobs) and RIYA just talks to it. This is the cleanest way to add big capabilities without touching the repo.

---

## 2) The deep way — a built‑in tool (screen, mouse, hardware, voice phrase)

For things the sandbox won't allow (moving the mouse, clicking at a pixel, pressing keys, talking to hardware,
adding a spoken shortcut), add a tool to the code and reinstall.

### a) Create a tool module

Create `src/riya/tools/builtin/mytools.py` (copy the shape of `builtin/screen.py`):

```python
from riya.eyes import Eyes
from riya.tools.definition import Tool


def _tool(name, description, handler, props=None, required=(), risk="safe", caps=("read",)):
    return Tool(
        name=name, description=description, handler=handler,
        input_schema={"type": "object", "properties": props or {}, "required": list(required)},
        metadata={"version": "1.0.0", "author": "you", "category": "my", "tags": ["builtin"],
                  "capabilities": list(caps), "risk": risk,
                  "input_description": ", ".join(props or {}) or "No arguments.", "output_description": "Result."},
    )


def create_my_tools(eyes: Eyes | None = None) -> list[Tool]:
    e = eyes or Eyes()
    return [
        _tool(
            "my.click_at",                                 # tool id (group.name)
            "Click the screen at an exact pixel position.",
            lambda x, y: e.pointer_click(int(x), int(y)),  # the real pixel-click method
            {"x": {"type": "integer"}, "y": {"type": "integer"}},
            ["x", "y"],
            "dangerous",                                   # risk: safe | low | moderate | dangerous
            ["input:control"],
        ),
    ]
```

Register the group in `src/riya/agent/toolset.py`: import `create_my_tools` and add it to the `factories` tuple
(near `create_screen_tools`). Then reinstall so the daemon runs the new code:

```bash
cd ~/code/R.I.Y.A && pip install -e . && systemctl --user restart riya
```

### b) How RIYA reads the screen (so you know what you get)

`screen.read` returns the screen **from the accessibility tree — no screenshot, no sound** — with the exact pixel
box of everything. Shape:

```json
{
  "window": "Gmail - Google Chrome",
  "source": "accessibility",
  "text":      ["Inbox", "Compose", "..."],
  "fields":    [{"name": "Search mail", "value": "", "focused": false, "box": [120, 70, 400, 32]}],
  "clickable": [{"name": "Compose", "role": "push button", "box": [30, 120, 90, 36]},
                {"name": "Settings", "role": "push button", "box": [1850, 70, 24, 24]}]
}
```

`box` is `[x, y, width, height]` in screen pixels — that is your **pixel mapping**. To read it from code:

```python
from riya.eyes import Eyes
view = Eyes().read()                    # dict as above; silent, no screenshot
for c in view["clickable"]:
    print(c["name"], c["box"])          # e.g. Compose [30, 120, 90, 36]
```

Only when a window exposes nothing to the tree (some web content) does it fall back to a **silent** one‑frame
capture; it never plays the camera shutter. Reading never clicks.

### c) Control the mouse, keyboard and windows

These already exist — call them from your tool (`e = Eyes()`) or let the agent use the `screen.*` tools:

- `e.pointer_click(x, y, button="left", times=1)` — click at an exact pixel (your pixel mapping).
- `e.click("Compose")` / tool `screen.click {name}` — click a thing by its name; RIYA finds its box for you.
- `e.type(text, into="search box")` / `screen.type {text, into}` — type into a field or the focused one.
- `e.key("ctrl+l")` / `screen.key {combo}` — press keys (`enter`, `alt+Left`, `ctrl+shift+t`, …).
- `e.scroll("down", 3)` / `screen.scroll {direction, amount}` — scroll.  `window.focus/close/minimise/maximise {title}` — windows.
- `screen.watch` — ~4 silent snapshots a second, reporting only what changed (follow the screen like frames).

### d) Give it a spoken phrase

To say it out loud ("Riya, click at 300 200"), add a fast intent in `src/riya/wake/intents.py` inside `match()`:

```python
m = re.fullmatch(r"click at (\d+)[ ,]+(\d+)", t)
if m:
    return intent("click xy", lambda run: run("my.click_at", {"x": m.group(1), "y": m.group(2)}) and "Clicked.", True)
```

Patterns higher in `match()` win; keep yours specific. If you don't add a phrase, you can still trigger the tool by
describing it ("click at pixel 300, 200") — the agent will pick the tool by its description.

---

## Where things live (cheat‑sheet)

| Thing | Path |
|---|---|
| Your own tools | `~/.riya/tools/<name>.py` + `<name>.json` |
| Scaffold templates | `src/riya/tool_templates.py` (`riya tools new`) |
| Built‑in tool groups | `src/riya/tools/builtin/*.py` (registered in `src/riya/agent/toolset.py`) |
| Screen reader/controller | `src/riya/eyes/screen.py` (`read`, `click`, `type`, `key`, `scroll`) |
| Spoken shortcuts | `src/riya/wake/intents.py` (`match()`) |
| Websites it opens by name | `SITES` in `src/riya/wake/intents.py` |
| Conversation memory | `~/.riya/chat.json` (loaded each wake) |
| What it said/did (log) | `~/.riya/voice.log` |

## The loop for adding anything

1. Decide: data/API → your own tool (`riya tools new`); screen/hardware/voice → built‑in tool.
2. Write `run()` (or the `_tool(...)`), describe the arguments, set `network`/`changes_system` or the risk.
3. Test: `riya tools run <name> k=v …` (your own) or `pip install -e . && systemctl --user restart riya` (built‑in).
4. Approve its first real run when RIYA asks, and say it or let the agent use it.

# Model-driven tool calling — design spec

Date: 2026-08-14
Status: approved for implementation

## Problem

`riya chat` talks to the local model (Qwen2.5-0.5B-Instruct, via
`ChatService`/`LlamaCppBackend`) but the model can never act — asked
"can you close VS Code for me?" it can only say it can't help. The only
way to invoke a RIYA tool today is the literal, human-typed `!tool
<name> <args>` prefix (`ChatService._maybe_run_tool`).

Separately, v0.8 already built a full tool framework (`riya/tools/`:
`Tool`, `ToolRegistry`, `ToolExecutor`, `SafetyPolicy`/`PermissionPolicy`/
`ApprovalStore`/risk detection, `ToolAPI`) and a set of built-in OS tools
(`riya/tools/builtin/`: application launch/open, process list/kill,
system info, filesystem, shell, network, package, workspace, memory) —
but nothing registers any of them by default, and nothing lets the model
itself decide to call one.

## Scope

In scope for this pass:
- The model can decide, per turn, whether to call one of a small curated
  set of tools, and do so with confirmation required on every risky
  action.
- Tool set: application control (`app.launch`, `app.open`, `app.exists`,
  `app.which`, and a new `app.close`) and read-only system/process
  inspection (`process.list`, `process.get`, `process.exists`,
  `system.*`). No raw shell tool, no filesystem writes/deletes, no
  network/package/workspace tools.
- Linux only. (RIYA's existing `ProcessTool`/`ApplicationLauncher` are
  already cross-platform-aware; this pass does not add or verify
  macOS/Windows behavior for the new `app.close` piece.)
- Confirmation happens in the interactive `chat` command via a real
  `input()` prompt, wired through the existing `SafetyPolicy(confirm=...)`
  mechanism.

Explicitly out of scope (future passes, same protocol, no rework needed):
- File read/write/delete tools, system settings (volume/display/Wi-Fi),
  network/package/workspace tools reachable by the model.
- A raw shell-command tool reachable by the model.
- macOS/Windows verification.
- Any "remember decision for this session" approval shortcut — every
  risky action is confirmed individually (user's explicit choice).
- A second model call to phrase a natural-language reply after a tool
  runs — v1 uses a fixed templated reply per outcome (ran / declined /
  denied), keeping the number of model calls per turn at exactly one
  (route) or two (route + normal reply when the route is `null`), never
  three.

## Background: why this needs a router, not native tool-calling

Two things were verified live against the actual model before writing
this spec (see chat transcript, 2026-08-14):

1. **Native tool-calling is unreliable for this model.** Passing
   `tools=[...]` into `llama_cpp.Llama.create_chat_completion()` and
   asking it to close VS Code produced a tool-call attempt as plain text
   (`<tool_call>\n{{"name": "close_application", ...}}\n</tool_call>`)
   with malformed JSON (a doubled opening brace) — llama-cpp-python does
   not parse this into a structured `tool_calls` field for this
   model/template. Relying on this would mean writing a bespoke
   regex/JSON-repair parser for a small model's inconsistent output.

2. **Grammar-constrained decoding fixes syntax, not judgment.**
   Constraining output to a JSON schema via `LlamaGrammar.from_json_schema`
   made the JSON reliably well-formed. But asked to route "How are you?"
   — a message with nothing to act on — the model still chose
   `close_application`. At this size, the model cannot be trusted to
   decide *whether* to act, only to *format* a decision once grammar-
   constrained.

Conclusion: build a router that always produces syntactically valid
output (grammar-constrained), and treat every non-null routing decision
as requiring confirmation before it does anything — the confirmation
step is the actual safety boundary, not the model's judgment.

## Architecture

```
user message
  -> ChatService.send() / .stream()
      -> _maybe_run_tool()        (existing !tool literal prefix — unchanged)
      -> _maybe_remember()        (existing remember shortcut — unchanged)
      -> _maybe_route_tool_call() (NEW)
           -> ToolRouter.route(message, available_tools)
                -> grammar-constrained backend.chat() call
                -> returns {"tool": <name>, "arguments": {...}} or None
           -> None: fall through to the normal chat()/stream_chat() path (unchanged)
           -> non-None:
                -> look up Tool in registry; validate arguments against tool.input_schema
                -> invalid lookup/schema: fall through to normal chat path (fail safe)
                -> valid: is_dangerous(tool) and not safety.approvals.is_approved(tool.name)?
                     -> yes: ChatService's own confirm(tool, arguments) callback
                          -> declined: templated "not without your approval" reply, no execution
                          -> approved: safety.approvals.approve(tool.name, once=True)
                     -> SafetyPolicy.check(tool)   (existing, UNMODIFIED — consumes the
                        one-shot approval just granted, or evaluates permissions/risk-ceiling
                        normally if nothing needed confirming)
                          -> denied (permission/risk-ceiling, or confirm was never reached
                             because is_dangerous was false but check() disagrees for some
                             other reason): templated refusal reply, no execution
                          -> permitted: ToolExecutor.execute(tool.name, **arguments)
                               -> templated reply summarizing the ToolResult
      -> record BOTH the user's message and whichever reply was produced
         (existing bug: shortcut paths used to record only the reply —
         already fixed in v0.9.6; this new path must follow the same
         record-both-turns rule from the start)
```

### `riya/ai/router.py` (new)

```python
class ToolRouter:
    def __init__(self, backend, route_fn=None): ...
    def route(self, message: str, tools: list[Tool]) -> dict | None: ...
```

- `route_fn` is an injectable override: `route_fn(message, tools) -> dict
  | None`. When not given, `route()` builds a JSON schema from the given
  tools' names and `input_schema`s, constructs a `LlamaGrammar`, and
  calls `backend.chat()` with it. This is the same injection pattern
  `MockModelBackend` already uses for `ChatService` — it is what makes
  the router unit-testable without a real model.
- The schema's `tool` property is an enum of the given tools' names plus
  `null`(via `"tool": {"type": ["string", "null"], "enum": [...names,
  null]}`); `arguments` is an open object (per-tool argument validation
  happens after routing, against that specific tool's `input_schema`, not
  inside the router's own schema).
- Any exception during the routing call (backend error, grammar
  construction failure, JSON parse failure) is caught inside `route()`
  and treated as `None` — routing failure always fails safe to normal
  conversation, never raises out of `ChatService`.

### `riya/tools/builtin/application.py` (extended)

New method on the existing `ApplicationLauncher`:

```python
def close(self, name: str, force: bool = False) -> dict:
    """Close running application(s) whose process name contains `name`
    (case-insensitive substring match). Returns which processes were
    matched and whether each termination signal was sent."""
```

Matching reuses `psutil.process_iter(["pid", "name"])` (already imported
in `process.py`'s `ProcessTool.list`); termination reuses the same
`os.kill(pid, SIGTERM/SIGKILL)` logic as `ProcessTool.kill`. Registered as
a new `Tool` (`app.close`) alongside the existing four in
`create_application_tools()`, `risk: "dangerous"`, `capabilities:
["kill", "execute"]` — same shape as the existing entries in that file.
A name matching zero processes returns an empty match list (not an
error); matching multiple processes closes all of them and reports each.

### `riya/ai/chat.py` (extended)

- `ChatService.__init__` gains `router: ToolRouter | None = None`,
  `safety: SafetyPolicy | None = None`, and `confirm:
  Callable[[Tool, dict], bool] | None = None` (all default to `None` — a
  `ChatService` with none of these configured behaves exactly as it does
  today, so this is additive, not a breaking change to existing tests).
  `confirm` is deliberately a separate constructor parameter from
  `safety`/`SafetyPolicy.confirm`: `SafetyPolicy.check(tool)` is existing,
  tested code with an 11-call-site-pinned single-argument `confirm(tool)`
  shape (`tests/tools/test_v0815_confirmation.py`) and is **not modified**
  by this feature. `ChatService`'s own `confirm(tool, arguments)` is a
  different, argument-aware callback that only this feature uses.
- `_maybe_route_tool_call(message) -> str | None` implements the flow
  above:
  1. Route. `None` → return `None` (caller falls through to normal chat).
  2. Look up the tool and validate `arguments` against its
     `input_schema`; either failing → return `None` (fall through).
  3. If `is_dangerous(tool)` (existing `riya.tools.safety.is_dangerous`)
     and `not self.safety.approvals.is_approved(tool.name)`: call
     `self.confirm(tool, arguments)`. Declined → templated decline reply.
     Approved → `self.safety.approvals.approve(tool.name, once=True)`.
  4. Call `self.safety.check(tool)` (existing, unmodified). This either
     consumes the one-shot approval just granted in step 3, or evaluates
     permissions/risk-ceiling directly if step 3 didn't apply (e.g. a
     non-dangerous tool that's still blocklisted). A denial here →
     templated denial reply with `SafetyPolicy`'s own reason string.
  5. Permitted → `ToolExecutor.execute(tool.name, **arguments)` →
     templated reply summarizing the `ToolResult`.
  If `self.safety` or `self.confirm` is `None` (no safety configured),
  step 3/4 has nothing to gate on — treat as: no safety configured means
  no tool execution via this path, fall through to `None` (fail safe;
  routing without a safety policy is not a supported configuration).
  Templated replies (exact wording finalized during implementation, not
  prescribed here — tests assert on structure/outcome, not literal text):
  - executed: something conveying success and the `ToolResult.value`
  - declined by user: something conveying nothing happened, by choice
  - denied by policy: something conveying nothing happened, with
    `SafetyPolicy`'s denial reason

### `riya/commands/chat.py` (extended)

`ChatCommand` builds its `ChatService` with a real `confirm` callback:
prints the tool name and arguments and reads a y/N `input()` line. This
callback lives only in the interactive command — never hardcoded inside
`ChatService` itself, which must stay confirmable-by-injection for tests
(a fake `confirm` returning `True`/`False` deterministically, per Testing
strategy below).

### Default tool registration

`riya/ai/api.py`'s `get_tool_service()` (or equivalent construction path
used by `get_chat_service()`) registers exactly:
`app.launch`, `app.open`, `app.exists`, `app.which`, `app.close`,
`process.list`, `process.get`, `process.exists`, and the `system.*`
tools from `create_system_info_tools()`. Not `process.kill` directly
(only reachable via `app.close`, which resolves names instead of
exposing raw PIDs to the router), not `shell.*`, not
`filesystem.*`/`network.*`/`package.*`/`workspace.*`.

## Data flow example

```
User: can you close vs code

1. _maybe_run_tool / _maybe_remember: no match, fall through
2. router.route("can you close vs code", [app.launch, app.open, ...,
   app.close, process.list, ...])
   -> {"tool": "app.close", "arguments": {"name": "code"}}
3. registry.get("app.close") found; arguments validate against its
   input_schema
4. is_dangerous(app.close tool) is True, safety.approvals.is_approved(
   "app.close") is False -> ChatService calls its own
   confirm(tool, {"name": "code"})
5. chat command prints: "Allow app.close(name='code')? [y/N]"
6. user types y -> confirm returns True
7. ChatService calls safety.approvals.approve("app.close", once=True)
8. ChatService calls safety.check(app.close tool) -> consumes that
   one-shot approval, returns None (permitted) — SafetyPolicy.check
   itself is untouched by this feature
9. ToolExecutor.execute("app.close", name="code") -> ToolResult.ok(
   {"matched": [{"pid": 12345, "name": "code", "terminated": true}]})
10. ChatService replies: "Done — closed 1 process matching 'code'."
11. Both the user's message and this reply are recorded in
    conversation history.
```

## Error handling

| Condition | Behavior |
|---|---|
| Router call raises (backend error, grammar build failure) | Caught inside `route()`, returns `None` — falls through to normal chat |
| Router returns a tool name not in the registry | Treated as `None` by `_maybe_route_tool_call` — falls through to normal chat |
| Router's arguments fail schema validation for the named tool | Same — falls through to normal chat, never executed with guessed/invalid arguments |
| `SafetyPolicy` denies (permission/risk-ceiling) | Templated denial reply, no execution, no exception |
| User declines confirmation | Templated decline reply, no execution — this is a normal turn, not an error |
| Tool execution itself raises | Already handled by `ToolExecutor` (catches into `ToolResult.failure`); the reply becomes a templated failure summary |

## Testing strategy

- `riya/ai/router.py`: unit tests inject `route_fn` directly — no real
  model. Cover: valid tool decision, `null` decision, an injected `route_fn`
  raising (asserts `route()` swallows it and returns `None`).
- `ChatService`: extend `MockModelBackend`-based tests with an injected
  fake `ToolRouter`/`route_fn`, a real `SafetyPolicy` (no changes needed
  there — it's exercised as-is), and a fake `confirm` callable (returns
  `True`/`False` deterministically, and records the `(tool, arguments)`
  it was called with, to assert the arguments are actually visible to
  it). Cover: tool executes and reply is recorded correctly, user
  declines via `confirm` returning `False`, `SafetyPolicy` denies via
  its own permission/risk-ceiling logic (e.g. a blocklisted tool name —
  `confirm` must not even be called in this case), a non-dangerous
  routed tool executes without ever calling `confirm`, router returns an
  unknown tool name (falls through), router returns invalid arguments
  (falls through), no `safety`/`confirm` configured on `ChatService`
  (falls through, tool never executes), and — same class of regression
  already fixed once in v0.9.6 — both the user's message and the
  resulting reply land in conversation history for every one of these
  branches.
- `app.close`: real test, no mocking of `psutil`/OS calls — spawn a
  real short-lived subprocess (e.g. `sleep 30` via `subprocess.Popen`)
  with a distinctive, greppable name, call `close()` with a substring of
  that name, assert the process is gone (`psutil.pid_exists`) and the
  returned match list is correct. Also cover: no match (empty list, not
  an error), and matching an unrelated running process is not affected.
- One opt-in real-model smoke test (`@pytest.mark.skipif` on the same
  `models/storage/qwen2.5-0.5b-instruct-q4_k_m.gguf` fixture path used by
  `tests/ai/test_inference.py`): route a handful of representative
  messages (an app-close request, a pure-conversation message) against
  the real model and assert only that routing completes without raising
  and returns a well-formed result (`None` or a dict with `tool`/
  `arguments` keys) — not that the model's judgment is correct, since
  that is exactly the property this spec already established is
  unreliable at this model size.

## Process note (from the user, applies to implementation)

Each implementation task ships as its own commit, tag, and CHANGELOG
entry together — not batched at the end — matching the pattern already
used for the v0.7/v0.8 milestone work in this repo. No `Co-Authored-By:
Claude` on any commit.

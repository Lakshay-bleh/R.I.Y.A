# AI

How RIYA talks to a local model: the layers between a typed message and a
generated response, the backend contract, configuration, memory, tools, and
the CLI surface. See `docs/Model.md` for the Model/ModelConfig/ModelRegistry/
ModelManager concepts and the model lifecycle, and `docs/Memory.md` for the
memory record format and ranking. This document does not repeat those.

## Layers

```
CLI command (ai / model / chat / memory)
        |
   ChatService                 (riya/ai/chat.py)
        |
   Conversation.to_messages()  (riya/ai/conversation.py)
        |
   + memory recall              (riya/ai/memory_integration.py)
        |
   ContextManager.trim_messages() (riya/ai/context.py)
        |
   ModelManager.chat/stream_chat  (riya/ai/manager.py)
        |
   ModelBackend                  (riya/ai/backend.py)
        |
   LlamaCppBackend                (riya/ai/backends/llama_cpp.py)
        |
   llama_cpp.Llama.create_chat_completion()
```

`ChatService.send()` / `ChatService.stream()`:

1. Reject an empty/whitespace message (`ValueError`).
2. If the message starts with `!tool ` (see Tool integration below), run the
   tool instead of the model, record both the user's message and the tool's
   result in `self.conversation`, and return the result directly.
3. If the message is a `remember that ...` / `remember: ...` shortcut (see
   Memory integration below), store it, record both the user's message and
   the canned confirmation in `self.conversation`, and return the
   confirmation directly.
4. Otherwise append the message to `self.conversation` as a `user` message.
5. Build the message list: `Conversation.to_messages()`, then (if memory is
   configured) recall up to 3 memories and insert them as one additional
   `system` message — after any existing system message(s), so a
   persona/instruction prompt still comes first — then
   `ContextManager.trim_messages()` drops the oldest non-system turns until
   the list fits the context budget.
6. Call `ModelManager.chat()` (or `.stream_chat()`), append the reply to the
   conversation as an `assistant` message, and return/yield it.

Every shortcut path (tool, remember) records **both** turns — the user's
original message and the assistant's reply — before returning. Earlier only
the reply was recorded, so a later turn's `to_messages()` would have two
`assistant` messages back to back with no `user` message between them and
would silently lose what the user actually typed.

`Conversation.to_messages()` returns the raw `[{"role": ..., "content":
...}]` list; role rendering and turn-boundary tokens are the model's own
chat template's job, applied by `llama_cpp.Llama.create_chat_completion()`
(read from the GGUF's embedded `tokenizer.chat_template` metadata). RIYA does
not hand-build a prompt string for chat.
`Conversation.to_prompt()` still exists (and is still tested) as a flat
`System: ...` / `User: ...` / `Assistant: ...` text renderer, but nothing in
the chat path uses it anymore — an earlier version fed exactly that flat
text into a raw completion call, which meant an instruction-tuned model
(never trained on that format) had no reliable signal for when its turn
ended and would run to `max_tokens` every time instead of stopping. See
`GenerationConfig.stop`/`repeat_penalty` below for the raw-completion-side
half of that fix; the chat-template switch is what actually fixed
turn-ending for `ChatService`.

## Backend API

`ModelBackend` (`riya/ai/backend.py`) is an ABC with six methods every
backend must implement:

| Method | Signature | Purpose |
|---|---|---|
| `load` | `load(model: Model) -> None` | Load a model into the backend |
| `unload` | `unload() -> None` | Release it |
| `is_loaded` | `is_loaded() -> bool` | Query state |
| `generate` | `generate(prompt: str, config: GenerationConfig) -> ModelResponse` | One-shot raw-text completion |
| `stream` | `stream(prompt: str, config: GenerationConfig) -> Iterator[str]` | Token-by-token raw-text completion |
| `chat` | `chat(messages: list[dict], config: GenerationConfig) -> ModelResponse` | One-shot chat-template completion |
| `stream_chat` | `stream_chat(messages: list[dict], config: GenerationConfig) -> Iterator[str]` | Token-by-token chat-template completion |

`generate`/`stream` take a plain string and are a generic low-level
completion API with no notion of turns or roles. `chat`/`stream_chat` take a
`[{"role": ..., "content": ...}]` list and are what `ChatService` actually
calls — the model's own chat template decides formatting and where a turn
ends, instead of RIYA guessing at one.

`LlamaCppBackend` (`riya/ai/backends/llama_cpp.py`) is the only
implementation. It wraps `llama_cpp.Llama`:

- `load()`: if a model is already loaded it unloads first, then constructs
  `Llama(model_path=model.path, n_ctx=model.context_length,
  n_gpu_layers=config.gpu_layers, n_batch=config.batch_size, verbose=False)`,
  plus `n_threads=config.threads` if set. `config` here is a
  `riya.ai.model_config.ModelConfig` (see Configuration).
- `generate()`/`stream()` call `llama_cpp.Llama.__call__` (raw completion) on
  `prompt`; `chat()`/`stream_chat()` call `Llama.create_chat_completion()` on
  `messages`, which renders them with the template embedded in the GGUF. All
  four raise `RuntimeError("No model loaded")` if nothing is loaded, and
  `ValueError` for an empty prompt/message list. All four pass
  `stop=list(config.stop)` and `repeat_penalty=config.repeat_penalty` through
  to llama.cpp — `stop` defaults to `()` (llama-cpp-python's own default) and
  `repeat_penalty` to `1.1` (llama.cpp's CLI default; llama-cpp-python's own
  default is `1.0`, i.e. off, which let small models fall into repetition
  loops). The non-streaming calls return a `ModelResponse` (`text`,
  `prompt_tokens`, `completion_tokens`, `finish_reason` — pulled from
  `response["usage"]` when present); the streaming calls yield each chunk's
  text (`chat`/`generate`) or delta content (`stream_chat`).
- Tokenization is delegated to `llama_cpp.Llama` itself — there is no
  explicit `tokenize()` call on the backend. A separate, unrelated word
  tokenizer lives in `riya/ai/tokenizer.py` (regex `\w+|[^\s\w]`) and is used
  only for context-budget accounting (`count_tokens`, `truncate`), not for
  anything sent to the model.

`riya/ai/testing.py` provides `MockModelBackend`, a same-shaped in-memory
backend used throughout the test suite. `generate`/`chat` return
`"Mock response to: {prompt}"` / `"Mock response to: {messages[-1]['content']}"`;
`stream`/`stream_chat` yield the same text as one chunk.

`ModelManager` (`riya/ai/manager.py`) sits between `ChatService` and the
backend and owns the loaded-model lifecycle (see `docs/Model.md`). Its
`generate()`/`stream()`/`chat()`/`stream_chat()` all raise
`RuntimeError("No model loaded")` if `active_model` is `None`, and default to
`GenerationConfig()` if no config is passed.

## Configuration

There are, confusingly, **three** separate config dataclasses in play:

1. **`riya.ai.generation.GenerationConfig`** (frozen) — the per-call sampling
   settings actually threaded through `ModelManager`'s four call methods into
   the backend: `temperature` (default 0.7, must be `>= 0`), `max_tokens`
   (default 512, must be `> 0`), `top_p` (default 0.9, must be in `(0, 1]`),
   `stop` (default `()`, a tuple of text sequences that end generation early
   — normalized from any given sequence, but a bare string is rejected since
   iterating it character-by-character would silently turn `"STOP"` into
   five one-character stop sequences), `repeat_penalty` (default `1.1`, must
   be `> 0`). Validated in `__post_init__`; invalid values raise `ValueError`
   (or `TypeError` for a bare string `stop`) immediately at construction.
2. **`riya.ai.model_config.ModelConfig`** (frozen) — backend/hardware
   settings passed to `LlamaCppBackend(config=...)`: `context_length`
   (default 2048), `gpu_layers` (default 0, i.e. CPU-only unless raised),
   `threads` (default `None`, meaning llama.cpp picks), `batch_size`
   (default 512). Also validated in `__post_init__`.
3. **`riya.ai.config.ModelConfig`** — the one re-exported as `ModelConfig`
   from `riya.ai` (`__init__.py`) and matching the shape described in
   `docs/Model.md` (`temperature`, `max_tokens`, `context_length`, `top_p`,
   `streaming`). It is a plain unvalidated dataclass, passed to
   `ChatService(settings=...)`. `riya.ai.api.get_chat_service()` constructs
   one and passes it in. `ChatService._default_generation_config()` reads
   its `temperature`/`max_tokens`/`top_p` to build a `GenerationConfig`
   whenever a call doesn't pass an explicit one, and its `context_length`
   sizes the default `ContextManager` when no `context` is passed in
   explicitly. So this config type is now live in the runtime path — it
   sets defaults, but an explicit `GenerationConfig` argument to
   `send()`/`stream()` still overrides it per call.

There is no config file or environment-variable loading for any of these —
values are set by passing constructor/call arguments in Python. `ChatService`
methods accept an optional `GenerationConfig` per call, which takes
precedence over `settings`; nothing in the `ai`, `chat`, or `model` CLI
commands currently exposes flags to set temperature, top_p, or max_tokens
from the shell — only the `settings` defaults passed at construction apply.

`streaming` as a boolean toggle (present in `config.py`'s `ModelConfig`) is
still not read anywhere — which mode runs is simply which method the caller
calls (`generate()` vs `stream()`). `commands/chat.py` always calls
`.stream()`.

## Memory integration

`MemoryIntegration` (`riya/ai/memory_integration.py`) wraps a
`riya.memory.manager.MemoryManager` (see `docs/Memory.md`):

- `remember(value, importance=1, tags=None)` stores a memory with
  `memory_type=MemoryType.FACT` (the default; a different `memory_type` can
  be passed to the constructor at build time, but every call through this
  instance uses that one fixed type).
- `recall(query, limit=5)` calls `manager.similar(query, limit=limit)` (see
  Memory's similarity/embedding ranking) and returns a flat `list[str]` of
  memory `.value`s — no ids, scores, or metadata.
- `clear()` and `list(memory_type=None)` pass straight through.

`ChatService` uses `recall()` inside `_build_messages()` with `limit=3`,
querying on the latest user message (not the whole conversation). Recalled
values are inserted as one additional `system` message — `"Relevant
memories:\n- ...\n- ..."` — placed after any existing system message(s) so a
persona/instruction prompt still renders first, before
`ContextManager.trim_messages()` runs. This is the entire "memory into
context" path — there is no separate memory-relevance scoring beyond what
`MemoryManager.similar()`/`rank()` already does, and no memory injected for
`!tool` invocations.

Recall is lexical (see `docs/Memory.md`'s embeddings section): it matches
memories that share words with the query, not memories that mean the same
thing. `"What did I just ask you to remember?"` shares no vocabulary with a
stored `"my favorite color is teal"` and will not recall it via this path —
in practice this matters less than it sounds, since the conversation's own
history (now correctly including the earlier turn — see above) is usually
what actually answers a "what did I just say" question, with memory recall
covering facts from *outside* the current conversation.

`ChatService.remember()` exists as an explicit method (raises
`RuntimeError("Memory integration is not enabled")` if no
`MemoryIntegration` was passed in) for a caller to invoke deliberately.
`send()`/`stream()` also intercept two message prefixes before they reach
the model, via `_maybe_remember()`: a message starting with `remember that `
or `remember:` has the rest of the text stored via `memory.remember(value)`
and returns a canned confirmation (`"Got it, I'll remember that ..."`)
instead of calling the model; an empty value after the prefix raises
`ValueError("Nothing to remember.")`. This is explicit, user-triggered
storage — there is still no automatic path where `ChatService` inspects an
arbitrary reply and decides on its own that it's memory-worthy.

## Tool integration

`ToolService` (`riya/ai/tool_service.py`) is a thin wrapper over
`riya.tools.api.ToolAPI` (the v0.8 tool framework — not documented here):
`register_tool`, `execute_tool`, `list_tools`, `get_tool`. `execute_tool`
returns a `riya.tools.result.ToolResult` with `.success`, `.value`, `.error`.

`riya/ai/tools.py` additionally defines a small standalone `Tool` /
`ToolRegistry` pair (`register`, `find`, `call`) that is independent of the
`riya.tools` framework and of `ToolService` — it is exported from `riya.ai`
but nothing in `ChatService` or the CLI commands uses it.

**The `!tool` prefix below is the explicit, deterministic invocation path** —
distinct from the model-driven routing path described in "Model-driven tool
routing" further down, where the model itself decides whether to call a
tool. `ChatService._maybe_run_tool()` inspects the raw user message
*before* it reaches the model: if the message starts with the literal
prefix `!tool `, the rest is whitespace-split into a tool name and
string arguments (`message.split()` — no quoting, no JSON, no keyword
arguments), `ToolService.execute_tool(name, *args)` runs, and:

- on success, the tool's `result.value` (stringified) is appended to the
  conversation as an `assistant` message and returned/yielded directly —
  the model is never called for that turn.
- on failure, `RuntimeError(result.error or "Tool execution failed.")` is
  raised (propagates out of `send()`/`stream()`).
- `!tool` with no tool name raises `ValueError("Tool invocation requires a
  tool name.")`.

`ChatService.execute_tool(name, *args, **kwargs)` is a second, separate
entry point a caller can use directly (not through a chat message) that
also appends the result to the conversation.

In short: this is a fixed `!tool <name> <args...>` syntax matched against
the user's own input — deterministic and independent of model judgment.
The model-driven counterpart, where the model itself identifies a tool
requirement and generates arguments, is described next.

## Model-driven tool routing

In addition to the `!tool <name> <args>` literal prefix above, the
model itself can decide to call a tool. This is a separate mechanism,
tried after both `_maybe_run_tool` and `_maybe_remember` and before the
normal conversational reply (`riya/ai/chat.py`,
`ChatService._maybe_route_tool_call`).

`riya/ai/router.py`'s `ToolRouter` asks the model a single
grammar-constrained question per turn — "does this message call for one
of the available tools, and if so which one and with what arguments" —
using `LlamaGrammar.from_json_schema` so the answer is always
syntactically valid JSON. This was verified live against the real
model before being built: grammar constraints fix JSON syntax, they do
not fix the model's judgment about *whether* to act (asked to route
"How are you?", the model still chose a tool). Routing failure, an
unrecognized tool name, or, for tools with a real `input_schema` (today,
only `app.close`), arguments that don't validate against it, all fail
safe — `_maybe_route_tool_call` returns `None` and the caller falls
through to a normal reply, exactly as if no tool had been mentioned.
Schema-less tools (the other 15 default-registered tools) accept
whatever arguments the router provides — there is no schema to validate
against, so a mismatch between the router's argument names and the
handler's actual signature is instead caught defensively at dispatch
time, where a `TypeError` also returns `None` rather than raising.

**Confirmation is the actual safety boundary, not routing accuracy.**
Any tool flagged `is_dangerous` (`riya.tools.safety`) requires
confirmation unless already approved. `ChatService`'s `confirm`
constructor parameter is `(tool, arguments, preview=None) -> bool` —
argument-aware, so a real prompt can show *what* will run, not just
which tool. `preview` is a short human-readable string built only for
`app.close` today (see below); every other tool passes `preview=None`.
This is deliberately a different callback from `SafetyPolicy.confirm`,
which is existing, tested code with a pinned single-argument
`confirm(tool)` shape (`tests/tools/test_v0815_confirmation.py`) that
this feature does not modify: on approval, `ChatService` pre-authorizes
a one-shot `ApprovalStore` entry
(`safety.approvals.approve(tool.name, once=True)`) and then executes
through the existing, unmodified `ToolService.execute_tool()` →
`ToolExecutor.execute()` → `SafetyPolicy.check()` path, which consumes
that approval itself. If execution fails before reaching that path (a
disabled tool, an exceeded `max_calls` cap), the one-shot approval was
never consumed — `ChatService` detects this and revokes it immediately,
so a later turn can't skip confirmation on the strength of an approval
that was granted but never spent.

`app.close`'s blast radius (which real processes it will actually
terminate) isn't obvious from its name and arguments alone, so before
asking for confirmation `ChatService` runs it once with `dry_run=True`
and builds a preview string listing the matched processes, passed as
`confirm`'s third argument. This is a narrow special case for the one
tool that currently needs it, not a generic mechanism.

`riya/commands/chat.py`'s interactive `chat` command wires a real
`input()`-based `confirm` that prints the tool name, every argument,
and the preview (when given) before reading a y/N line —
`get_chat_service()` itself (used by non-interactive callers too)
leaves `confirm` unset, so a `ChatService` built without the
interactive command routes but never executes a dangerous tool. The
command scopes its `confirm` assignment to its own `run()` call
(restoring whatever was there before, in a `finally` block) since
`self.chat` may be the process-wide memoized singleton from
`get_chat_service()`, and permanently attaching an `input()`-blocking
callback to it would leak into any other code in the same process that
later calls `get_chat_service()`.

**Default tool set** (`riya/ai/api.py`'s `get_tool_service()`):
`app.launch`, `app.open`, `app.exists`, `app.which`, `app.close`,
`process.list`, `process.get`, `process.exists`, and every `system.*`
tool. Deliberately excluded: `process.kill` directly (only reachable
through `app.close`, which resolves a friendly name to a PID
server-side rather than asking the router to guess one), `shell.*`, and
`filesystem.*`/`network.*`/`package.*`/`workspace.*`. `app.close`
(`riya/tools/builtin/application.py`) is the one new tool this feature
added — a case-insensitive substring match against running process
names (falling back to command lines only when no process name
matches), reusing the same `psutil`/`os.kill` primitives
`process.py`'s `ProcessTool.kill` already uses. It always excludes
RIYA's own process and every one of its ancestors from matching, and
supports `dry_run=True` to preview matches without sending any signal.

This is Linux-only for now — `app.close`'s process matching is
platform-general (`psutil`), but this feature has not been verified on
macOS/Windows.

## CLI commands

Exact commands as registered in `riya/core/registry.py` /
`riya/core/help_data.py` and implemented in `riya/commands/`:

### `ai` (`riya/commands/ai.py`)

```
ai
ai stats
```

Both forms print the same status block (a bare `ai` and `ai stats` behave
identically; any other argument, or more than one argument, prints
`Usage: ai stats`). Output: whether a model is loaded (name/backend/context
length, from `ModelManager.active_model`), CPU usage, memory usage, GPU
usage (or `GPUs: none`), and the count of stored models. Backed by
`riya.ai.api.get_manager()` / `get_storage()` and `riya.ai.resources`.

### `model` (`riya/commands/model.py`)

```
model list
model search <query>
model info <name>
model load <name>
model use <name>
model unload
model remove <name>
model store <path> [name]
model download <url> [name]
model cache <path> <name>
```

- `list` / `search`: read from `ModelStorage.list_models()` (files on disk
  under the storage directory) merged with anything already in the
  in-memory `ModelRegistry`; `search` is a case-insensitive substring match
  over that local set — there is no network/catalog lookup, so despite the
  name it cannot find models that are not already stored or registered
  locally.
- `info`: prints name/path/backend/context length plus
  `ModelService.get_model_metadata()` output (see `ModelMetadata` in
  `riya/ai/metadata.py`: adds `format`, `size`, `exists`).
- `load` / `use`: identical behavior (`use` is an alias). Resolves the model
  from the registry or storage, auto-registers it if only in storage, then
  calls `ModelManager.load(name)`. Failures are caught and printed as
  `Could not load model: {exc}` — the command never raises.
- `unload`: calls `ModelManager.unload()`; failures printed the same way.
- `remove`: calls `ModelService.remove()` (deletes the file, drops cache and
  storage-metadata entries, unregisters from the registry).
- `store`: copies a local file into model storage via
  `ModelService.store_model()` / `ModelStorage.store_from_path()`.
- `download`: fetches a URL into storage via `ModelStorage.store_from_url()`
  (uses `riya.ai.download.download_url`, a thin `urllib.request.urlretrieve`
  wrapper). There is no progress reporting and no post-download
  verification (checksum/format) — a successfully-downloaded non-GGUF file
  is stored without complaint.
- `cache`: copies a local file into the separate cache directory via
  `ModelService.cache_model()` / `ModelCache.put()`.

Every action beyond usage-mismatch prints a message and returns; none of
these raise out to the shell.

### `chat` (`riya/commands/chat.py`)

```
chat
```

No arguments or flags. Starts a `ChatCommand` REPL: `You: ` prompt, streams
the reply token-by-token prefixed with `RIYA: `, supports `/exit` (quit) and
`/clear` (resets `ChatService.clear()`). `Ctrl-D`/`Ctrl-C` on the input
prompt exits cleanly; `Ctrl-C` *during* streaming is caught separately and
prints `Generation interrupted.` without exiting the REPL. Any other
exception raised while streaming a reply is caught per-turn, printed as
`Error: {exc}`, and the loop continues (see `docs/Troubleshooting.md`).

`chat` builds its `ChatService` via `riya.ai.api.get_chat_service()`: it
registers any models already in `ModelStorage` with the shared
`ModelRegistry`, auto-loads the first stored model if none is active yet,
and passes real `MemoryIntegration` and `ToolService` instances plus a
`ModelConfig` (`ai/config.py`) as `settings` — so `!tool <name> <args>` and
`remember that ...` both work from the interactive `chat` command, and
generation defaults (temperature/max_tokens/top_p) come from `settings`
unless a caller passes an explicit `GenerationConfig`. `get_chat_service()`
memoizes the instance (`riya.ai.api._CHAT`); `reset_state()` clears it along
with the other lazily-built singletons.

There is no `riya.ai.factory` module anymore — the earlier hardcoded,
memory/tools-less construction path (`create_chat_service()`, which required
an exact file at `models/qwen2.5-0.5b-instruct-q4_k_m.gguf`) was removed
once `chat` switched to `get_chat_service()`; nothing else referenced it.

### `model` vs `ai` model root

Both `model` and `ai` share global lazily-constructed singletons from
`riya.ai.api` (`get_registry`, `get_storage`, `get_cache`, `get_manager`,
etc.), rooted at `get_model_root()` (defaults to `<cwd>/models`, overridable
with `set_model_root()`). `reset_state()` clears all of them — used
throughout the test suite between tests.

### `memory`

See `docs/Memory.md` for the full command reference (`memory add / list /
show / search / similar / tag / untag / tags / forget / cleanup / count /
clear`, implemented in `riya/commands/memory.py`). It operates on the same
`riya.memory.manager.MemoryManager` type that `MemoryIntegration` wraps, but
through its own separate lazily-built singleton in `riya/commands/memory.py`
(`get_manager()`/`reset_manager()`) — not through `riya.ai.api`.


---

## Cloud backends, tool calling and the agent (v1.0)

`riya.ai.backends.cloud` adds `AnthropicBackend`, `OpenAICompatBackend` (OpenAI,
Groq, OpenRouter, Ollama) and `GeminiBackend`. They implement `ModelBackend`
and add `chat_with_tools(messages, tools, config) -> ToolTurn`, using each
provider's native function calling over plain HTTP (`requests`). Messages use
one neutral format (see `riya/ai/toolturn.py`); each backend converts it.

`riya.ai.providers.resolve_backend()` chooses the backend: explicit setting,
else a cloud key, else running Ollama, else the local GGUF model. The local
backend has no native tool calling, so `riya.agent.adapter.JsonToolBackend`
asks it for one JSON object per turn instead.

`riya.agent.loop.AgentLoop` runs `plan -> call tools -> observe -> verify ->
retry` up to a step budget. Every call goes through `SafetyPolicy`; the loop
supplies the confirmation callback (keyboard, voice or daemon client) or, in
autonomous mode, approves automatically after the never-allowed list
(`riya.tools.never_allowed`) has been checked. Results and decisions go to the
audit log (`riya.agent.audit`). Memory is recalled into the prompt and the
outcome is saved afterwards.


---

## Local-first (v1.1)

`riya.ai.providers.resolve_backend()` now chooses: explicit local setting, then
cloud only if `riya.local.policy.cloud_enabled()` (never when offline), then a
running Ollama (`OllamaBrain`, optionally wrapped in `TieredBrain`), then the
GGUF fallback.

`riya.local.policy` holds the offline guard. `install_guard()` replaces
`socket.connect`, `connect_ex` and `getaddrinfo` with versions that raise
`OfflineError` for anything but loopback; `allow_network()` lifts it inside a
tool the user asked for that declares the `network` capability.

`riya.local.brain.OllamaBrain` calls `/api/chat` with `format=<schema>` where
the schema is an `anyOf` of one object per shortlisted tool
(`{"tool": <name>, "arguments": <that tool's parameters>}`) plus
`{"final": text}`. Replies are validated; an invalid one is sent back with the
reason up to twice. `TieredBrain` picks the planner for the first turn,
verification turns and the final summary, and the fast model otherwise.
`make_judge()` is the local self-check used by `AgentLoop(judge=...)`.

`riya.local.shortlist.shortlist()` ranks tools against the goal (dense
embeddings when available, TF-IDF otherwise, plus a keyword bonus) and keeps
always-on memory tools. `riya.local.index.FileIndex` backs `riya index` and
`riya ask`. `riya.agent.skills` stores and replays skills.


---

## Connectors, approvals and the agent (v1.2)

`riya.connectors` holds the provider spec format (`spec.py`), a compact DSL
(`dsl.py`), the engine that turns a spec into tools (`engine.py`), the OpenAPI
importer (`openapi.py`) and the shipped specs (`catalog/`). `riya.mcpcat` is the MCP
server catalogue and installer. `riya.approvals` stores holds and the change history.

Dangerous tools reach the user in one of two ways: an interactive confirm callback
(the CLI shows the tool's `preview` first), or, when nobody can answer, a hold. A
confirm callback may return a hold id (`Approvals.hold_confirm`); the agent loop then
tells the model the call is waiting for approval and carries on.

Connector tools join the same shortlist as every other tool, so a local model only
sees the few relevant ones for each goal.


---

## Wake word and popup (v1.4)

`riya.wake` is the always-on voice assistant that lives in the daemon.

- `mic.py`: microphone sources that follow the default input (pw-record, parec, arecord, or sounddevice).
- `detector.py`: a loudness gate, then Vosk with a keyword grammar (the wake word, "hey", and look-alike words as decoys). It returns the utterance that contained the wake word.
- `service.py`: the loop that owns the microphone: pause (closes it), reopen after a stall or failure, mute while RIYA speaks, and `Capture`, the voice-activity-based command recorder that starts the instant the wake word is heard.
- `session.py`: the popup state machine (listening, thinking, heard, working, answer, follow-up) with the rules: never act on a fragment or a low-confidence guess, show "I heard" before changes, fast path first, then the agent.
- `intents.py`: the fast path, patterns that run OS tools or open web addresses and a fixed list of apps directly.
- `views/`: the popup windows (`gtk_view.py`, `tk_view.py`), which only talk to the daemon's local API.
- `hotkey.py`, `launcher.py`, `voicelog.py`, `chime.py`, `config.py`, `assistant.py` (wires it all together).

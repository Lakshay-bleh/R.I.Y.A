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
   ChatService              (riya/ai/chat.py)
        |
   Conversation.to_prompt() (riya/ai/conversation.py)
        |
   + memory recall           (riya/ai/memory_integration.py)
        |
   ContextManager.trim()     (riya/ai/context.py)
        |
   ModelManager.generate/stream (riya/ai/manager.py)
        |
   ModelBackend               (riya/ai/backend.py)
        |
   LlamaCppBackend            (riya/ai/backends/llama_cpp.py)
        |
   llama_cpp.Llama
```

`ChatService.send()` / `ChatService.stream()`:

1. Reject an empty/whitespace message (`ValueError`).
2. If the message starts with `!tool ` (see Tool integration below), run the
   tool instead of the model and return its result.
3. Otherwise append the message to `self.conversation` as a `user` message.
4. Build the prompt: `Conversation.to_prompt()`, then (if memory is
   configured) append up to 3 recalled memories as `Memory: <value>` lines,
   then `ContextManager.trim()` the whole thing.
5. Call `ModelManager.generate()` (or `.stream()`), append the reply to the
   conversation as an `assistant` message, and return/yield it.

`Conversation.to_prompt()` renders the whole message list as plain text —
`System: ...` / `User: ...` / `Assistant: ...` lines joined with `\n`. There
is no chat template, no special tokens, no per-model prompt formatting; the
same flat format is sent regardless of which model is loaded.

## Backend API

`ModelBackend` (`riya/ai/backend.py`) is an ABC with four methods every
backend must implement:

| Method | Signature | Purpose |
|---|---|---|
| `load` | `load(model: Model) -> None` | Load a model into the backend |
| `unload` | `unload() -> None` | Release it |
| `is_loaded` | `is_loaded() -> bool` | Query state |
| `generate` | `generate(prompt: str, config: GenerationConfig) -> ModelResponse` | One-shot completion |
| `stream` | `stream(prompt: str, config: GenerationConfig) -> Iterator[str]` | Token-by-token completion |

`LlamaCppBackend` (`riya/ai/backends/llama_cpp.py`) is the only
implementation. It wraps `llama_cpp.Llama`:

- `load()`: if a model is already loaded it unloads first, then constructs
  `Llama(model_path=model.path, n_ctx=model.context_length,
  n_gpu_layers=config.gpu_layers, n_batch=config.batch_size, verbose=False)`,
  plus `n_threads=config.threads` if set. `config` here is a
  `riya.ai.model_config.ModelConfig` (see Configuration).
- `generate()` / `stream()` both raise `RuntimeError("No model loaded")` if
  nothing is loaded, and `ValueError("Prompt cannot be empty")` for a blank
  prompt. `generate()` calls the model with `stream=False` and returns a
  `ModelResponse` (`text`, `prompt_tokens`, `completion_tokens`,
  `finish_reason` — pulled from `response["usage"]` when present).
  `stream()` calls with `stream=True` and yields each chunk's text.
- Tokenization is delegated to `llama_cpp.Llama` itself — there is no
  explicit `tokenize()` call on the backend. A separate, unrelated word
  tokenizer lives in `riya/ai/tokenizer.py` (regex `\w+|[^\s\w]`) and is used
  only for context-budget accounting (`count_tokens`, `truncate`), not for
  anything sent to the model.

`riya/ai/testing.py` provides `MockModelBackend`, a same-shaped in-memory
backend used throughout the test suite (`generate`/`stream` return
`"Mock response to: {prompt}"`).

`ModelManager` (`riya/ai/manager.py`) sits between `ChatService` and the
backend and owns the loaded-model lifecycle (see `docs/Model.md`). Its
`generate()`/`stream()` raise `RuntimeError("No model loaded")` if
`active_model` is `None`, and default to `GenerationConfig()` if no config
is passed.

## Configuration

There are, confusingly, **three** separate config dataclasses in play:

1. **`riya.ai.generation.GenerationConfig`** (frozen) — the per-call sampling
   settings actually threaded through `ModelManager.generate/stream` into
   the backend: `temperature` (default 0.7, must be `>= 0`), `max_tokens`
   (default 512, must be `> 0`), `top_p` (default 0.9, must be in `(0, 1]`).
   Validated in `__post_init__`; invalid values raise `ValueError`
   immediately at construction.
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

`ChatService` uses `recall()` inside `_build_prompt()` with `limit=3`,
appending each recalled value as a line: `Memory: <value>`, appended to the
rendered conversation text before it is trimmed to the context budget. This
is the entire "memory into context" path — there is no separate
memory-relevance scoring beyond what `MemoryManager.similar()`/`rank()`
already does, and no memory injected for `!tool` invocations.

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

**How a tool actually gets invoked today:** it is not the model deciding to
call a tool. `ChatService._maybe_run_tool()` inspects the raw user message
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

In short: tool definitions, execution, and result-into-context all exist and
are exercised by tests, but "the model identifies a tool requirement and
generates arguments" (an LLM-driven tool call) is not implemented — tool
invocation is a fixed `!tool <name> <args...>` syntax matched against the
user's own input.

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

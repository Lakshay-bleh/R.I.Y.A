# Troubleshooting

What actually happens in the code for each failure mode, and what to do
about it. See `docs/AI.md` for the layers involved and `docs/Model.md` for
the model lifecycle states referenced below.

Two different failure surfaces behave differently, and it matters which one
you're in:

- **CLI commands** (`model load`, `model unload`, `model remove`, `model
  store`, `model download`, `model cache`) each wrap their work in a bare
  `except Exception as exc:` and print `Could not <verb> model: {exc}` —
  they never let an exception reach the shell.
- **Calling the Python API directly** (`ModelManager.load()`,
  `.generate()`, `.stream()`, `ModelRegistry.get()`, etc.) does not catch
  anything — exceptions propagate to your caller, which is what the test
  suite asserts on (e.g. `pytest.raises(KeyError)`,
  `pytest.raises(RuntimeError, match="No model loaded")`).

## Model missing

`ModelRegistry.get(name)` and `.unregister()`/`.remove()` raise
`KeyError(f"Model not found: {name}")` when the name isn't registered.
`ModelManager.load(name)` calls `registry.get(name)` first, so loading an
unknown name raises that `KeyError` before anything else happens — no state
changes, no partial load.

From the shell, `model load <name>` / `model use <name>` don't hit that
`KeyError` directly: `model.py`'s `_resolve_model()` tries the registry
first, then falls back to `ModelStorage.get(name)`. Only if *both* miss do
you see:

```
Model not found: <name>
```

(printed, command returns — no traceback). `model info <name>` and `model
remove <name>` behave the same way at the resolution step (`remove` funnels
through `ModelService.remove()`, which raises `FileNotFoundError` if neither
the registry, the cache, nor storage has the name; the CLI catches that and
prints `Could not remove model: <name not found message>`).

**What to do:** run `model list` to see what's actually registered/stored,
or `model store <path>` / `model download <url>` to add it first.

## Invalid model / model loading failure

These two are not distinguished anywhere in the code — same path, same
message shape. Once a name resolves to a `Model`, `ModelManager.load()`
does:

```python
model.status = LOADING
try:
    self.backend.load(model)      # LlamaCppBackend.load()
except Exception:
    model.status = AVAILABLE      # reverted, not stuck at LOADING
    raise
model.status = LOADED
```

`LlamaCppBackend.load()` constructs `llama_cpp.Llama(model_path=model.path,
n_ctx=..., n_gpu_layers=..., n_batch=..., verbose=False)`. Whatever that
constructor raises for a bad path, a truncated file, or a file that isn't a
valid GGUF (RIYA never checks the format before handing it to `llama_cpp`;
see `docs/Hardware.md` — `model store`/`model cache` copy any file
unvalidated) is whatever you get: RIYA does not catch it, normalize it, or
add a RIYA-specific exception type. `ModelManager.load()` just re-raises it
after resetting `model.status`.

From the shell, `model load <name>` catches that generic exception and
prints:

```
Could not load model: <whatever llama_cpp / Python raised>
```

**What to do:** check the path with `model info <name>` (shows `exists` and
`size` from `ModelMetadata`), confirm the file is actually a `.gguf` model
(not an `.txt`/partial download — `model download` does no post-download
verification), and re-download/re-store it if `size` looks wrong or `exists`
is `False`.

## Out of memory

There is no OOM-specific handling anywhere in `riya/ai/` — no catch for a
memory-allocation failure, no retry with a smaller context or fewer GPU
layers, no distinct message. If `llama_cpp.Llama(...)` raises a catchable
Python exception when it can't allocate enough RAM/VRAM for the requested
`n_ctx`/`n_gpu_layers`, it falls into the same generic path as "model
loading failure" above (`Could not load model: {exc}` from the CLI, or an
uncaught exception from the API). If the allocation instead triggers the
OS's own OOM killer, the process is terminated outright — nothing in RIYA
can catch or recover from that, since it never reaches Python's exception
handling.

**What to do:** lower `context_length` on the `Model` / the backend
`ModelConfig`, set `gpu_layers=0` to stay off the GPU, use a smaller/more
quantized `.gguf`, or free RAM/VRAM before loading. Check `ai stats` for
current memory and (if available) GPU memory before loading a large model.

## GPU unavailable

`riya.ai.api.get_backend()` calls `has_gpu()` once, when it first
constructs the shared `LlamaCppBackend`, and sets `gpu_layers=-1` (offload
everything) if a GPU was detected, `0` otherwise — this is the one place in
the load path that consults detection automatically (see
`docs/Hardware.md`). A `LlamaCppBackend` built any other way (directly, or
via a test) still just uses whatever `ModelConfig.gpu_layers` you pass it
(default `0`), with no detection involved.

Separately, `LlamaCppBackend.load()` itself now has a runtime fallback: if
`self.config.gpu_layers != 0` and constructing `Llama(...)` raises any
exception, it retries once with `n_gpu_layers=0` before giving up. So a
GPU-configured load that fails at construction time (no CUDA GPU present,
wrong `llama-cpp-python` build, driver issue, etc.) transparently falls
back to CPU rather than failing the whole `load()` call — you only see an
error if the CPU retry *also* fails. If `gpu_layers` is already `0`, there
is nothing to fall back to and the exception propagates immediately.

Also note detection itself is NVIDIA-only (`torch.cuda` or `nvidia-smi`) —
see `docs/Hardware.md`. A non-NVIDIA GPU (AMD/ROCm, Apple Metal) reports as
"no GPU" by `has_gpu()`/`detect_gpus()` even if `llama-cpp-python` was built
to use it — `get_backend()` would pick `gpu_layers=0` for such a machine,
so no fallback is needed (nothing was attempted on the GPU).

**What to do:** if you're using `get_backend()`/`get_chat_service()` (i.e.
the `ai`/`model`/`chat` commands), GPU selection and CPU fallback are
automatic — a failed GPU load quietly retries on CPU. If you're
constructing `LlamaCppBackend`/`ModelConfig` yourself with `gpu_layers > 0`
and want the same safety net, you already have it (the fallback lives in
`load()`); a `gpu_layers=0` config simply has no GPU attempt to fall back
from.

## Context overflow

This is not an exception path at all — it's silent truncation.
`ContextManager.trim_messages(messages)` (`riya/ai/context.py`, default
`max_tokens=2048`) is called on the fully-assembled message list
(conversation + a recalled-memories system message, if any) inside
`ChatService._build_messages()` before every `chat`/`stream_chat` call.
System messages are never dropped; if the word-based token count (see
`riya/ai/tokenizer.py` — a regex tokenizer, *not* the model's real
tokenizer) still exceeds `max_tokens` with only system messages left, the
oldest **non-system** turns are dropped one at a time until it fits — a
long-enough conversation can silently lose its earliest turns, but not its
system/memory context.

Because RIYA's own token count and llama.cpp's real (BPE) token count for
the same text are different, a message list that RIYA judges "under budget"
can still exceed the model's actual `n_ctx` once the chat template expands
it. In that case `llama_cpp` raises its own error during
`chat()`/`stream_chat()`, which is not caught anywhere special — it's an
uncaught exception from the backend (see Backend failure, below).

**What to do:** if replies start losing earlier context, that's
`ContextManager` doing its job (dropping the oldest turns) — lower
`GenerationConfig.max_tokens` to leave more room for context, or raise the
model's `context_length` if the model and hardware support it. If you see
an actual exception rather than silent context loss, that's the model's own
context limit being hit despite RIYA's estimate — see Backend failure.

## Backend failure (during generation)

`LlamaCppBackend.chat()`/`.stream_chat()` (and the lower-level
`.generate()`/`.stream()`) explicitly raise:

- `RuntimeError("No model loaded")` if called with nothing loaded (also
  raised earlier, at the same message, by the matching `ModelManager`
  method if `active_model is None`).
- `ValueError` for an empty prompt or an empty message list.

Any other failure during actual inference (a `llama_cpp` internal error, a
context-limit error per above, etc.) is not caught by RIYA at all — it
propagates straight up through `ModelManager` and `ChatService`.

In the interactive `chat` command, this is where recovery actually happens:
each turn's `for chunk in self.chat.stream(message): ...` is wrapped in
`except Exception as exc: print(f"Error: {exc}")`, so a failed turn prints
the error and the REPL loop continues — you can keep typing. But note the
failed user message was already appended to the conversation (`send()`/
`stream()` call `conversation.add_user(message)` *before* calling the
model), so it stays in history without a matching assistant reply, and gets
included in the next turn's prompt.

Programmatic callers of `ChatService`/`ModelManager` get no such catch —
the exception is theirs to handle.

**What to do:** in `chat`, just try again or `/clear` to reset the
conversation if a dangling failed turn is polluting context. Programmatically,
wrap `generate()`/`stream()` calls yourself.

## Recovery behavior

What's actually implemented, and what isn't:

- **Graceful model unload — implemented.** `ModelManager.load()` unloads
  any currently-active model (`self.unload()`) before attempting to load a
  new one, and `unload()` itself uses `try/finally` so `status`/
  `active_model` are reset to `AVAILABLE`/`None` even if
  `backend.unload()` raises. If the *new* load then fails, the previous
  model is already gone and is not automatically reloaded — you're left
  with no model loaded, not reverted to the old one.
- **Backend restart — implemented as an explicit call.**
  `ModelManager.restart()` unloads and reloads the currently active model
  by name (`RuntimeError("No model loaded")` if nothing is active). It is
  not invoked automatically on a failure anywhere — nothing catches a
  backend error and calls `restart()` for you; a caller (or a future `ai`/
  `model` command) has to call it deliberately.
- **Fallback to CPU — implemented at the backend level.**
  `LlamaCppBackend.load()` retries once with `n_gpu_layers=0` if the
  initial `Llama(...)` construction raises and `gpu_layers != 0` — see "GPU
  unavailable" above. This is a real runtime fallback, not just a static
  default, though it only covers the *load* path (a GPU failure mid-
  generation, after a successful load, is not caught or retried).
- **Clean interruption — implemented at the input prompt and mid-stream.**
  `ChatCommand.run()` catches `EOFError`/`KeyboardInterrupt` around
  `input("You: ")` and exits cleanly. A `KeyboardInterrupt` raised *during*
  token streaming is now caught by a dedicated `except KeyboardInterrupt:`
  around the `for chunk in self.chat.stream(message):` loop (checked before
  the general `except Exception:`, since `KeyboardInterrupt` is a
  `BaseException` and wouldn't be caught by that clause) — it prints
  `Generation interrupted.` and returns to the `You:` prompt rather than
  crashing the REPL. Note the partial reply is discarded either way:
  `ChatService.stream()` only calls `conversation.add_assistant(...)` after
  the loop finishes normally, so an interrupted turn leaves no assistant
  message in history (the user's message from that turn is still recorded,
  same as any other backend failure — see "Backend failure" above).

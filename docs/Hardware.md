# Hardware

CPU/GPU detection, resource monitoring, performance metrics, and what model
formats/backends RIYA actually supports. See `docs/Model.md` for the model
lifecycle and `docs/AI.md` for how these pieces fit into a chat turn.

## CPU detection

`detect_hardware()` (`riya/ai/hardware.py`) returns a frozen `HardwareInfo`:

| Field | Source |
|---|---|
| `system` | `platform.system()` |
| `cpu_count` | `os.cpu_count() or 1` |
| `gpu_available` | `torch.cuda.is_available()` if `torch` importable, else `False` |

That's the entire CPU "capabilities" surface — there is no CPU feature
detection (AVX/AVX2/etc.), no core-speed or cache-size probing, and no
attempt to size thread counts from `cpu_count`. `LlamaCppBackend` leaves
`n_threads` unset (`None`, meaning llama.cpp's own default) unless a
`riya.ai.model_config.ModelConfig(threads=...)` is passed explicitly.

## GPU detection

`detect_gpus()` (`riya/ai/hardware.py`) returns `list[dict]`, each
`{"name": str, "memory_mb": int, "util_percent": int}`:

1. Tries `torch.cuda`: if available, iterates `torch.cuda.device_count()`
   and reads `torch.cuda.get_device_properties(i)` for `name` and
   `total_memory` (converted to MiB); `util_percent` is always `0` on this
   path (torch doesn't expose live utilization here).
2. Falls back to `nvidia-smi` if `shutil.which("nvidia-smi")` finds it:
   `nvidia-smi --query-gpu=name,memory.total,utilization.gpu
   --format=csv,noheader,nounits`, parsed line by line. Unparseable rows
   fall back to `memory=0, util=0` rather than being dropped.
3. Otherwise returns `[]`.

`has_gpu()` is just `len(detect_gpus()) > 0`.

This means: **detection is NVIDIA-only.** There is no AMD (ROCm), Apple
Metal/MPS, or Intel GPU path — a machine with a non-NVIDIA GPU (including
Apple Silicon) reports `gpu_available=False` / `has_gpu()=False` /
`detect_gpus()=[]`, even though llama.cpp itself may support that hardware
through its own build flags. VRAM comes only from `total_memory`
(torch path) or `memory.total` (nvidia-smi path) — there is no free/used
VRAM breakdown, only total capacity, and no query at all for non-NVIDIA
memory.

`riya.ai.api.get_backend()` (the singleton `LlamaCppBackend` used by
`get_chat_service()`/`ai`/`model`/`chat`) calls `has_gpu()` once when first
constructing the backend: `gpu_layers=-1` (llama.cpp's "offload all layers"
sentinel) if a GPU is detected, else `gpu_layers=0`. A `LlamaCppBackend`
constructed directly (e.g. in tests, or the old `ai/factory.py` path) still
defaults to `ModelConfig.gpu_layers=0` and is unaffected — the hardware
check only happens in `get_backend()`'s construction, not in
`ModelConfig`'s own default or in `LlamaCppBackend.load()` itself.

## Resource monitoring

`riya/ai/resources.py`, all backed by `psutil` when installed, with manual
`/proc`-based fallbacks on import failure:

- `cpu_percent(interval=0.1)`: `psutil.cpu_percent(interval=...)`, or falls
  back to `os.getloadavg()[0] / cpu_count * 100`.
- `memory_usage()`: `{"total", "used", "percent"}` in MiB/percent, from
  `psutil.virtual_memory()`, or falls back to parsing `/proc/meminfo`
  (`MemTotal` minus `MemFree + Buffers + Cached`). Returns
  `{"total": 0.0, "used": 0.0, "percent": 0.0}` if even that fails (no
  exception raised).
- `gpu_utilization()`: `None` if `detect_gpus()` is empty, else
  `{"count": n, "gpus": [...]}` (the same list `detect_gpus()` returned —
  so "utilization" here is whatever `detect_gpus()` produced: `0` on the
  torch path, real numbers on the nvidia-smi path).

There is no VRAM-*used* monitoring distinct from the GPU's reported total —
only `gpu_utilization()`'s `util_percent` per GPU, and only via nvidia-smi.

`riya/ai/resources.py` also defines a `ResourceSnapshot` dataclass
(`cpu_count`, `memory_available`) and a `snapshot()` helper at the bottom of
the file, built the same way (`psutil.virtual_memory().available` or
`None`). Nothing in the codebase calls `snapshot()`. (An earlier
near-duplicate, broken `snapshot()`/`ResourceSnapshot` fragment that used to
be appended to `riya/ai/metrics.py` — referencing `os` and
`ResourceSnapshot` without importing either, which would have raised
`NameError` if ever called — has been removed; `metrics.py` now only
defines `Metrics`/`DEFAULT_METRICS`.)

The `ai stats` command (`riya/commands/ai.py`) is the only consumer of this
module: it prints `cpu_percent()`, `memory_usage()`, and
`gpu_utilization()`.

## Performance metrics

`riya/ai/metrics.py` defines a generic `Metrics` class — not
inference-specific:

- `incr(key, amount=1)` / `get_counter(key)`: plain named counters.
- `time(key)`: a context manager that appends elapsed seconds
  (`time.perf_counter()` delta) to `timings[key]` on exit.
- `get_timings(key)`: returns the recorded list for a key.
- `DEFAULT_METRICS`: one module-level shared `Metrics()` instance.

`LlamaCppBackend` now records into `DEFAULT_METRICS`:

- `load()` wraps the `Llama(...)` construction (including the CPU-fallback
  retry, see `docs/Troubleshooting.md`) in `DEFAULT_METRICS.time("model_load")`.
- `generate()` wraps the call in `DEFAULT_METRICS.time("inference")` and,
  when the backend's `usage` dict provides them, increments
  `prompt_tokens`/`generated_tokens` counters by the reported counts.
- `stream()` wraps the whole chunk-iteration in
  `DEFAULT_METRICS.time("inference")` and increments `generated_tokens` by
  one per non-empty chunk yielded (each streamed chunk is one token from
  `llama_cpp`).

`ai stats` (`riya/commands/ai.py`) prints a "Performance" section built from
these: the last recorded `model_load` time, the running `prompt_tokens`/
`generated_tokens` counters, the last `inference` timing, and tokens/sec
computed as `generated_tokens / sum(inference timings)`. Metrics are
process-lifetime cumulative (module-level `DEFAULT_METRICS`, not
per-session or reset between `chat` turns) — `reset_state()` does not clear
them.

## Supported models

Format support is narrow and consistent everywhere it's checked:

- `ModelDiscovery.discover()` (`riya/ai/discovery.py`) only globs
  `*.gguf` files in the configured directories.
- `ModelCache` (`riya/ai/cache.py`) defaults its file extension to `.gguf`.
- `ModelStorage.list()` / `path_for()` (`riya/ai/storage.py`) likewise
  assume/glob `.gguf`.
- `Model.format` (`riya/ai/model.py`) defaults to the string `"GGUF"`, and
  every model constructed by discovery/storage/registry code sets
  `backend="llama.cpp"`.
- `LlamaCppBackend` is the only `ModelBackend` implementation; it loads
  whatever `model.path` points to via `llama_cpp.Llama(model_path=...)`, so
  in practice "supported" means "whatever `llama-cpp-python`'s `Llama`
  loader accepts" — GGUF quantized models. `model store <path>` /
  `model cache <path> <name>` will happily copy a non-GGUF file into
  storage/cache since there is no format validation at store/cache time
  (see `docs/Troubleshooting.md` for what happens when such a file is then
  loaded).

There is no other backend (no llama-server/HTTP client, no ONNX/GGML-other,
no vendor API backend) anywhere in `riya/ai/` — `ModelBackend` is an ABC
with exactly one concrete subclass, `LlamaCppBackend`, plus the test-only
`MockModelBackend`.

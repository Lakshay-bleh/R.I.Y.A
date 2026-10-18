# v0.13.0 Mail, calendar, documents, web console, talking over her

Added
- Mail (`mail.list/read/search/mark/send`) over IMAP/SMTP; sending always asks
  with the exact message. Email text is marked untrusted.
- Calendar (`calendar.list/add/delete`, CalDAV or a local file) and to-dos
  (`todo.*`).
- Documents: `docs.read` for PDF, Word, Excel, HTML, CSV and text, and
  `docs.search` to find passages in a folder by meaning.
- `jarvis ui`: a local web console with chat, a live feed of tool calls and
  Allow/Deny buttons. Localhost only, private key, strict CSP, host and origin
  checks.
- Barge-in: talking over RIYA stops her and your words become the next request
  (`barge_in` setting). The microphone stays open between phrases, so audio is
  no longer lost while a new stream starts.
- Settings `mail_*`, `calendar_*` (all user-only; passwords redacted).

Verified here against real Dovecot, an SMTP server, Radicale, Chromium and
PortAudio. See docs/Jarvis.md for what remains unproven.

# v0.12.1 Verified against real services

Added
- `screen.read_text`: OCR of the screen (RapidOCR, or the `tesseract` program)
  with the position of every line, so a model without vision can find and click
  a button by its label.
- Home Assistant: `home.set_climate` takes `temp_low`/`temp_high` for range
  modes, `home.secure` takes a `code` for alarms.
- Opt-in tests against running services: `tests/jarvis/test_real_services.py`.

Fixed (found by running a real Home Assistant, Ollama, CUPS, sshd, adb, ...)
- Smart-home commands reported the device's state from before the command.
- A thermostat in heat_cool mode, a window that cannot take a position, and an
  alarm that needs a code all came back as a bare "500"; each now says why.
- `net.ping` said a device was down when the machine had no `ping` program; it
  now falls back to TCP probes and reports which method answered.
- `adb connect` to an unreachable device looked successful.
- A missing or hung system tool (e.g. `bluetoothctl`) now fails with a clear
  message instead of a traceback or a hang.
- `jarvis status` crashed on a machine whose Python lacks tkinter (pyautogui
  exits on import there).
- Closing the browser and immediately reopening it could hang for 60s (the
  reopen raced the old worker thread's exit).
- Memory ranking read the clock once per memory, so near-identical memories
  could swap order from run to run.

# v0.12.0 Chrome, YouTube, AI self-control and the rest of the room

Added
- Real Chrome/Chromium/Edge control (`browser.*`): RIYA drives a browser with
  its own persistent login profile over CDP, or attaches to one you started
  with --remote-debugging-port. Pages are shown to the model as a numbered
  list of clickable/typeable elements (including inside shadow DOM), so a
  text-only local model can operate any site. Click/type ask once per
  website; `browser.eval` always asks.
- YouTube and video control: `youtube.search/play` (yt-dlp when installed,
  else the results page) and `video.control/status` for any site's <video>
  (play, pause, seek, volume, speed, captions, fullscreen, skip ad).
- AI self-control (`ai.*`): see and switch its own models live, change safe
  settings, pull models, ask another local model, delegate a sub-task to a
  sub-agent that cannot approve anything, read its own audit log. Permission
  settings (autonomy, tokens, command-running options) stay user-only.
- Self-taught skills (`skills.*`): RIYA can write itself a new Python ability.
  You read the full code and approve it; it is hashed and refuses to run if
  changed afterwards. Never approvable by voice.
- Room devices: LAN discovery (ARP/SSDP/mDNS), Chromecast, Roku, HDMI-CEC TVs,
  Bluetooth, Wi-Fi, Android phones/TVs over ADB, SSH, MQTT, any LAN web API
  (`device.http`), printers, peripherals list, sound-output switching, and
  cameras (`camera.capture`, so it can look at the room).
- Watchers (`watch.*`): "when X happens, do Y" for battery, CPU, memory, disk,
  new files, programs starting/stopping, devices going offline, and
  smart-home state. Edge-triggered with a cooldown; runs unattended.
- `window.manage/close`, `files.search/recent/download`.
- Tool selection vocabulary for all of the above (default 20 tools per request).

Fixed (found by running against a real Chromium, a real MQTT broker, ffmpeg, X11)
- Screenshots over CDP reported width 0; back/forward hung on pages restored
  from the back/forward cache; a click that opened a new tab returned the old
  page; `about:blank` was treated as a search.
- SSH and ADB arguments that began with "-" could have been read as options.

Changed
- PyInstaller builds now also need `--collect-all playwright` (CI and the
  setup scripts updated).

# v0.11.0 Fully local assistant

The assistant no longer uses any cloud model. Everything runs on this machine.

Changed
- Removed the Claude/Anthropic brain and the `anthropic` dependency.
- Models are discovered and chosen automatically: Ollama, LM Studio, llama.cpp
  server, vLLM, Jan, and `.gguf` files (loaded in-process). Roles: brain,
  vision, background (small), and embeddings (memory search). Choice is
  hardware-aware (the biggest model that fits and still answers quickly).
  `jarvis models` shows what was found and why; `jarvis pull <model>` downloads
  through Ollama.
- Tools are called natively when the model supports it; otherwise replies are
  constrained to a JSON schema that includes each tool's argument schema, so
  even small models produce well-formed calls with valid arguments.
- Each request shows the model only the tools it needs (about 1.1-1.7k prompt
  tokens instead of 4.3k); `tools.find` unlocks others on demand.
- Text-only brains read the screen through a separate local vision model.
- A local embedding model upgrades memory search from word overlap to meaning.
- Voice: Whisper size chosen by hardware, a tiny model screens for the wake
  word and the accurate one runs only when addressed, Piper neural voices.
- Repeated identical tool calls are stopped (small models loop).

Fixed
- The local-embedding probe could not fail, so a dead embedding server would
  still have been installed.
- Truncated schema replies are reported instead of shown as half a JSON object.

# v0.10.0 Autonomous assistant (Jarvis mode)

Added
- `jarvis` and `ask` commands: a multi-step agent (think, act, observe) that
  works toward a goal on its own. `riya jarvis` / `riya ask ...` also run
  without the shell prompt.
- Brains: Claude through the official SDK (native tool use, vision), or the
  local llama.cpp model offline. `brain: auto` picks Claude when
  ANTHROPIC_API_KEY is set.
- Laptop control (screen capture and understanding, mouse, keyboard,
  clipboard, volume, brightness, notifications, windows, media keys, power,
  shell), web search/fetch, Wake-on-LAN, serial devices.
- Smart home through Home Assistant, with doors, garage doors, alarms and raw
  service calls behind a confirm-every-time tool.
- Voice: wake word, offline speech-to-text (faster-whisper), text-to-speech
  through the OS engine, spoken yes/no confirmations.
- Scheduler (reminders, recurring goals, optional proactive check-ins) and an
  append-only audit log (`jarvis audit`).
- Safety tiers on top of the existing SafetyPolicy: dangerous tools ask,
  screen/input/clipboard ask once per session, power and security tools ask
  every time even in autonomous mode, destructive shell commands are always
  refused. Unattended runs (scheduled tasks) can never approve anything.

Fixed (found by running the desktop tools against a real X11 session)
- Clipboard writes hung until timeout because xclip forks and held our pipes.
- pyautogui calls sys.exit() when tkinter is missing, which would have killed
  the whole assistant; now reported as a normal error.

Changed
- Version 0.10.0. New optional extras: `pip install riya[voice]`.

# v0.9.13 Fix leaked approval from a failed app.close preview

Fixed
- Critical: app.close's dry-run preview grants a scoped one-shot
  approval so its own SafetyPolicy-gated dispatch can go through, but
  if that dry-run dispatch fails before ever reaching
  SafetyPolicy.check() (a disabled tool, an exceeded max_calls cap),
  the grant was never consumed by ApprovalStore.consume() and nothing
  revoked it. Declining the subsequent confirmation prompt then left
  the leaked approval in place, so a LATER turn would find app.close
  already approved and execute it for real with zero confirmation.
  ChatService._maybe_route_tool_call now revokes any still-unconsumed
  one-shot approval from a failed preview dispatch, mirroring the
  same guard already used for the real execution's approval.
- tests/ai/test_chat.py's make_close_tool() test double was literally
  named "app.close", which unintentionally triggered the same
  special-cased dry-run preview branch and made its dry-run dispatch
  fail silently (the test handler doesn't accept dry_run), so those
  tests no longer exercised what they appeared to. Renamed the test
  double to "test.dangerous_tool"; the real app.close tool is
  unaffected.

# v0.9.12 Final review fixes

Fixed
- Critical: a dangerous tool's one-shot approval was granted before
  execute_tool() ran, but execution can fail for reasons that never
  reach SafetyPolicy.check() (a disabled tool, an exceeded max_calls
  cap) — leaving the approval unconsumed and letting a LATER turn
  skip confirmation entirely. ChatService._maybe_route_tool_call now
  revokes any still-unconsumed one-shot approval when execution
  fails, including when a TypeError is caught defensively (see
  below).
- Critical: app.close matched far more processes than its
  confirmation prompt disclosed — cmdline substring matching was
  used unconditionally (measured on a real machine: "code" matched
  36 processes, "chrome" matched 31), and nothing excluded RIYA's own
  process or its ancestors. close() now matches process names first,
  falling back to command lines only when no name matches; always
  excludes the current process and every ancestor; and gained a
  dry_run parameter that previews matched processes without sending
  any signal. ChatService now runs that dry run before confirming
  app.close specifically and shows the match count/names in the
  prompt.
- Critical: routing to any of the 15 default-registered tools that
  have no input_schema could raise TypeError out of
  ChatService.send()/.stream() (e.g. the model routing app.launch
  with a plausible {"name": ...} argument collides with
  execute_tool's own first positional parameter), violating the
  "routing never raises" contract. The dispatch call is now wrapped
  in a targeted try/except TypeError that fails safe like every other
  routing path in this method.
- The schema-ordered positional-argument dispatch in
  _maybe_route_tool_call had a latent bug: it skipped missing
  interior keys when building positional args, which could shift a
  later argument's value into the wrong parameter slot (surfaced once
  app.close's schema grew a third property, dry_run). Dispatch now
  only takes a contiguous prefix of present keys positionally; every
  key at or after the first gap is passed as a keyword.
- application.py's close() only caught ProcessLookupError around
  os.kill(); a PermissionError on one process would abort the loop
  and lose results already gathered for earlier processes. Added an
  explicit except PermissionError.
- ChatCommand.run() permanently overwrote confirm on whatever
  ChatService it was given, including the process-wide memoized
  singleton from get_chat_service() — leaking an input()-blocking
  callback into any later non-interactive caller in the same
  process. run() now saves and restores the previous confirm in a
  finally block, scoping the mutation to its own execution.
- Removed an unused ToolResult import in tests/ai/test_chat.py.

Changed
- ChatService's confirm callback contract is now
  confirm(tool, arguments, preview=None) instead of
  confirm(tool, arguments) — preview is populated only for app.close
  today; every other tool passes preview=None. ChatCommand._confirm
  displays it when present.
- ToolRouter's grammar-constrained routing call now includes each
  tool's name, description, and input_schema properties in the
  system message, so the model has argument key names to route
  against instead of guessing blind — the direct cause of the
  app.launch TypeError above.

Testing
- Added tests/ai/test_routing_integration.py: the first test to
  exercise the actual default-registered tool set
  (riya.ai.api.get_tool_service()) through actual ChatService routing
  with a real SafetyPolicy, rather than a hand-built registry/tool
  double. Covers declining and approving app.close (checking the
  preview mentions a process count), routing to app.launch with a
  {"name": ...} argument without raising, and confirming a failed
  execution leaves no leaked approval.

Documentation
- docs/AI.md: softened the claim that routed arguments are validated
  against a tool's input_schema — true only for tools that actually
  have one (today, only app.close); schema-less tools rely on the
  defensive TypeError catch above instead. Removed two now-false
  sentences claiming model-driven tool calling "is not implemented",
  left over from before this feature existed; the !tool section now
  cross-references the model-driven routing section below it.
  Documented app.close's name-first matching, self/ancestor
  exclusion, dry_run preview, and the confirm(tool, arguments,
  preview=None) contract change.

# v0.9.11 Model-driven tool calling, wired into chat

Added
- The interactive chat command now wires a real, argument-aware
  confirmation prompt ("Allow app.close(name='code')? [y/N]") into
  ChatService, completing the model-driven tool-routing feature
  (routing: v0.9.7, app.close: v0.9.8, ChatService integration:
  v0.9.9, default registration: v0.9.10). get_chat_service() builds a
  ToolRouter from the real backend; non-interactive callers get
  routing with no confirm configured, which per design never executes
  a dangerous tool without one.

Documentation
- docs/AI.md: new "Model-driven tool routing" section.

# v0.9.10 Default tool registration

Fixed
- get_tool_service() built a bare ToolService() with nothing
  registered and no SafetyPolicy configured — meaning even with
  routing wired up (previous task), there was nothing for the model
  to route to, and no confirmation gate for it to run through. Now
  registers app.launch/open/exists/which/close,
  process.list/get/exists, and the system.* tools, backed by a real
  SafetyPolicy(). Deliberately excludes process.kill (only reachable
  via app.close, which resolves names instead of exposing raw PIDs
  to route to), shell.*, and filesystem/network/package/workspace
  tools.

# v0.9.9 ChatService tool routing

Added
- ChatService gains optional router/confirm constructor parameters
  and _maybe_route_tool_call(), tried after the existing !tool and
  remember shortcuts. A non-null routing decision validates its
  arguments against the tool's input_schema, and for a dangerous tool
  with no standing approval, calls the new argument-aware confirm
  callback before pre-authorizing a one-shot ApprovalStore entry and
  delegating execution to the existing, UNMODIFIED
  SafetyPolicy.check()/ToolExecutor path (see this task's design
  spec for why SafetyPolicy.check() itself could not change: its
  single-argument confirm(tool) shape is pinned by
  tests/tools/test_v0815_confirmation.py). Routing failure, an
  unrecognized tool name, or schema-invalid arguments all fail safe
  to the normal conversational reply. Both new parameters default to
  None and change nothing for existing callers.

# v0.9.8 app.close tool

Added
- ApplicationLauncher.close(name, force=False) in
  riya/tools/builtin/application.py: closes running processes whose
  name or full command line contains `name` (case-insensitive),
  reusing the same psutil/os.kill primitives process.py's
  ProcessTool.kill already uses. Matching checks both proc.name() and
  proc.cmdline() because many real processes (interpreted scripts,
  Electron-based apps, etc.) don't carry the user-meaningful name in
  their OS process name alone. Registered as a new dangerous,
  approval-gated app.close tool in create_application_tools(), the
  only builtin application tool with a real input_schema (the others
  have none) since it is the tool the model-driven router most needs
  to constrain argument shape for.

# v0.9.7 Tool router

Added
- riya.ai.router.ToolRouter: grammar-constrained routing from a chat
  message to a tool decision (or None), using LlamaGrammar.from_json_schema
  so the model's output is always syntactically valid JSON. Verified
  live that grammar constraints fix syntax but not judgment (the model
  will still route a plainly conversational message to a tool it
  shouldn't) - this module never decides on its own whether an action
  is safe, only what the model would like to do; confirmation (a later
  task) is the actual safety boundary. Supports route_fn injection for
  testing without a real model, mirroring MockModelBackend's role for
  ChatService.

# v0.9.6 Real-model verification and fixes (v0.9 — Local AI, closeout)

v0.9.5 closed out the milestone against a mocked backend. This release
downloads and runs a real GGUF model (Qwen2.5-0.5B-Instruct) end to end
through the actual CLI — model download/store/list/remove, model load,
and interactive chat — and fixes what that exposed. All of it was invisible
to the existing suite because every AI test ran against MockModelBackend.

Fixed
- Chat generation ran to `max_tokens` on almost every turn instead of
  stopping at the end of a reply: `ChatService` built a hand-rolled
  `"User: ...\nAssistant:"` text prompt and called raw completion, but an
  instruction-tuned model was never trained on that format and had no
  reliable signal for where its turn ended, so it just kept generating
  plausible continuation text — confirmed live against a real model as
  ~2000 characters of repeated filler for a "one short sentence" question.
  `ChatService` now calls a new `ModelBackend.chat()`/`.stream_chat()` pair
  that uses `llama_cpp.Llama.create_chat_completion()` with the model's own
  embedded chat template (`ai/backend.py`, `ai/backends/llama_cpp.py`,
  `ai/manager.py`, `ai/chat.py`, `ai/conversation.py` gains `to_messages()`,
  `ai/context.py` gains `trim_messages()`). `generate()`/`stream()` remain
  as a lower-level raw-text completion API and are no longer what
  `ChatService` uses.
- `GenerationConfig` never set `stop` or `repeat_penalty`, so llama-cpp-python
  used its own defaults of `stop=[]` and `repeat_penalty=1.0` (no penalty at
  all) for every call, contributing to the same runaway/repetitive output.
  Added both fields (`stop: tuple[str, ...] = ()`, `repeat_penalty: float =
  1.1`, the latter matching llama.cpp's own CLI default) and threaded them
  through `LlamaCppBackend` (`ai/generation.py`,
  `ai/backends/llama_cpp.py`).
- `ChatService.send()`/`.stream()` recorded only the assistant's reply for
  the `!tool ...` and `remember that ...` shortcut paths, never the user's
  own message — `stream()` recorded neither. A conversation containing one
  of these shortcuts silently lost what the user actually typed, and left
  two assistant turns back to back with no user turn between them. Found by
  asking a real model "what did I just ask you to remember?" after a
  `remember that ...` turn — it had nothing to answer from. Both methods now
  always record the user's message before the (possibly canned) reply
  (`ai/chat.py`).
- `ModelStorage.store_from_url(url, name=...)` saved the downloaded file
  under a filename derived from the URL while only recording the given
  `name` in a metadata dict that `list_models()`/`get()`/`remove()` never
  consult (they discover models by filename via `ModelDiscovery`). A
  caller-supplied name was therefore silently unusable — `model download
  <url> my-model` would list and require removal under the URL's filename,
  not `my-model`. Found via `model download`/`model remove` through the real
  CLI. Fixed to save under `{name}{suffix}`, matching
  `store_from_path()` (`ai/storage.py`). No test had covered
  `store_from_url()` at all.
- `tests/ai/test_inference.py` and `tests/ai/test_real_streaming.py` pointed
  at `models/<file>.gguf`, but `ModelStorage`'s real layout is
  `models/storage/<file>.gguf` — the path predates that subdirectory being
  introduced, so both tests silently skipped ("Real GGUF model not
  available") in every environment, including ones with a correctly stored
  model. Fixed the path; both now actually run and pass against a real
  model instead of skipping.
- Running the test suite could silently wipe and pollute a user's real
  `~/.riya/memory/memories.json`: `tests/ai/test_memory_integration.py` and
  several `tests/ai/test_chat.py` cases construct a bare
  `MemoryIntegration()`, which defaults to the real on-disk
  `MemoryManager()`, and one of those tests calls `memory.clear()` first.
  The isolation fixture that prevents this already existed for
  `tests/memory/` but was never applied elsewhere. Moved it to a top-level
  `tests/conftest.py` (autouse) so every test directory is covered; removed
  the now-redundant `tests/memory/conftest.py`.

# v0.9.5 Memory, Tools, Hardware & Release Prep (v0.9 — Local AI)

Added
- Memory integration: ChatService recalls relevant memories into context on every turn, and remember that ... / remember: ... messages store a new memory explicitly (ai/memory_integration.py, ai/chat.py).
- Tool integration: !tool <name> <args...> messages execute a registered tool and inject the result into the conversation instead of calling the model (ai/tool_service.py, ai/tools.py). This is explicit, user-typed invocation, not model-driven tool selection — sophisticated autonomous tool-calling is deferred to v1.0 per the milestone notes.
- ai and model CLI commands wired up end to end (commands/ai.py, commands/model.py).
- Tokenizer support for prompt/context token counting (ai/tokenizer.py).
- Model service layer tying registry, manager, and backend together (ai/model_service.py).
- Hardware detection (CPU/GPU) and resource monitoring (RAM/CPU/GPU usage) (ai/hardware.py, ai/resources.py); GPU detection is NVIDIA-only (torch/nvidia-smi).
- Performance metrics: model load time, prompt/generated tokens, tokens/sec, inference latency, now recorded by LlamaCppBackend into DEFAULT_METRICS and surfaced in ai stats (ai/metrics.py, ai/backends/llama_cpp.py, commands/ai.py).
- Model storage, cache, and download subsystems completed (ai/storage.py, ai/cache.py, ai/download.py).
- ModelManager.restart() for explicit unload+reload of the active model.
- Automatic CPU fallback in LlamaCppBackend.load() if a GPU-configured load fails.

Fixed
- chat command now builds its ChatService via riya.ai.api.get_chat_service() instead of the old ai/factory.py path, so memory recall/storage and tool invocation actually work in the interactive chat command (previously wired and tested at the class level, but unreachable from the CLI).
- riya.ai.api.get_backend() now sets gpu_layers from has_gpu() (offload all layers if a GPU is detected, else CPU-only) instead of always defaulting to CPU-only.
- ChatService now reads riya.ai.config.ModelConfig (passed as settings) for default temperature/max_tokens/top_p and context length, instead of that config type being constructed nowhere in the runtime path.
- chat's streaming loop now catches KeyboardInterrupt mid-generation (prints "Generation interrupted." and returns to the prompt) instead of only handling Ctrl-C/Ctrl-D at the input line.
- Removed dead, broken snapshot()/ResourceSnapshot code duplicated into ai/metrics.py (referenced unimported names; would have raised NameError if ever called).
- Removed unused ai/factory.py (superseded by ai/api.py, not imported anywhere after the chat command switch).
- ModelConfig.gpu_layers validation now allows -1 (llama.cpp's "offload all layers" sentinel) instead of rejecting it.

Documentation
- Added docs/AI.md (architecture, backend API, configuration, memory/tool integration, CLI commands).
- Added docs/Hardware.md (hardware detection, resource monitoring, performance metrics, supported models).
- Added docs/Troubleshooting.md (error handling and recovery paths).

Tests
- Full test suite passing (1586 tests), including dedicated coverage for memory integration, tool service, hardware, resources, metrics, model service, the ai/model commands, GPU-load fallback, manager restart, and the memory/settings wiring in ChatService.

This closes out the v0.9 — Local AI milestone: model system, local inference, model management, AI interface (chat/conversation/memory/tools), and hardware/performance are implemented, wired together end to end through the CLI, and tested.

# v0.9.4 AI System Foundations
- Added model discovery support.
- Added model download subsystem foundation.
- Added model storage subsystem foundation.
- Added model cache subsystem foundation.
- Added model metadata support.
- Added model configuration support.
- Added model service layer.
- Added context management foundation.
- Added hardware detection foundation.
- Added resource monitoring foundation.
- Added model performance metrics foundation.
- Added tools subsystem foundation.
- Expanded AI module structure for future memory, hardware, tools, and performance features.

AI Architecture

- Separated model management responsibilities into dedicated modules.
- Added dedicated modules for storage, caching, discovery, metadata, resources, hardware, metrics, and tools.
- Continued separation between model management, inference, chat, and AI services.

Tests

- Full test suite passing.
- 1547 tests passing.
- Existing model, inference, generation, streaming, prompt, conversation, and chat functionality verified.

# v0.9.3 Chat Interface + Conversation Context

Added
- Interactive chat command
- ChatService for multi-turn conversations
- Conversation history
- Streaming AI responses
- /clear conversation reset
- /exit chat exit
- ModelManager integration
- llama.cpp chat generation
- Mock backend chat testing

Tests
- Full test suite passing
- Chat command tested manually
- Streaming tested
- Conversation context tested


# v0.9.2 Prompt Handling and Generation Configuration
Generation & Streaming

- Added GenerationConfig for configurable text generation.
- Added ModelResponse for structured inference results.
- Added configurable generation through the model manager.
- Added streaming generation API.
- Added real streaming support through llama.cpp.
- Added mock streaming backend for testing.
- Added streaming validation and error handling.
- Added generation and streaming tests.
- Verified real Qwen GGUF generation.
- Verified real Qwen GGUF streaming.
- Full test suite passing.

# v0.9.1
Local Inference System completed.

* Replaced the mock inference path with a real local inference backend.
* Added llama-cpp-python integration.
* Added LlamaCppBackend.
* Added GGUF model loading.
* Added local model generation.
* Integrated real inference with ModelManager.
* Added real local inference tests.
* Verified full test suite passes.

# v0.9.0
Model System Initialization.

* Added model abstraction.
* Added model registry.
* Added model configuration.
* Added model loading and unloading.
* Added model selection.
* Added model lifecycle management.
* Added model system tests.


# v0.8.41
Documentation
Integration testing
Release Done

# v0.8.40 
Tools Security Tests done

# v0.8.39
Parallel Tool Execution

# v0.8.38
Tool Executor completed

# v0.8.37
Tool middleware

# v0.8.36
Tool Lifecycle/hooks

# v0.8.35
Tool Dependency Injection completed

# v0.8.34
Tools Testing Done

# v0.8.33
Tools Pipelines

# v0.8.32
Tool Chaining added

# v0.8.31
Tool Outputs added

# v0.8.30
Tool Schema added

# v0.8.29
Tool Arguments added
*args and *kwargs

# v0.8.28
Memory Tool

memory.store
memory.get
memory.search
memory.delete
memory.list
memory.clear
memory.count
memory.exists
memory.update
memory.metadata
memory.export
memory.import

# v0.8.27
Package Tool

- Complete PackageTool implementation
- Package installation and uninstallation
- Package information and listing
- Package validation and data conversion
- Package registry management
- Dependency inspection and resolution
- Repository management and package search
- Package search and result formatting
- Update checking
- Version parsing and comparison
- Package locking
- Package freezing
- Python environment management
- Environment creation, deletion, opening and closing
- Entry-point management and execution
- Package cache management
- Package rollback and restoration
- Package manifest management
- Package help and status
- Package state validation and readiness checks
- Integration with the RIYA Tool Framework
- 133 package tools exposed through the Tool API
- Package tool metadata and safety classification
- Comprehensive PackageTool test coverage

# v0.8.26
Workspace Tool Creation
workspace.current
workspace.root
workspace.list
workspace.exists
workspace.create
workspace.open

# v0.8.25
Application Tool Created
app.launch — launch an executable/application
app.exists — check whether an executable is available
app.which — resolve an executable path
app.open — open a file/URL using the OS default application

# v0.8.24
Network Tool Creation
Foucsed on HTTP/HTTPS requests for now

# v0.8.23
System Info Tool
system.info
├── OS
├── hostname
├── architecture
├── Python version
├── CPU
├── CPU count
├── memory
└── current user

# v0.8.22
Process Tool
Controlled management over:
- process.list
- process.get
- process.exists
- process.kill

# v0.8.21
Shell Tool Built

# v0.8.20
FileSystem Tool
Allow Riya to access : 
exists, list, read, write, create dir, delete

# v0.8.19
Built-in Tool Foundation
Transition of tool fraework to actual RIYA Capabilites
Consistent way to be: 
- created
- identified
- categorized
- registered
- discovered
- executed

# v0.8.18
Tool Timeout

# v0.8.17
Error isolation Tested

# v0.8.16
Execution Limits checked

# v0.8.15
Confirmation Mechanism

# v0.8.14
Dangerous tool detection 

# v0.8.13
Tool Approval completed

# v0.8.12
Permission System added

# v0.8.11
List / Inspect / Execute
 Tool listing through the API
 Tool inspection
 Execution events
 Lifecycle history

# v0.8.10
Register / Enable / Disable / Remove
 State tracked on registration
 Enable and disable move state
 Removal is terminal
 Clear removes every tool

# v0.8.9
Tool Lifecycle
 Tool states
 Allowed transitions
 Lifecycle events
 Event listeners
 Listener isolation
 Event history

# v0.8.8
Tool Result Format
 Truthy results
 unwrap and unwrap_or
 Result serialization
 Tool name and duration on results

# v0.8.7
Tool Execution
 Handler errors become failed results
 Bad arguments become failed results
 Handlers may return their own result
 Batch execution

# v0.8.6
Tool Lookup
 require with a helpful error
 Sorted names
 Registry containment and iteration

# v0.8.5
Tool Discovery
 Find by category
 Find by tag
 Find by capability
 Combined filters
 Text search
 Category, tag and capability listings

# v0.8.4
Tool Registration
 Duplicate detection
 Deliberate replacement
 Batch registration
 All-or-nothing batches
 Registry clear

# v0.8.3
Tool Metadata
 Structured ToolMetadata
 Version, author, category
 Tags and capabilities
 Metadata on Tool
 Dictionary or object accepted
 Metadata serialization

# v0.8.2
Tools Definition done

# v0.8.1
Tool API done

Application / CLI / Agent
          │
          ▼
       Tool API
          │
    ┌─────┴─────┐
    ▼           ▼
 Registry    Executor

# v0.8.0
Tool Architecture done 

# v0.7.6
Memory release
 CLI commands
 Help entry
 Command tests
 Documentation
 Integration
 Release v0.7

# v0.7.5
Intelligence layer
 Embeddings
 Swappable embedder
 Cosine similarity
 Similarity retrieval
 Memory ranking
 Context selection

# v0.7.4
Memory lifecycle
 Expiration
 Expire on demand
 Expired memories hidden from reads
 Memory cleanup
 Memory limits
 Eviction by importance then age

# v0.7.3
Memory management
 Memory metadata
 Importance
 Tags
 Filter by tag
 Filter by importance
 Tag listing
 Backward compatible records

# v0.7.2
Memory search
 Deterministic text search
 Case-insensitive matching
 Partial text matching
 Memory type filter
 Non-string values searchable
 Single Memory record in models
 Single persistence layer in store

# v0.7.1
Memory operations
 Store memory
 Retrieve memory
 Update memory
 Delete memory
 List memories
 Search memories
 Clear memories

# v0.7.0
Memory foundation
 Memory API
 Memory records
 Memory IDs
 Memory timestamps
 Memory types
 Persistent storage

# v0.6.3
Workspace tests and documentation

- Workspace subsystem test suite: layout, config, environment,
  packages, init and the command line
- Tests guarding the subsystem boundaries
- README: workspaces, per-workspace settings, subsystem boundaries
- v0.6 complete

# v0.6.2
Workspace command line

- workspace registered as a core command
- workspace init, config, env and packages subcommands
- Help entry covering every workspace action

# v0.6.1
Workspace separated from the plugin system

- Workspace is a top-level subsystem, no longer an example plugin
- Removed the duplicate workspace plugin
- prompt, config resolver, config and cd now use riya.workspace
- Workspace layout module: standard directories, root marker, resources
- Workspace-local configuration
- Workspace-local environment variables
- Workspace-local packages bound to a riya.packages environment
- Workspace initialization for existing directories
- Per-workspace working directory memory
- Clear boundaries: workspace owns projects, packages owns packages,
  plugins owns the plugin system

# v0.6.0
Workspace system complete.

- Workspace creation
- Workspace deletion
- Workspace opening and closing
- Current workspace tracking
- Workspace detection
- Workspace listing and information
- Workspace metadata
- Workspace configuration
- Workspace root and standard directories
- Workspace initialization
- Workspace-local configuration
- Workspace lifecycle
- Complete workspace test suite
- Error handling
- Documentation and integration

# v0.5.17
v0.5 complete/release
Final testing

# v0.5.16
v0.5 integration and cleanup

# v0.5.15
Package manager documentation and help

# v0.5.14
Package manager error handling

# v0.5.13
Package manager testing

# v0.5.12
Package rollback

# v0.5.11
Package cache

# v0.5.10
Package validation

# v0.5.9
Package commands and executable entry points

# v0.5.8
Package environments

# v0.5.7
Package lock and freeze

# v0.5.6
Package versions and upgrades

# v0.5.5
Package search

# v0.5.4
Package repositories

# v0.5.3
Package installation and uninstallation safety

# v0.5.2
Dependency management

# v0.5.1
Package metadata and manifests

# v0.5.0
Package manager foundation

# v0.4.6
persist the current directory per workspace
Workspace-aware file operations
Workspace environment
Lifecycle polish + edge-case tests

# v0.4.5
woskpace directory persistence

# v0.4.4
Make config workspace-aware

# v0.4.3
config resolver added

# v0.4.2
Workspaces configuration done

# v0.4.1

Plugins you can build without writing any code
- plugin-new: build a plugin by answering questions, no Python and no restart
- plugin-add-command: add another command to a plugin you already built
- plugin-show: show what a plugin does
- Plugins are stored as plain data in ~/.riya/plugins/<name>/plugin.json
- Four step types: say, run, open, ask
- Placeholders: {1} {2} for typed words, {*} for all of them, {name} for a saved answer
- run steps execute the program directly instead of through a shell, so typed
  text stays a literal argument

Fixed
- help now lists plugin commands and user-created plugins; 15 commands
  (every plugin-* command and note) had no help entry at all
- help printed the same category heading twice
- A fresh install had an empty plugin registry, so no plugin registered any
  command, including plugin-manager, which owns plugin-install and
  plugin-list. plugin-manager is now enabled on first run
- Disabling a plugin left its commands behind unless its handlers were bound
  methods, so reloading failed with "command is already registered"
- plugin-reload called install() on an already-installed plugin, which does
  nothing; it now disables and re-enables
- The built binary shipped without the plugin system: riya.plugins.examples
  had no __init__.py, making it a namespace package that PyInstaller drops
- main.py discarded the exit code, so a failing check could not fail a build
- mkdir passed parent= instead of parents= to Path.mkdir and always failed
- version shelled out to git describe, which never works inside a binary

Build and packaging
- Windows, Linux and macOS binaries are uploaded as artifacts on every push,
  pull request and manual run; releases are published only on a v* tag
- prompt_toolkit was declared nowhere, so CI shipped a binary that crashed on
  launch; requirements.txt is now the single source of truth and pyproject
  reads it
- CI runs pip check, an import guard, the test suite, and then runs the binary
  it is about to publish
- Added --selftest, which verifies the plugin system loaded
- setup.sh and setup.ps1 create the virtualenv and install everything in one
  command
- .venv is no longer committed; a Linux virtualenv cannot work on Windows

# v0.4.0
Plugin added by users 
Reload, delete, list path for plugins

# v0.3.24
plugin command loading tests done
All tests done 
v0.3 completed

# v0.3.23
track plugin command ownership

# v0.3.22
better error handling and cleanup
plugin lifecycle & dependency tests

# v0.3.21
rollback on failed update

# v0.3.20
Update dependency safety

# v0.3.19
centralize plugin dependency installation
finished plugin version tracking
Version comparison added
Update version of plugin added plugin-update

# v0.3.18
added plugin-info: help for plugins

# v0.3.17
Automatic dependency installation
fixed plugin lifecycle refactor
dependency cycle detection
improved plugin-list output

# v0.3.16
API Hardening done

# v0.3.15
added error handling for plugins

# v0.3.14
Fixed and added find dependencies

# v0.3.13
added dependency api and checking

# v0.3.12
added plugin manager 

# v0.3.11
added workspace as plugin for our project
configured CLI prompt again

# v0.3.10 
added package manager plugin

# v0.3.9 
added Docker plugin

# v0.3.8
added json plugin

# v0.3.7
added HTTP/API Plugin

# v0.3.6
added ZIP/TAR creation and extraction
Archive plugin

# v0.3.5
added Network plugin

# v0.3.4 
added process and fixed git

# v0.3.3
added git plugin
Commands added: git-init
git-clone
git-status
git-status-short
git-log
git-log-all
git-show
git-diff
git-diff-cached
git-remote

git-branch
git-branch-all
git-branch-create
git-branch-delete
git-checkout
git-switch
git-switch-create

git-add
git-add-all
git-restore
git-restore-staged

git-commit
git-commit-amend

git-fetch
git-pull
git-push
git-push-upstream

git-merge
git-merge-abort
git-rebase
git-rebase-abort

git-stash
git-stash-pop
git-stash-list
git-stash-drop

git-tag
git-tag-create
git-tag-delete

git-config
git-reset
git-reset-hard
git-clean-preview
git-reflog

# v0.3.2
implemented youtube music
added plugin and chromium for it
added notes plugin

# v0.3.1 
implemented weather, sys info, random plugins 
also made a common file

# v0.3.0
implemented calculator plugin using Eval in python

# v0.2.12
Added support for:
;
&&
||
|
>
>>
<
(
)

# v0.2.11
Redirection

# v0.2.10
changed some files for github builds
added better parser version using AST, Lexer and Tokenizer

# v0.2.9
Added arrow key history 

# v0.2.8
added autocompletion
Made it cross platform using prompt_toolkit

# v0.2.7
Upgraded the parser 
Redefined parsing folder structure

# v0.2.6
local variables added
fixed env variables setup
fixed config setup 
changed help config

# v0.2.5
Config and settings updated : newer version automatically update config files
Environment variables setup

# v0.2.4
Config files added (basic)
updated help for config

# v0.2.3
Help for all the commands added

# v0.2.2
Command Aliases
better prompt

# v0.2.1
Persistent History completed

# v0.2.0
Files completed

# v0.1.5 
Patched write bug

# v0.1.4
Added File Operations
Write
Read 
Append

# v0.1.3
Added File methods
Accessing, creating and deleting folders and files
copying moving files
listing, tree, find files

# v0.1.2
CLI Framework
✔ Command Registry
✔ Package Structure
✔ GitHub CI/CD
✔ Cross-platform Distribution

# v0.1.1 

Made changes in folder structure to make it future expandable

added src/riya
added pyproject.toml
added GitHub Actions
added venv setup

# v0.1.0

Initial release with CLI and setup (exe)

# Model-Driven Tool Calling Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the RIYA chat model decide, per turn, to call a small curated set of already-built tools (app launch/open/close, process/system inspection) instead of only talking — gated by a real confirmation prompt on every risky action.

**Architecture:** A grammar-constrained `ToolRouter` (verified live against the real model: `LlamaGrammar.from_json_schema` makes the JSON syntactically reliable; model judgment about *whether* to route is not reliable, so confirmation is the actual safety boundary) runs before the normal conversational reply. `ChatService` gains an optional routing step that, on a non-null decision, pre-authorizes a one-shot approval via the existing `ApprovalStore` and then executes through the existing, unmodified `ToolExecutor`/`SafetyPolicy` machinery — never bypassing it.

**Tech Stack:** Python 3.12, `llama-cpp-python` (`LlamaGrammar`, `Llama.create_chat_completion`), `psutil`, pytest.

**Spec:** `docs/superpowers/specs/2026-08-14-model-tool-calling-design.md` — read it for the full background/rationale (why native tool-calling and grammar-alone were rejected). This plan corrects one internal wiring detail from that spec's sketch (see "Deviation from spec" below); everything else — scope, data flow, error handling, testing strategy — is unchanged from the spec.

## Deviation from spec (found during planning, not a scope change)

The spec's sketch has `ChatService` accept its own `safety: SafetyPolicy`
constructor parameter and call `safety.check(tool)` itself before calling
`ToolExecutor.execute()`. Tracing the actual current code
(`riya/tools/api.py`'s `ToolAPI.__init__` already stores `self.safety`,
and `riya/tools/executor.py`'s `ToolExecutor.execute()` already calls
`self.safety.check(tool)` internally before running a tool) shows this
would consume the same one-shot `ApprovalStore` entry **twice** if
`ChatService`'s `safety` were a different instance than
`ToolService.api.safety` — and even if made the same instance, calling
`check()` once in `ChatService` and then implicitly again inside
`ToolExecutor.execute()` consumes the one-shot approval on the first call,
leaving the second (real) check with nothing and rejecting the very call
that was just approved.

Fix used throughout this plan: `ChatService` does **not** take a separate
`safety` parameter and does **not** call `.check()` itself. It reads the
already-configured policy via `self.tools.api.safety` (a `ToolService`
must be given, with its `ToolAPI` already constructed with a
`SafetyPolicy` — Task 4 makes this the default), uses it only to *decide
whether to prompt* (`is_dangerous(tool)` /
`safety.approvals.is_approved(tool.name)`) and to *pre-authorize*
(`safety.approvals.approve(tool.name, once=True)`) on a `yes`, then
delegates execution entirely to `self.tools.execute_tool(...)` — the
single existing, tested code path that actually calls `.check()` and
consumes the approval. `SafetyPolicy.check()` itself is untouched, as the
spec requires; only who calls it changes.

This does not change any spec-level observable behavior (the data flow
example, error handling table, and testing strategy in the spec all
still hold) — only which object owns the `.check()` call.

## Global Constraints

- Each task ends with its own commit, its own `CHANGELOG.md` entry (prepended above the current top entry, matching this repo's existing format), and its own git tag — done together as part of finishing the task, not batched at the end. Bump `src/riya/__init__.py`'s `__version__` to match. `tests/test_help.py::test_version_matches_changelog` enforces `__version__` matches the newest `CHANGELOG.md` heading — it must pass after every task's commit.
- No `Co-Authored-By: Claude` line on any commit.
- Full suite (`.venv/bin/python -m pytest -q`) must be green (currently 1619 passed, 0 skipped by default; 2 more real-model tests are opt-in via the `models/storage/qwen2.5-0.5b-instruct-q4_k_m.gguf` fixture already present in the repo) after every task's commit.
- Version sequence for this plan: v0.9.7 (Task 1), v0.9.8 (Task 2), v0.9.9 (Task 3), v0.9.10 (Task 4), v0.9.11 (Task 5).
- Existing tested code that must NOT be modified: `riya/tools/safety.py` (`SafetyPolicy.check`'s single-argument `confirm(tool)` shape is pinned by 11+ call sites in `tests/tools/test_v0815_confirmation.py`), `riya/tools/executor.py`'s existing behavior, `riya/ai/conversation.py`, `riya/ai/context.py`.
- All new `ChatService` constructor parameters default to `None` and must not change behavior for any existing caller that doesn't pass them — every existing test in `tests/ai/test_chat.py` must keep passing unmodified.

---

## File Structure

- Create `src/riya/ai/router.py` — `ToolRouter`, the grammar-constrained routing step (Task 1).
- Create `tests/ai/test_router.py` — router unit tests plus one opt-in real-model smoke test (Task 1).
- Modify `src/riya/tools/builtin/application.py` — add `ApplicationLauncher.close()` and register `app.close` in `create_application_tools()` (Task 2).
- Modify `tests/tools/test_v0825_application.py` — add tests for `close()` (Task 2).
- Modify `src/riya/ai/chat.py` — add `router`/`confirm` constructor params and `_maybe_route_tool_call()`, wire into `send()`/`stream()` (Task 3).
- Modify `tests/ai/test_chat.py` — add tool-routing integration tests (Task 3).
- Modify `src/riya/ai/api.py` — `get_tool_service()` builds a `SafetyPolicy`-backed `ToolAPI` with the curated tool set registered (Task 4).
- Create `tests/ai/test_tool_service_registration.py` — asserts the exact curated set and nothing else (Task 4).
- Modify `src/riya/commands/chat.py` — real `input()`-based confirm, router construction, pass both into `get_chat_service()`'s `ChatService` (Task 5).
- Modify `src/riya/ai/api.py` again — `get_chat_service()` builds and passes a `ToolRouter` and a confirm callback into `ChatService` (Task 5).
- Modify `docs/AI.md` — document the routing step (Task 5, final step).

---

### Task 1: `ToolRouter`

**Files:**
- Create: `src/riya/ai/router.py`
- Test: `tests/ai/test_router.py`

**Interfaces:**
- Consumes: `riya.tools.definition.Tool` (`.name: str`, `.input_schema: dict`), a backend object with `.chat(messages: list[dict], config: GenerationConfig) -> ModelResponse` (matches `riya.ai.backend.ModelBackend.chat` / `riya.ai.testing.MockModelBackend.chat` / `riya.ai.backends.llama_cpp.LlamaCppBackend.chat`), `riya.ai.generation.GenerationConfig`.
- Produces: `ToolRouter(backend, route_fn=None)`. `.route(message: str, tools: list[Tool]) -> dict | None`, returning `{"tool": <name: str>, "arguments": <dict>}` or `None`. Task 3 consumes this exact signature.

- [ ] **Step 1: Write the failing tests**

Create `tests/ai/test_router.py`:

```python
import pytest

from riya.ai.router import ToolRouter
from riya.tools.definition import Tool
from riya.tools.metadata import ToolMetadata


def make_tool(name="app.close", input_schema=None):
    return Tool(
        name=name,
        description=f"The {name} tool.",
        handler=lambda **kwargs: kwargs,
        input_schema=input_schema or {},
        metadata=ToolMetadata(risk="dangerous"),
    )


class FakeBackend:
    """A backend stub — route() must never actually call this in these
    tests, since every test injects route_fn instead."""

    def chat(self, messages, config):
        raise AssertionError(
            "route_fn was injected; backend.chat() should not be called."
        )


def test_route_returns_injected_decision():
    def route_fn(message, tools):
        return {"tool": "app.close", "arguments": {"name": "code"}}

    router = ToolRouter(FakeBackend(), route_fn=route_fn)

    result = router.route("close vs code", [make_tool()])

    assert result == {"tool": "app.close", "arguments": {"name": "code"}}


def test_route_returns_none_for_no_action():
    def route_fn(message, tools):
        return None

    router = ToolRouter(FakeBackend(), route_fn=route_fn)

    result = router.route("how are you", [make_tool()])

    assert result is None


def test_route_fn_receives_message_and_tools():
    seen = {}

    def route_fn(message, tools):
        seen["message"] = message
        seen["tools"] = tools
        return None

    tools = [make_tool("app.close"), make_tool("process.list")]
    router = ToolRouter(FakeBackend(), route_fn=route_fn)

    router.route("close vs code", tools)

    assert seen["message"] == "close vs code"
    assert seen["tools"] == tools


def test_route_fn_raising_is_swallowed_to_none():
    def route_fn(message, tools):
        raise RuntimeError("backend exploded")

    router = ToolRouter(FakeBackend(), route_fn=route_fn)

    result = router.route("close vs code", [make_tool()])

    assert result is None


def test_route_fn_returning_malformed_dict_is_swallowed_to_none():
    def route_fn(message, tools):
        return {"not_a_tool_key": "app.close"}

    router = ToolRouter(FakeBackend(), route_fn=route_fn)

    result = router.route("close vs code", [make_tool()])

    assert result is None


def test_default_route_builds_grammar_and_calls_backend_chat():
    """Without route_fn, route() must call backend.chat() with a
    grammar= kwarg built from the given tools' names."""

    calls = []

    class RecordingBackend:
        def chat(self, messages, config):
            calls.append((messages, config))

            from riya.ai.response import ModelResponse

            return ModelResponse(
                text='{"tool": "app.close", "arguments": {"name": "code"}}'
            )

    router = ToolRouter(RecordingBackend())

    result = router.route("close vs code", [make_tool("app.close")])

    assert result == {"tool": "app.close", "arguments": {"name": "code"}}
    assert len(calls) == 1

    messages, config = calls[0]
    assert messages[-1]["role"] == "user"
    assert "close vs code" in messages[-1]["content"]
    assert config.stop == ()


def test_default_route_with_no_tool_decision():
    class RecordingBackend:
        def chat(self, messages, config):
            from riya.ai.response import ModelResponse

            return ModelResponse(text='{"tool": null, "arguments": {}}')

    router = ToolRouter(RecordingBackend())

    result = router.route("how are you", [make_tool("app.close")])

    assert result is None


def test_default_route_backend_exception_returns_none():
    class ExplodingBackend:
        def chat(self, messages, config):
            raise RuntimeError("model backend failed")

    router = ToolRouter(ExplodingBackend())

    result = router.route("close vs code", [make_tool("app.close")])

    assert result is None


def test_default_route_malformed_json_returns_none():
    class BadJsonBackend:
        def chat(self, messages, config):
            from riya.ai.response import ModelResponse

            return ModelResponse(text="not json at all")

    router = ToolRouter(BadJsonBackend())

    result = router.route("close vs code", [make_tool("app.close")])

    assert result is None


def test_route_with_no_tools_returns_none_without_calling_backend():
    calls = []

    class RecordingBackend:
        def chat(self, messages, config):
            calls.append(1)

            from riya.ai.response import ModelResponse

            return ModelResponse(text='{"tool": null, "arguments": {}}')

    router = ToolRouter(RecordingBackend())

    result = router.route("close vs code", [])

    assert result is None
    assert calls == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest -q tests/ai/test_router.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'riya.ai.router'`

- [ ] **Step 3: Write the implementation**

Create `src/riya/ai/router.py`:

```python
# Turning a chat message into a tool decision, or None.
#
# The model's own judgment about WHETHER to call a tool is not reliable
# at this size (verified live: asked to route "How are you?" against a
# close_application tool, the model chose it anyway). Grammar-constrained
# decoding only fixes the JSON's syntax, not that judgment call — so
# every non-None decision this module returns must still go through
# confirmation before anything runs. See
# docs/superpowers/specs/2026-08-14-model-tool-calling-design.md.

import json

from riya.ai.generation import GenerationConfig


ROUTER_SYSTEM_PROMPT = (
    "You control tools on this computer. Given the user's message, "
    "decide whether to call one of the available tools, or take no "
    "action. Respond with JSON only: "
    '{"tool": <tool name or null>, "arguments": {...}}. '
    "If nothing in the message calls for a tool, respond with "
    '{"tool": null, "arguments": {}}.'
)


class ToolRouter:
    """Decides whether a chat message should trigger a tool call.

    route_fn, when given, replaces the grammar-constrained backend call
    entirely: route_fn(message, tools) -> dict | None. This is what lets
    tests exercise routing without a real model, the same way
    MockModelBackend lets ChatService be tested without one.
    """

    def __init__(self, backend, route_fn=None):
        self.backend = backend
        self.route_fn = route_fn

    def route(self, message: str, tools: list) -> dict | None:
        if not tools:
            return None

        if self.route_fn is not None:
            try:
                decision = self.route_fn(message, tools)

            except Exception:
                return None

            return self._normalize(decision, tools)

        try:
            decision = self._route_with_grammar(message, tools)

        except Exception:
            return None

        return self._normalize(decision, tools)

    def _route_with_grammar(self, message: str, tools: list) -> dict | None:
        from llama_cpp import LlamaGrammar

        names = [tool.name for tool in tools]

        schema = {
            "type": "object",
            "properties": {
                "tool": {
                    "type": ["string", "null"],
                    "enum": [*names, None],
                },
                "arguments": {"type": "object"},
            },
            "required": ["tool"],
        }

        grammar = LlamaGrammar.from_json_schema(json.dumps(schema))

        messages = [
            {"role": "system", "content": ROUTER_SYSTEM_PROMPT},
            {"role": "user", "content": message},
        ]

        config = GenerationConfig(max_tokens=200, temperature=0.1)

        # LlamaCppBackend.chat()/MockModelBackend.chat() both take
        # (messages, config) with no grammar support — grammar objects
        # are backend-specific (llama_cpp only), so a real LlamaCppBackend
        # is called directly via its underlying model; any other backend
        # (MockModelBackend and the test doubles in this file) falls back
        # to its normal .chat(), which simply won't be grammar-constrained.
        response = self._chat_with_grammar(messages, config, grammar)

        return json.loads(response.text)

    def _chat_with_grammar(self, messages, config, grammar):
        from riya.ai.backends.llama_cpp import LlamaCppBackend

        if isinstance(self.backend, LlamaCppBackend):
            if not self.backend.is_loaded():
                raise RuntimeError("No model loaded")

            raw = self.backend._model.create_chat_completion(
                messages=messages,
                max_tokens=config.max_tokens,
                temperature=config.temperature,
                grammar=grammar,
                stream=False,
            )

            return self._response_from_raw(raw)

        return self.backend.chat(messages, config)

    @staticmethod
    def _response_from_raw(raw):
        from riya.ai.response import ModelResponse

        return ModelResponse(text=raw["choices"][0]["message"]["content"])

    @staticmethod
    def _normalize(decision, tools) -> dict | None:
        if not isinstance(decision, dict):
            return None

        if "tool" not in decision:
            return None

        tool_name = decision["tool"]

        if tool_name is None:
            return None

        if not isinstance(tool_name, str):
            return None

        names = {tool.name for tool in tools}

        if tool_name not in names:
            return None

        arguments = decision.get("arguments", {})

        if not isinstance(arguments, dict):
            return None

        return {"tool": tool_name, "arguments": arguments}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest -q tests/ai/test_router.py -v`
Expected: PASS, all 10 tests. (`RecordingBackend`/`ExplodingBackend`/
`BadJsonBackend` in the tests above are not `LlamaCppBackend` instances,
so `_chat_with_grammar` takes its fallback branch and calls their
`.chat(messages, config)` directly — grammar-constrained decoding only
applies to a real `LlamaCppBackend`, which none of these tests use.)

- [ ] **Step 5: Write the opt-in real-model smoke test**

Append to `tests/ai/test_router.py`:

```python
from pathlib import Path

MODEL_PATH = Path("models/storage/qwen2.5-0.5b-instruct-q4_k_m.gguf")


@pytest.mark.skipif(
    not MODEL_PATH.exists(),
    reason="Real GGUF model not available",
)
def test_real_model_routing_returns_well_formed_results():
    """Not asserting the model's judgment is correct — that's exactly
    the property this feature's spec established is unreliable at this
    model size. Only asserting routing never raises and always returns
    None or a well-formed {tool, arguments} dict."""

    from riya.ai.backends.llama_cpp import LlamaCppBackend
    from riya.ai.model import Model

    backend = LlamaCppBackend()
    backend.load(
        Model(
            name="qwen",
            path=str(MODEL_PATH),
            backend="llama.cpp",
            context_length=2048,
        )
    )

    router = ToolRouter(backend)
    tools = [make_tool("app.close", {"type": "object", "properties": {"name": {"type": "string"}}})]

    for message in ("can you close vs code", "how are you today"):
        result = router.route(message, tools)

        assert result is None or (
            isinstance(result, dict)
            and set(result.keys()) == {"tool", "arguments"}
            and result["tool"] == "app.close"
            and isinstance(result["arguments"], dict)
        )

    backend.unload()
```

- [ ] **Step 6: Run the full router test file**

Run: `.venv/bin/python -m pytest -q tests/ai/test_router.py -v`
Expected: 10 passed, 1 passed (the real-model test runs since the
fixture is present in this repo) — 11 passed total.

- [ ] **Step 7: Run the full suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all previously-passing tests still pass, plus the new 11.

- [ ] **Step 8: Version, changelog, commit, tag**

```bash
cd /home/lakshay/Desktop/RIYA
python - <<'PY'
from pathlib import Path
p = Path("src/riya/__init__.py")
p.write_text(p.read_text().replace('__version__ = "0.9.6"', '__version__ = "0.9.7"'), encoding="utf-8")
entry = """# v0.9.7 Tool router

Added
- riya.ai.router.ToolRouter: grammar-constrained routing from a chat
  message to a tool decision (or None), using LlamaGrammar.from_json_schema
  so the model's output is always syntactically valid JSON. Verified
  live that grammar constraints fix syntax but not judgment (the model
  will still route a plainly conversational message to a tool it
  shouldn't) — this module never decides on its own whether an action
  is safe, only what the model would like to do; confirmation (a later
  task) is the actual safety boundary. Supports route_fn injection for
  testing without a real model, mirroring MockModelBackend's role for
  ChatService.

"""
ch = Path("CHANGELOG.md")
ch.write_text(entry + ch.read_text(), encoding="utf-8")
PY
git add src/riya/ai/router.py tests/ai/test_router.py src/riya/__init__.py CHANGELOG.md
git commit -m "Add ToolRouter: grammar-constrained model-driven tool routing

Decides per chat message whether to call a tool, using grammar-
constrained decoding so the decision is always syntactically valid
JSON. Verified live against the real model that this fixes syntax,
not judgment — every non-null decision this returns still needs
confirmation before anything runs; that wiring is a later task.

route_fn injection makes this testable without a real model."
git tag -a v0.9.7 -m "v0.9.7 — Tool router"
```

- [ ] **Step 9: Push**

```bash
git push origin main
git push origin v0.9.7
```

---

### Task 2: `ApplicationLauncher.close()` and the `app.close` tool

**Files:**
- Modify: `src/riya/tools/builtin/application.py`
- Modify: `tests/tools/test_v0825_application.py`

**Interfaces:**
- Consumes: `psutil.process_iter`, `os.kill`, `signal.SIGTERM`/`SIGKILL` (same primitives `riya/tools/builtin/process.py`'s `ProcessTool.list`/`.kill` already use — do not import from `process.py`, duplicate the ~10 lines locally; `application.py` and `process.py` are independent modules today and this plan does not introduce a new shared dependency between them).
- Produces: `ApplicationLauncher.close(name: str, force: bool = False) -> dict` returning `{"name": <str>, "matched": [{"pid": int, "name": str, "terminated": bool}, ...]}`. A new `Tool` named `"app.close"` in the list returned by `create_application_tools()`. Task 4 consumes this exact tool name for default registration; Task 3's example data flow (from the spec) consumes this exact return shape.

**Global Constraint reminder:** this file has existing tests
(`tests/tools/test_v0825_application.py`) that must keep passing
unmodified — only add to the file, don't restructure it.

- [ ] **Step 1: Write the failing tests**

Add to the end of `tests/tools/test_v0825_application.py`:

```python
import subprocess
import sys
import time

import psutil


def _spawn_sleeper(marker: str):
    """A real short-lived subprocess with a distinctive, greppable
    command line, so close() can find it by name without depending on
    any specific real application being installed."""

    process = subprocess.Popen(
        [sys.executable, "-c", f"import time; time.sleep(30)  # {marker}"],
    )

    # Give the OS a moment to register the process before psutil looks
    # for it.
    time.sleep(0.2)

    return process


def test_close_terminates_a_matching_process():
    launcher = ApplicationLauncher()
    marker = "riya_test_close_marker_one"

    process = _spawn_sleeper(marker)

    try:
        result = launcher.close(marker)

        assert result["name"] == marker
        assert len(result["matched"]) == 1
        assert result["matched"][0]["pid"] == process.pid
        assert result["matched"][0]["terminated"] is True

        process.wait(timeout=5)

        assert not psutil.pid_exists(process.pid)

    finally:
        if process.poll() is None:
            process.kill()


def test_close_with_no_match_returns_empty_list():
    launcher = ApplicationLauncher()

    result = launcher.close("riya_application_that_does_not_exist_anywhere")

    assert result["matched"] == []


def test_close_does_not_affect_unrelated_processes():
    launcher = ApplicationLauncher()
    unrelated_marker = "riya_test_close_marker_unrelated"
    target_marker = "riya_test_close_marker_target"

    unrelated = _spawn_sleeper(unrelated_marker)
    target = _spawn_sleeper(target_marker)

    try:
        result = launcher.close(target_marker)

        assert len(result["matched"]) == 1
        assert result["matched"][0]["pid"] == target.pid

        target.wait(timeout=5)

        assert not psutil.pid_exists(target.pid)
        assert psutil.pid_exists(unrelated.pid)

    finally:
        for process in (unrelated, target):
            if process.poll() is None:
                process.kill()


def test_close_is_case_insensitive():
    launcher = ApplicationLauncher()
    marker = "riya_test_close_marker_case"

    process = _spawn_sleeper(marker)

    try:
        result = launcher.close(marker.upper())

        assert len(result["matched"]) == 1

        process.wait(timeout=5)

    finally:
        if process.poll() is None:
            process.kill()


def test_close_rejects_non_string_name():
    launcher = ApplicationLauncher()

    try:
        launcher.close(123)
        assert False, "expected TypeError"
    except TypeError:
        pass


def test_close_rejects_empty_name():
    launcher = ApplicationLauncher()

    try:
        launcher.close("")
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_close_rejects_non_boolean_force():
    launcher = ApplicationLauncher()

    try:
        launcher.close("anything", force="yes")
        assert False, "expected TypeError"
    except TypeError:
        pass


def test_app_close_is_registered():
    tools = create_application_tools()
    names = {tool.name for tool in tools}

    assert "app.close" in names


def test_app_close_is_dangerous():
    tools = create_application_tools()
    close_tool = next(tool for tool in tools if tool.name == "app.close")

    assert is_dangerous(close_tool)


def test_app_close_has_a_real_input_schema():
    """Unlike the other application tools (which have no input_schema
    at all — see application.py's existing Tool(...) calls), app.close
    needs one: it is the tool the router most needs to constrain
    argument shape for, per the design spec."""

    tools = create_application_tools()
    close_tool = next(tool for tool in tools if tool.name == "app.close")

    assert close_tool.input_schema.get("type") == "object"
    assert "name" in close_tool.input_schema.get("properties", {})
    assert "name" in close_tool.input_schema.get("required", [])


def test_app_close_requires_approval():
    registry = ToolRegistry()
    tools = create_application_tools()

    for tool in tools:
        registry.register(tool)

    safety = SafetyPolicy(approvals=ApprovalStore())
    api = ToolAPI(registry=registry, safety=safety)

    marker = "riya_test_close_marker_approval"
    process = _spawn_sleeper(marker)

    try:
        result = api.execute("app.close", name=marker)

        assert not result.success
        assert "not been approved" in result.error

    finally:
        if process.poll() is None:
            process.kill()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest -q tests/tools/test_v0825_application.py -v`
Expected: FAIL — `AttributeError: 'ApplicationLauncher' object has no attribute 'close'` (and `test_app_close_is_registered` etc. fail similarly).

- [ ] **Step 3: Implement `close()`**

In `src/riya/tools/builtin/application.py`, add these imports at the top
(alongside the existing `import os`, `import shutil`, `import subprocess`,
`import sys`):

```python
import signal

import psutil
```

Add this method to `ApplicationLauncher`, after `open()` and before the
`# INTERNAL VALIDATION` section:

```python
    def close(
        self,
        name: str,
        force: bool = False,
    ) -> dict[str, Any]:
        """
        Close running application(s) whose process name contains `name`
        (case-insensitive substring match against psutil's process
        names — the same source `process.list` in
        riya/tools/builtin/process.py reads, kept independent here
        rather than imported since the two modules have no shared
        dependency today).

        A name matching zero processes is not an error: it returns an
        empty match list. A name matching several processes closes all
        of them.
        """

        self._validate_application(name)

        if not isinstance(force, bool):
            raise TypeError(
                "force must be a boolean."
            )

        needle = name.lower()
        signal_to_send = signal.SIGKILL if force else signal.SIGTERM

        matched = []

        for proc in psutil.process_iter(["pid", "name"]):
            process_name = proc.info["name"] or ""

            if needle not in process_name.lower():
                continue

            terminated = False

            try:
                os.kill(proc.info["pid"], signal_to_send)
                terminated = True

            except ProcessLookupError:
                terminated = False

            matched.append(
                {
                    "pid": proc.info["pid"],
                    "name": process_name,
                    "terminated": terminated,
                }
            )

        return {
            "name": name,
            "matched": matched,
        }
```

Add a new `Tool` entry to the list returned by `create_application_tools()`
(after the existing `app.open` entry, before the closing `]`):

```python
        Tool(
            name="app.close",
            description=(
                "Close running application(s) matching a name."
            ),
            handler=launcher.close,
            input_schema={
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": (
                            "Substring to match against running "
                            "process names, case-insensitive."
                        ),
                    },
                    "force": {
                        "type": "boolean",
                        "description": (
                            "Use SIGKILL instead of SIGTERM."
                        ),
                    },
                },
                "required": ["name"],
            },
            metadata={
                "version": "1.0.0",
                "author": "RIYA",
                "category": "application",
                "tags": [
                    "builtin",
                    "application",
                    "process",
                ],
                "capabilities": [
                    "kill",
                    "execute",
                ],
                "input_description": (
                    "Application/process name substring, "
                    "and optional force flag."
                ),
                "output_description": (
                    "List of matched processes and whether each "
                    "was terminated."
                ),
                "risk": "dangerous",
            },
        ),
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest -q tests/tools/test_v0825_application.py -v`
Expected: PASS, all tests (existing + new).

- [ ] **Step 5: Run the full suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all tests pass.

- [ ] **Step 6: Version, changelog, commit, tag**

```bash
cd /home/lakshay/Desktop/RIYA
python - <<'PY'
from pathlib import Path
p = Path("src/riya/__init__.py")
p.write_text(p.read_text().replace('__version__ = "0.9.7"', '__version__ = "0.9.8"'), encoding="utf-8")
entry = """# v0.9.8 app.close tool

Added
- ApplicationLauncher.close(name, force=False) in
  riya/tools/builtin/application.py: closes running processes whose
  name contains `name` (case-insensitive), reusing the same
  psutil/os.kill primitives process.py's ProcessTool.kill already
  uses. Registered as a new dangerous, approval-gated app.close tool
  in create_application_tools(), the only builtin application tool
  with a real input_schema (the others have none) since it is the
  tool the model-driven router most needs to constrain argument shape
  for.

"""
ch = Path("CHANGELOG.md")
ch.write_text(entry + ch.read_text(), encoding="utf-8")
PY
git add src/riya/tools/builtin/application.py tests/tools/test_v0825_application.py src/riya/__init__.py CHANGELOG.md
git commit -m "Add app.close: close running applications by name

Application control had launch/open but nothing to close a running
app by a friendly name — process.kill only takes a raw PID. Adds
ApplicationLauncher.close(name, force=False), matching process names
by case-insensitive substring, and registers it as a new dangerous
app.close tool with a real input_schema."
git tag -a v0.9.8 -m "v0.9.8 — app.close tool"
```

- [ ] **Step 7: Push**

```bash
git push origin main
git push origin v0.9.8
```

---

### Task 3: `ChatService` tool-routing integration

**Files:**
- Modify: `src/riya/ai/chat.py`
- Modify: `tests/ai/test_chat.py`

**Interfaces:**
- Consumes: `ToolRouter.route(message, tools) -> dict | None` (Task 1); `Tool` (Task 2's `app.close` shape as a concrete example, but this task works for any tool); `riya.tools.safety.is_dangerous`, `riya.tools.safety.SafetyPolicy`, `riya.tools.safety.ApprovalStore` (all existing, unmodified); `ToolService.get_tool(name)`, `ToolService.list_tools()`, `ToolService.execute_tool(name, **kwargs)` (all existing, unmodified); `ToolAPI.safety` (existing public attribute).
- Produces: `ChatService(manager, context=None, memory=None, tools=None, settings=None, router=None, confirm=None)`. Task 5 consumes these two new parameter names exactly.

**Global Constraint reminder:** every existing test in
`tests/ai/test_chat.py` must keep passing unmodified — the new
parameters default to `None` and change nothing when absent.

- [ ] **Step 1: Write the failing tests**

Add to `tests/ai/test_chat.py` (after the existing tests, before the
file's end):

```python
from riya.tools.api import ToolAPI
from riya.tools.definition import Tool
from riya.tools.metadata import ToolMetadata
from riya.tools.registry import ToolRegistry
from riya.tools.result import ToolResult
from riya.tools.safety import ApprovalStore, SafetyPolicy


def make_close_tool(handler=None):
    return Tool(
        name="app.close",
        description="Close an application.",
        handler=handler or (lambda name, force=False: {
            "name": name,
            "matched": [{"pid": 111, "name": name, "terminated": True}],
        }),
        input_schema={
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        },
        metadata=ToolMetadata(risk="dangerous"),
    )


def make_safe_tool():
    return Tool(
        name="process.list",
        description="List processes.",
        handler=lambda: [],
        metadata=ToolMetadata(risk="safe", capabilities=["read", "list"]),
    )


def make_routed_chat(tool, route_decision, confirm_result=True, safety=None):
    """A ChatService wired for tool routing: a mock model backend for
    normal conversation, a fake router returning a fixed decision, a
    real ToolService/ToolAPI (with the given SafetyPolicy so the real
    approval/denial logic runs unmodified), and a recording confirm."""

    registry = ToolRegistry()
    registry.register(tool)

    safety = safety or SafetyPolicy(approvals=ApprovalStore())
    tools = ToolService(api=ToolAPI(registry=registry, safety=safety))

    model_registry = ModelRegistry()
    model_registry.register(
        Model(name="qwen", path="models/qwen.gguf", backend="mock", context_length=2048)
    )
    manager = ModelManager(model_registry, MockModelBackend())
    manager.load("qwen")

    router = ToolRouter(manager.backend, route_fn=lambda message, tools: route_decision)

    confirm_calls = []

    def confirm(tool, arguments):
        confirm_calls.append((tool.name, arguments))
        return confirm_result

    chat = ChatService(manager, tools=tools, router=router, confirm=confirm)
    chat._confirm_calls = confirm_calls  # test-only introspection hook

    return chat


def test_routed_tool_executes_and_replies():
    tool = make_close_tool()
    chat = make_routed_chat(
        tool,
        {"tool": "app.close", "arguments": {"name": "code"}},
    )

    reply = chat.send("close vs code")

    assert reply
    assert chat._confirm_calls == [("app.close", {"name": "code"})]
    assert len(chat.conversation.messages) == 2
    assert chat.conversation.messages[0].role == "user"
    assert chat.conversation.messages[0].content == "close vs code"
    assert chat.conversation.messages[1].role == "assistant"
    assert chat.conversation.messages[1].content == reply


def test_routed_tool_user_declines():
    tool = make_close_tool()
    chat = make_routed_chat(
        tool,
        {"tool": "app.close", "arguments": {"name": "code"}},
        confirm_result=False,
    )

    reply = chat.send("close vs code")

    assert reply
    assert len(chat.conversation.messages) == 2
    assert chat.conversation.messages[1].content == reply
    # Declining must not have executed the tool — the handler would
    # have returned a "matched" dict; the reply must not contain it.
    assert "matched" not in reply.lower()


def test_routed_tool_denied_by_policy_never_calls_confirm():
    tool = make_close_tool()
    safety = SafetyPolicy(
        approvals=ApprovalStore(),
        permissions=__import__(
            "riya.tools.safety", fromlist=["PermissionPolicy"]
        ).PermissionPolicy(blocklist=["app.close"]),
    )

    chat = make_routed_chat(
        tool,
        {"tool": "app.close", "arguments": {"name": "code"}},
        safety=safety,
    )

    reply = chat.send("close vs code")

    assert reply
    assert chat._confirm_calls == []
    assert len(chat.conversation.messages) == 2


def test_routed_safe_tool_never_calls_confirm():
    tool = make_safe_tool()
    chat = make_routed_chat(
        tool,
        {"tool": "process.list", "arguments": {}},
    )

    reply = chat.send("what's running")

    assert reply
    assert chat._confirm_calls == []
    assert len(chat.conversation.messages) == 2


def test_routed_unknown_tool_name_falls_through_to_normal_chat():
    tool = make_close_tool()
    chat = make_routed_chat(
        tool,
        {"tool": "does.not.exist", "arguments": {}},
    )

    reply = chat.send("close vs code")

    assert "Mock response" in reply
    assert chat._confirm_calls == []


def test_routed_invalid_arguments_falls_through_to_normal_chat():
    tool = make_close_tool()
    chat = make_routed_chat(
        tool,
        {"tool": "app.close", "arguments": {"wrong_key": "code"}},
    )

    reply = chat.send("close vs code")

    assert "Mock response" in reply
    assert chat._confirm_calls == []


def test_route_returning_none_falls_through_to_normal_chat():
    tool = make_close_tool()
    chat = make_routed_chat(tool, None)

    reply = chat.send("how are you")

    assert "Mock response" in reply
    assert chat._confirm_calls == []


def test_no_router_configured_behaves_like_before():
    chat = make_chat()  # existing fixture from this file, no router/confirm

    reply = chat.send("close vs code")

    assert "Mock response" in reply


def test_no_confirm_configured_never_executes_dangerous_tool():
    tool = make_close_tool()
    registry = ToolRegistry()
    registry.register(tool)

    safety = SafetyPolicy(approvals=ApprovalStore())
    tools = ToolService(api=ToolAPI(registry=registry, safety=safety))

    model_registry = ModelRegistry()
    model_registry.register(
        Model(name="qwen", path="models/qwen.gguf", backend="mock", context_length=2048)
    )
    manager = ModelManager(model_registry, MockModelBackend())
    manager.load("qwen")

    router = ToolRouter(
        manager.backend,
        route_fn=lambda message, tools: {
            "tool": "app.close",
            "arguments": {"name": "code"},
        },
    )

    chat = ChatService(manager, tools=tools, router=router)  # no confirm=

    reply = chat.send("close vs code")

    assert "Mock response" in reply


def test_streaming_routed_tool_records_both_turns():
    tool = make_close_tool()
    chat = make_routed_chat(
        tool,
        {"tool": "app.close", "arguments": {"name": "code"}},
    )

    chunks = list(chat.stream("close vs code"))

    assert chunks
    assert len(chat.conversation.messages) == 2
    assert chat.conversation.messages[0].role == "user"
    assert chat.conversation.messages[1].role == "assistant"


def test_routed_tool_execution_failure_produces_a_reply_not_an_exception():
    def failing_handler(name, force=False):
        raise RuntimeError("boom")

    tool = make_close_tool(handler=failing_handler)
    chat = make_routed_chat(
        tool,
        {"tool": "app.close", "arguments": {"name": "code"}},
    )

    reply = chat.send("close vs code")

    assert reply
    assert len(chat.conversation.messages) == 2
```

This test file needs two additional imports at its top — add them
alongside the existing imports:

```python
from riya.ai.router import ToolRouter
```

(`ToolService`, `Model`, `ModelRegistry`, `ModelManager`, `MockModelBackend`,
`make_chat` already exist in this file per its current fixtures.)

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest -q tests/ai/test_chat.py -v`
Expected: FAIL — `TypeError: ChatService.__init__() got an unexpected keyword argument 'router'`

- [ ] **Step 3: Implement the routing step**

In `src/riya/ai/chat.py`, add an import at the top:

```python
from riya.tools.safety import is_dangerous
```

Change `ChatService.__init__`:

```python
    def __init__(
        self,
        manager: ModelManager,
        context: ContextManager | None = None,
        memory: MemoryIntegration | None = None,
        tools: ToolService | None = None,
        settings: ModelConfig | None = None,
        router=None,
        confirm=None,
    ):
        self.manager = manager
        self.conversation = Conversation()
        self.settings = settings
        self.context = context or ContextManager(
            max_tokens=settings.context_length if settings else 2048
        )
        self.memory = memory
        self.tools = tools
        self.router = router
        self.confirm = confirm
```

Add a new method, placed after `_maybe_remember` and before `send`:

```python
    def _maybe_route_tool_call(self, message: str) -> str | None:
        """Let the model decide to call a tool, gated by confirmation.

        Routing failure, an unrecognized tool, or invalid arguments all
        fail safe: this returns None, and the caller falls through to
        the normal conversational reply. See the design spec for why
        confirmation — not the router's own judgment — is the actual
        safety boundary:
        docs/superpowers/specs/2026-08-14-model-tool-calling-design.md
        """

        if self.router is None or self.tools is None:
            return None

        decision = self.router.route(message, self.tools.list_tools())

        if decision is None:
            return None

        tool = self.tools.get_tool(decision["tool"])

        if tool is None:
            return None

        arguments = decision.get("arguments", {})

        if not isinstance(arguments, dict):
            return None

        required = tool.input_schema.get("required", [])

        if any(key not in arguments for key in required):
            return None

        allowed_keys = set(tool.input_schema.get("properties", {}))

        if allowed_keys and not set(arguments) <= allowed_keys:
            return None

        safety = getattr(self.tools.api, "safety", None)

        if is_dangerous(tool):
            if safety is None or self.confirm is None:
                return None

            if not safety.approvals.is_approved(tool.name):
                if not self.confirm(tool, arguments):
                    return (
                        f"Okay, I won't run {tool.name}."
                    )

                safety.approvals.approve(tool.name, once=True)

        result = self.tools.execute_tool(tool.name, **arguments)

        if not result.success:
            return f"I can't do that: {result.error}"

        return f"Done — {result.value}"
```

Update `send()` to try this step between `_maybe_remember` and building
the normal message list:

```python
        remember_response = self._maybe_remember(message)
        if remember_response is not None:
            self.conversation.add_user(message)
            self.conversation.add_assistant(remember_response)
            return remember_response

        route_response = self._maybe_route_tool_call(message)
        if route_response is not None:
            self.conversation.add_user(message)
            self.conversation.add_assistant(route_response)
            return route_response

        self.conversation.add_user(message)
        messages = self._build_messages(message)
```

Update `stream()` the same way:

```python
        remember_response = self._maybe_remember(message)
        if remember_response is not None:
            self.conversation.add_user(message)
            self.conversation.add_assistant(remember_response)
            yield remember_response
            return

        route_response = self._maybe_route_tool_call(message)
        if route_response is not None:
            self.conversation.add_user(message)
            self.conversation.add_assistant(route_response)
            yield route_response
            return

        self.conversation.add_user(message)
        messages = self._build_messages(message)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest -q tests/ai/test_chat.py -v`
Expected: PASS, all tests (existing + new).

If `test_routed_invalid_arguments_falls_through_to_normal_chat` fails
because `{"wrong_key": "code"}` doesn't actually violate
`make_close_tool()`'s schema the way intended: confirm the schema's
`"required": ["name"]` is present and `arguments` genuinely lacks
`"name"` — the test above already satisfies this (`{"wrong_key": ...}`
has no `"name"` key), so this should pass as written; if it doesn't,
re-check the `required` check in `_maybe_route_tool_call` is comparing
against `arguments` (the routed dict) and not `decision`.

- [ ] **Step 5: Run the full suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all tests pass.

- [ ] **Step 6: Version, changelog, commit, tag**

```bash
cd /home/lakshay/Desktop/RIYA
python - <<'PY'
from pathlib import Path
p = Path("src/riya/__init__.py")
p.write_text(p.read_text().replace('__version__ = "0.9.8"', '__version__ = "0.9.9"'), encoding="utf-8")
entry = """# v0.9.9 ChatService tool routing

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

"""
ch = Path("CHANGELOG.md")
ch.write_text(entry + ch.read_text(), encoding="utf-8")
PY
git add src/riya/ai/chat.py tests/ai/test_chat.py src/riya/__init__.py CHANGELOG.md
git commit -m "Wire model-driven tool routing into ChatService

_maybe_route_tool_call() tries after the existing !tool/remember
shortcuts: a routed tool validates against its schema, a dangerous
tool needs confirmation (argument-aware, ChatService's own callback —
not SafetyPolicy.check()'s pinned single-arg confirm), and execution
goes through the existing ToolExecutor/SafetyPolicy path unmodified.
Failure at any step falls through to the normal reply."
git tag -a v0.9.9 -m "v0.9.9 — ChatService tool routing"
```

- [ ] **Step 7: Push**

```bash
git push origin main
git push origin v0.9.9
```

---

### Task 4: Default tool registration

**Files:**
- Modify: `src/riya/ai/api.py`
- Create: `tests/ai/test_tool_service_registration.py`

**Interfaces:**
- Consumes: `create_application_tools()`, `create_process_tools()`, `create_system_info_tools()` (all existing, from `riya.tools.builtin`); `SafetyPolicy()` (existing, default constructor); `ToolRegistry()`, `ToolAPI(registry=, safety=)` (existing).
- Produces: `get_tool_service()` returns a `ToolService` whose registry contains exactly: `app.launch`, `app.open`, `app.exists`, `app.which`, `app.close`, `process.list`, `process.get`, `process.exists`, and every tool `create_system_info_tools()` returns — nothing else — with a real `SafetyPolicy` backing `.api.safety`. Task 5 consumes `get_tool_service()`'s return value as-is (no interface change, only its contents change).

- [ ] **Step 1: Write the failing test**

Create `tests/ai/test_tool_service_registration.py`:

```python
from riya.ai.api import get_tool_service, reset_state
from riya.tools.builtin import create_system_info_tools
from riya.tools.safety import SafetyPolicy


def teardown_function():
    reset_state()


def test_get_tool_service_registers_the_curated_set():
    service = get_tool_service()

    names = {tool.name for tool in service.list_tools()}

    expected = {
        "app.launch",
        "app.open",
        "app.exists",
        "app.which",
        "app.close",
        "process.list",
        "process.get",
        "process.exists",
    }
    expected |= {tool.name for tool in create_system_info_tools()}

    assert names == expected


def test_get_tool_service_does_not_register_process_kill_directly():
    service = get_tool_service()

    assert service.get_tool("process.kill") is None


def test_get_tool_service_does_not_register_shell():
    service = get_tool_service()

    names = {tool.name for tool in service.list_tools()}

    assert not any(name.startswith("shell.") for name in names)


def test_get_tool_service_does_not_register_filesystem_network_package_workspace():
    service = get_tool_service()

    names = {tool.name for tool in service.list_tools()}

    disallowed_prefixes = ("fs.", "filesystem.", "network.", "package.", "workspace.")

    assert not any(
        name.startswith(disallowed_prefixes) for name in names
    )


def test_get_tool_service_has_a_safety_policy():
    service = get_tool_service()

    assert isinstance(service.api.safety, SafetyPolicy)


def test_get_tool_service_is_memoized():
    first = get_tool_service()
    second = get_tool_service()

    assert first is second
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest -q tests/ai/test_tool_service_registration.py -v`
Expected: FAIL — `test_get_tool_service_registers_the_curated_set` fails
(`names == set()`, since `get_tool_service()` currently returns an empty
`ToolService()`).

- [ ] **Step 3: Implement default registration**

In `src/riya/ai/api.py`, add these imports at the top:

```python
from riya.tools.api import ToolAPI
from riya.tools.builtin import (
    create_application_tools,
    create_process_tools,
    create_system_info_tools,
)
from riya.tools.registry import ToolRegistry
from riya.tools.safety import SafetyPolicy
```

Replace `get_tool_service()`:

```python
def get_tool_service() -> ToolService:
    global _TOOL_SERVICE

    if _TOOL_SERVICE is None:
        registry = ToolRegistry()

        for tool in create_application_tools():
            registry.register(tool)

        # process.kill is deliberately not registered directly: the
        # model only ever reaches process control through app.close,
        # which resolves a friendly name server-side rather than
        # exposing a raw PID as something to guess at.
        for tool in create_process_tools():
            if tool.name != "process.kill":
                registry.register(tool)

        for tool in create_system_info_tools():
            registry.register(tool)

        api = ToolAPI(registry=registry, safety=SafetyPolicy())

        _TOOL_SERVICE = ToolService(api=api)

    return _TOOL_SERVICE
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest -q tests/ai/test_tool_service_registration.py -v`
Expected: PASS, all 6 tests.

- [ ] **Step 5: Run the full suite**

Run: `.venv/bin/python -m pytest -q`

Pay particular attention to `tests/ai/test_chat.py` and any other test
that calls `get_tool_service()`/`get_chat_service()`/`reset_state()` —
these now build real builtin tools instead of an empty registry, which
should be additive and not break anything, but confirm.

Expected: all tests pass.

- [ ] **Step 6: Version, changelog, commit, tag**

```bash
cd /home/lakshay/Desktop/RIYA
python - <<'PY'
from pathlib import Path
p = Path("src/riya/__init__.py")
p.write_text(p.read_text().replace('__version__ = "0.9.9"', '__version__ = "0.9.10"'), encoding="utf-8")
entry = """# v0.9.10 Default tool registration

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

"""
ch = Path("CHANGELOG.md")
ch.write_text(entry + ch.read_text(), encoding="utf-8")
PY
git add src/riya/ai/api.py tests/ai/test_tool_service_registration.py src/riya/__init__.py CHANGELOG.md
git commit -m "Register the curated tool set by default, with a real SafetyPolicy

get_tool_service() previously returned an empty registry with no
safety policy — routing (previous task) had nothing to route to and
nothing to gate execution. Registers application control, read-only
process/system inspection, and a real SafetyPolicy(); excludes
process.kill, shell, filesystem, network, package and workspace
tools from what the model can reach."
git tag -a v0.9.10 -m "v0.9.10 — Default tool registration"
```

- [ ] **Step 7: Push**

```bash
git push origin main
git push origin v0.9.10
```

---

### Task 5: Wire it into the real `chat` command, and document it

**Files:**
- Modify: `src/riya/ai/api.py`
- Modify: `src/riya/commands/chat.py`
- Modify: `docs/AI.md`

**Interfaces:**
- Consumes: `ToolRouter(backend)` (Task 1), `ChatService(..., router=, confirm=)` (Task 3), `get_tool_service()` (Task 4), `Tool.name`, `Tool.description`.
- Produces: `get_chat_service()` returns a `ChatService` with routing fully wired for real interactive use. No new public interface for later tasks — this is the plan's final integration task.

This task has no isolated unit to TDD in the usual sense (it wires
already-tested pieces together and adds a real `input()` prompt, which
is inherently interactive) — verify it with a live manual run instead of
a new automated test, exactly as was done earlier this session for the
existing `chat` command and `model download`/`model remove` (see
`docs/AI.md`'s existing pattern of live-verified CLI behavior).

- [ ] **Step 1: Wire the router into `get_chat_service()`**

In `src/riya/ai/api.py`, add an import:

```python
from riya.ai.router import ToolRouter
```

In `get_chat_service()`, construct a `ToolRouter` from the same backend
the manager already uses, and pass it (but not `confirm` — that's
command-specific, added in Step 2 below) into the `ChatService`
constructor:

```python
def get_chat_service() -> ChatService:
    global _CHAT

    if _CHAT is not None:
        return _CHAT

    manager = get_manager()
    registry = get_registry()
    storage = get_storage()

    for model in storage.list_models():
        if not registry.exists(model.name):
            registry.register(model)

    if manager.active_model is None:
        models = storage.list_models()

        if models:
            manager.load(models[0].name)

    router = ToolRouter(manager.backend)

    _CHAT = ChatService(
        manager,
        memory=get_memory_integration(),
        tools=get_tool_service(),
        settings=ModelConfig(),
        router=router,
    )

    return _CHAT
```

`confirm` is intentionally left unset here: `get_chat_service()` is also
used by non-interactive callers (e.g. `docs/AI.md`'s documented tests,
`riya.ai.api` unit tests) that shouldn't block on `input()`. Only the
interactive `chat` command wires a real `confirm` (Step 2). Per Task 3's
design, a `ChatService` with a router but no `confirm` routes but never
executes a dangerous tool — safe by construction.

- [ ] **Step 2: Wire a real confirmation prompt into `ChatCommand`**

Read `src/riya/commands/chat.py` in full before editing — it currently
builds `self.chat = get_chat_service()` lazily inside `run()`. Change it
to attach a real `confirm` callback to that service before the REPL
loop starts:

```python
from riya.ai.api import get_chat_service


class ChatCommand:
    name = "chat"
    description = "Start an interactive AI conversation."

    def __init__(self, chat=None):
        self.chat = chat

    def _confirm(self, tool, arguments) -> bool:
        formatted_arguments = ", ".join(
            f"{key}={value!r}" for key, value in arguments.items()
        )

        print()
        answer = input(
            f"Allow {tool.name}({formatted_arguments})? [y/N] "
        )

        return answer.strip().lower() in ("y", "yes")

    def run(self) -> None:
        if self.chat is None:
            self.chat = get_chat_service()

        self.chat.confirm = self._confirm

        print("RIYA Chat")
        print("Type /exit to leave, /clear to reset.")
        print()

        while True:
            try:
                message = input("You: ")
            except (EOFError, KeyboardInterrupt):
                print()
                return

            message = message.strip()

            if not message:
                continue

            if message == "/exit":
                return

            if message == "/clear":
                self.chat.clear()
                print("Conversation cleared.")
                print()
                continue

            print("RIYA: ", end="", flush=True)

            try:
                for chunk in self.chat.stream(message):
                    print(chunk, end="", flush=True)

                print()
                print()

            except KeyboardInterrupt:
                print()
                print("Generation interrupted.")
                print()

            except Exception as exc:
                print()
                print(f"Error: {exc}")
                print()


def chat_command(args):
    ChatCommand().run()
```

The only change from the existing file: the new `_confirm` method, and
`self.chat.confirm = self._confirm` set once before the loop starts
(after `self.chat` is resolved, whether injected via the constructor —
used by tests — or built by `get_chat_service()`).

- [ ] **Step 3: Run the full suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all tests pass (this task adds no new automated tests, per
the note above — it must not break any existing ones, in particular
anything in `tests/` that constructs a `ChatCommand` with an injected
`chat=` fake).

- [ ] **Step 4: Live manual verification**

This mirrors the live verification already done for `chat`/`model` this
session (see `docs/AI.md`'s CLI section, written from exactly this kind
of manual run). Run:

```bash
cd /home/lakshay/Desktop/RIYA
printf 'close vs code\ny\n/exit\n' | timeout 60 .venv/bin/python -c "
from riya.ai.api import get_chat_service, reset_state
from riya.commands.chat import ChatCommand
reset_state()
ChatCommand(chat=get_chat_service()).run()
"
```

Expected: a real spawned `code`-matching process (or, if none is
running, an empty-match reply) — confirm the `Allow app.close(name=...)?
[y/N]` prompt actually appears and actually gates execution: run it once
answering `n` and confirm nothing is closed, then once answering `y` (with
a real short-lived process spawned first, e.g. `sleep 60 &`, matched by a
name substring) and confirm it is.

If the model's routing choice for "close vs code" doesn't reliably route
to `app.close` (a real possibility — this was established as an open
reliability question in the spec, not a guarantee), that is expected and
not a bug in this task: try a more explicit phrasing (e.g. "please use
app.close to close anything matching 'sleep'") to verify the mechanism
end-to-end, since the mechanism — not the model's phrasing-sensitivity —
is what this task is responsible for.

- [ ] **Step 5: Document the feature**

In `docs/AI.md`, add a new section after the existing "## Tool
integration" section (which documents the `!tool` literal-prefix path)
and before "## CLI commands":

```markdown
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
unrecognized tool name, or arguments that don't validate against the
tool's `input_schema` all fail safe — `_maybe_route_tool_call` returns
`None` and the caller falls through to a normal reply, exactly as if no
tool had been mentioned.

**Confirmation is the actual safety boundary, not routing accuracy.**
Any tool flagged `is_dangerous` (`riya.tools.safety`) requires
confirmation unless already approved. `ChatService`'s `confirm`
constructor parameter is `(tool, arguments) -> bool` — argument-aware,
so a real prompt can show *what* will run, not just which tool. This is
deliberately a different callback from `SafetyPolicy.confirm`, which is
existing, tested code with a pinned single-argument `confirm(tool)`
shape (`tests/tools/test_v0815_confirmation.py`) that this feature does
not modify: on approval, `ChatService` pre-authorizes a one-shot
`ApprovalStore` entry (`safety.approvals.approve(tool.name, once=True)`)
and then executes through the existing, unmodified
`ToolService.execute_tool()` → `ToolExecutor.execute()` →
`SafetyPolicy.check()` path, which consumes that approval itself.

`riya/commands/chat.py`'s interactive `chat` command wires a real
`input()`-based `confirm` that prints the tool name and every argument
before reading a y/N line — `get_chat_service()` itself (used by
non-interactive callers too) leaves `confirm` unset, so a `ChatService`
built without the interactive command routes but never executes a
dangerous tool.

**Default tool set** (`riya/ai/api.py`'s `get_tool_service()`):
`app.launch`, `app.open`, `app.exists`, `app.which`, `app.close`,
`process.list`, `process.get`, `process.exists`, and every `system.*`
tool. Deliberately excluded: `process.kill` directly (only reachable
through `app.close`, which resolves a friendly name to a PID
server-side rather than asking the router to guess one), `shell.*`, and
`filesystem.*`/`network.*`/`package.*`/`workspace.*`. `app.close`
(`riya/tools/builtin/application.py`) is the one new tool this feature
added — a case-insensitive substring match against running process
names, reusing the same `psutil`/`os.kill` primitives
`process.py`'s `ProcessTool.kill` already uses.

This is Linux-only for now — `app.close`'s process matching is
platform-general (`psutil`), but this feature has not been verified on
macOS/Windows.
```

- [ ] **Step 6: Run the full suite one final time**

Run: `.venv/bin/python -m pytest -q`
Expected: all tests pass.

- [ ] **Step 7: Version, changelog, commit, tag**

```bash
cd /home/lakshay/Desktop/RIYA
python - <<'PY'
from pathlib import Path
p = Path("src/riya/__init__.py")
p.write_text(p.read_text().replace('__version__ = "0.9.10"', '__version__ = "0.9.11"'), encoding="utf-8")
entry = """# v0.9.11 Model-driven tool calling, wired into chat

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

"""
ch = Path("CHANGELOG.md")
ch.write_text(entry + ch.read_text(), encoding="utf-8")
PY
git add src/riya/ai/api.py src/riya/commands/chat.py docs/AI.md src/riya/__init__.py CHANGELOG.md
git commit -m "Wire model-driven tool calling into the interactive chat command

Real input()-based confirmation, showing the tool and its arguments,
completes the routing feature built across the last four commits.
Non-interactive get_chat_service() callers get routing with no
confirm — routes but never executes anything dangerous, by design."
git tag -a v0.9.11 -m "v0.9.11 — Model-driven tool calling, wired into chat"
```

- [ ] **Step 8: Push**

```bash
git push origin main
git push origin v0.9.11
```

---

## Self-Review Notes (completed during plan writing)

**Spec coverage:** every spec section has a task —
Architecture/protocol → Task 1; the one new tool → Task 2; ChatService
integration → Task 3; default registration → Task 4; confirmation UX +
docs → Task 5. The spec's error-handling table is covered across Task 1
(router-level failures) and Task 3 (lookup/schema/policy/decline
failures) tests. The spec's testing strategy's four bullets map exactly
to Tasks 1-3's test files plus Task 2's real-subprocess tests.

**Placeholder scan:** no TBD/TODO; every step has real code; Task 5's
manual-verification step is explicitly not a placeholder for an
automated test — it's flagged as the deliberate exception, with a
concrete command to run and a concrete outcome to check.

**Type/signature consistency, checked across tasks:**
`ToolRouter.__init__(backend, route_fn=None)` (Task 1) is what Task 3's
tests construct and what Task 5 wires with a real backend — matches.
`ToolRouter.route(message, tools) -> dict | None` (Task 1) is what Task
3's `_maybe_route_tool_call` calls — matches. `ApplicationLauncher.close
(name, force=False) -> dict` (Task 2) with `matched: list[dict]` is what
Task 3's `make_close_tool()` test double mirrors and what Task 5's docs
describe — matches. `ChatService(..., router=None, confirm=None)` (Task
3) is exactly what Task 5's `get_chat_service()`/`ChatCommand` changes
pass — matches. `ToolAPI.safety` (existing, read via `self.tools.api
.safety` in Task 3, never a new `ChatService` constructor parameter) is
consistent with the "Deviation from spec" section and is not
contradicted anywhere else in the plan.

"""plan -> act -> observe -> verify -> retry, up to a step budget.

Every tool call goes through the existing SafetyPolicy: dangerous tools need
confirmation first. Autonomous mode (opt-in) approves them automatically, but
the never-allowed list (wiping disks and so on) is checked before anything
runs and can not be switched off.
"""

from __future__ import annotations

import contextlib
import json
import platform
from dataclasses import dataclass, field

from riya.agent.adapter import JsonToolBackend
from riya.agent.audit import AuditLog
from riya.ai.generation import GenerationConfig
from riya.ai.toolturn import tool_spec
from riya.local.policy import allow_network
from riya.tools.never_allowed import check_call
from riya.tools.safety import RiskLevel, SafetyPolicy, risk_of

MAX_RESULT_CHARS = 4000

SYSTEM_PROMPT = """You are RIYA, an autonomous assistant that operates this computer for the user.
Computer: {os} ({machine}). Be brief.

Work like this:
1. Plan the few steps needed.
2. Act by calling tools. Prefer the specific tools over os.run.
   For anything on the screen: screen.read first, then screen.click / screen.type / screen.key; each action reports
   whether the screen changed, so read that and fix it if it did not.
   If no specific tool fits the job (do not fall back to a one-off os.run for a job you could do again), make a tool with
   forge.create_tool (a small Python run() function), then call it as mine.<name>.
3. Read each result. If a step failed, adjust and try another way.
4. Verify: after changing something, check it with a read-only tool.
5. When done, reply with a short plain-words summary and NO tool call.
Never claim success you did not observe. If something is impossible or was
declined by the user, say so plainly.
{memory}"""

VERIFY_NUDGE = (
    "Before you finish: verify the result with a read-only tool, or say why "
    "it is already verified. Then give the final plain summary."
)


@dataclass
class Step:
    index: int
    tool: str
    arguments: dict
    ok: bool
    output: str


@dataclass
class AgentResult:
    goal: str
    summary: str
    success: bool
    steps: list[Step] = field(default_factory=list)
    stopped: str = "done"  # done | budget | error


def to_text(value) -> str:
    if isinstance(value, str):
        text = value

    else:
        try:
            text = json.dumps(value, default=str)

        except (TypeError, ValueError):
            text = str(value)

    if len(text) > MAX_RESULT_CHARS:
        text = text[:MAX_RESULT_CHARS] + f"... [{len(text) - MAX_RESULT_CHARS} more chars cut]"

    return text


def print_event(kind: str, **data) -> None:
    """Default live step log."""

    if kind == "call":
        args = ", ".join(f"{k}={v!r}" for k, v in data["arguments"].items())
        print(f"  [{data['step']}] {data['tool']}({args})")

    elif kind == "result":
        mark = "ok" if data["ok"] else "FAILED"
        print(f"      -> {mark}: {data['output'][:200]}")

    elif kind == "thought" and data["text"]:
        print(f"  ... {data['text'][:200]}")

    elif kind == "verify":
        print("  [verify] checking the result")

    elif kind == "blocked":
        print(f"  [blocked] {data['reason']}")


class AgentLoop:
    def __init__(
        self,
        backend,
        tools,
        memory=None,
        confirm=None,
        autonomous: bool = False,
        max_steps: int = 12,
        on_event=print_event,
        audit: AuditLog | None = None,
        config: GenerationConfig | None = None,
        judge=None,
        gate=None,
        inbox=None,
    ):
        if not getattr(backend, "supports_tools", False):
            backend = JsonToolBackend(backend)

        self.backend = backend
        self.tools = tools
        self.memory = memory
        self.confirm = confirm
        self.autonomous = autonomous
        self.max_steps = max_steps
        self.on_event = on_event or (lambda kind, **data: None)
        self.audit = audit or AuditLog()
        self.config = config or GenerationConfig(temperature=0.2, max_tokens=1024)
        # judge(goal, steps, summary) -> (achieved, reason): a second opinion
        # from the local model on whether the goal was really met.
        self.judge = judge
        # gate(tool, arguments) -> True (run, no prompt) | False (do not run) | None (no opinion): hands-free mode's check
        self.gate = gate
        # inbox() -> list of notes the user added while this runs (already merged with the goal); each becomes a new instruction
        self.inbox = inbox
        self._gated = False
        self._current: tuple[str, dict] = ("", {})
        self._held: str | None = None

    # -- safety ----------------------------------------------------------

    def _safety_confirm(self, tool) -> bool:
        name, arguments = self._current

        if self._gated:
            self.audit.record("gate_approved", tool=name, arguments=arguments)

            return True

        if self.autonomous:
            self.audit.record("auto_approved", tool=name, arguments=arguments)

            return True

        if self.confirm is None:
            return False

        answer = self.confirm(tool, arguments)

        # A confirm callback that cannot ask anyone returns a hold id instead.
        if isinstance(answer, str):
            self._held = answer
            self.audit.record("held", tool=name, arguments=arguments, hold=answer)

            return False

        approved = bool(answer)
        self.audit.record("confirmed" if approved else "declined", tool=name, arguments=arguments)

        return approved

    def _install_safety(self):
        api = self.tools.api

        if api.safety is None:
            api.safety = SafetyPolicy()
            api.executor.safety = api.safety

        previous = api.safety.confirm
        api.safety.confirm = self._safety_confirm

        return previous

    # -- the loop --------------------------------------------------------

    def _recall(self, goal: str) -> str:
        if self.memory is None:
            return ""

        try:
            facts = self.memory.recall(goal, 5)

        except Exception:
            return ""

        if not facts:
            return ""

        return "\nThings you remember that may help:\n" + "\n".join(f"- {fact}" for fact in facts)

    def run(self, goal: str) -> AgentResult:
        specs = [tool_spec(tool) for tool in self.tools.list_tools(enabled_only=True)]

        messages = [
            {
                "role": "system",
                "content": SYSTEM_PROMPT.format(
                    os=f"{platform.system()} {platform.release()}",
                    machine=platform.machine(),
                    memory=self._recall(goal),
                ),
            },
            {"role": "user", "content": goal},
        ]

        self.audit.record("goal", goal=goal, autonomous=self.autonomous)

        previous_confirm = self._install_safety()
        result = AgentResult(goal=goal, summary="", success=False)

        try:
            self._loop(messages, specs, result)

        except Exception as error:
            result.summary = f"I could not finish: {error}"
            result.stopped = "error"
            self.audit.record("error", error=str(error))

        finally:
            self.tools.api.safety.confirm = previous_confirm

        self.audit.record(
            "finished", goal=goal, success=result.success, stopped=result.stopped,
            summary=result.summary, steps=len(result.steps),
        )
        self._remember(result)

        return result

    def _loop(self, messages, specs, result: AgentResult) -> None:
        mutated = False
        nudged = False
        judged = False
        step_no = 0

        for _ in range(self.max_steps + 1):
            for note in (self.inbox() if self.inbox is not None else ()):
                messages.append({"role": "user", "content": f"The user added to the task while you were working: {note}\n"
                                 "Carry on with that included. Do not redo steps that are already done."})
                self.on_event("note", text=note)

            fresh = [tool_spec(tool) for tool in self.tools.list_tools(enabled_only=True)]

            if len(fresh) != len(specs):
                specs[:] = fresh  # a tool made during this goal becomes usable on the next step

            turn = self.backend.chat_with_tools(messages, specs, self.config)
            messages.append(turn.to_message())

            if turn.text:
                self.on_event("thought", text=turn.text)

            if not turn.tool_calls:
                if mutated and not nudged and step_no < self.max_steps:
                    nudged = True
                    self.on_event("verify")
                    messages.append({"role": "user", "content": VERIFY_NUDGE})
                    continue

                summary = turn.text.strip() or "Done."

                if self.judge and result.steps and not judged and step_no < self.max_steps:
                    judged = True
                    achieved, reason = self._judge(result, summary)

                    if not achieved:
                        self.on_event("verify")
                        messages.append({"role": "user", "content": (
                            f"A checker doubts the goal is met: {reason} Fix it with more steps, "
                            "or explain plainly why it cannot be done.")})
                        continue

                result.summary = summary
                result.success = not self._last_failed(result)
                return

            for call in turn.tool_calls:
                if step_no >= self.max_steps:
                    # Every tool call needs an answer or the provider
                    # rejects the conversation.
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.id,
                            "name": call.name,
                            "content": "ERROR: skipped, step budget used up",
                        }
                    )
                    continue

                step_no += 1
                ok, output, changed = self._dispatch(call, step_no)
                mutated = mutated or changed
                result.steps.append(Step(step_no, call.name, call.arguments, ok, output))
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "name": call.name,
                        "content": output if ok else f"ERROR: {output}",
                    }
                )

            if step_no >= self.max_steps:
                break

        # Budget used: get an honest summary instead of silence.
        result.stopped = "budget"
        messages.append(
            {
                "role": "user",
                "content": "Step budget used up. Summarise in plain words what is done "
                "and what is not. Do not call tools.",
            }
        )
        final = self.backend.chat_with_tools(messages, [], self.config)
        result.summary = final.text.strip() or "I ran out of steps before finishing."
        result.success = False

    def _judge(self, result: AgentResult, summary: str):
        try:
            achieved, reason = self.judge(result.goal, result.steps, summary)
            self.audit.record("self_check", achieved=achieved, reason=reason)

            return bool(achieved), reason

        except Exception:
            return True, ""

    @staticmethod
    def _last_failed(result: AgentResult) -> bool:
        return bool(result.steps) and not result.steps[-1].ok

    def _dispatch(self, call, step_no: int):
        tool = self.tools.get_tool(call.name)
        arguments = call.arguments if isinstance(call.arguments, dict) else {}

        self.on_event("call", step=step_no, tool=call.name, arguments=arguments)

        if tool is None:
            output = f"No tool named '{call.name}'."

            return self._finish_call(call, arguments, False, output, False)

        blocked = check_call(call.name, arguments)

        if blocked:
            self.on_event("blocked", reason=blocked)
            self.audit.record("blocked", tool=call.name, arguments=arguments, reason=blocked)
            output = f"BLOCKED: '{blocked}' is never allowed."

            return self._finish_call(call, arguments, False, output, False)

        changing = risk_of(tool) in (RiskLevel.MODERATE, RiskLevel.DANGEROUS)
        self._current = (call.name, arguments)
        self._gated = False

        if self.gate is not None and changing:
            allowed = self.gate(tool, arguments)

            if allowed is False:
                self.audit.record("gate_refused", tool=call.name, arguments=arguments)

                return self._finish_call(call, arguments, False,
                                         "NOT RUN: it was not clear this is what the user asked for, or they did not approve it. "
                                         "Do not try it another way; tell the user it was not done.", False)

            self._gated = allowed is True

        # A tool the user asked for may use the network even when RIYA is
        # offline; the AI itself never can.
        wants_net = "network" in [c.lower() for c in tool.metadata.capabilities]

        try:
            with (allow_network() if wants_net else contextlib.nullcontext()):
                outcome = self.tools.execute_tool(call.name, **arguments)

        except TypeError as error:
            return self._finish_call(call, arguments, False, f"Bad arguments: {error}", False)

        if outcome.success:
            return self._finish_call(call, arguments, True, to_text(outcome.value), changing)

        if self._held:
            held, self._held = self._held, None

            return self._finish_call(call, arguments, False,
                                     f"HELD for approval (id {held}). It will run only after the user approves it "
                                     f"(riya approvals approve {held}). Tell the user it is waiting.", False)

        return self._finish_call(call, arguments, False, to_text(outcome.error), False)

    def _finish_call(self, call, arguments, ok, output, changed):
        self.on_event("result", ok=ok, output=output)
        self.audit.record("tool", tool=call.name, arguments=arguments, ok=ok, output=output[:500])

        return ok, output, changed

    def _remember(self, result: AgentResult) -> None:
        if self.memory is None or not result.summary:
            return

        try:
            status = "succeeded" if result.success else "did not finish"
            self.memory.remember(
                f"Goal '{result.goal}' {status}: {result.summary}",
                importance=1,
                tags=["agent", "outcome"],
            )

        except Exception:
            pass

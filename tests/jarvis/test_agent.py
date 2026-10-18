import pytest

from riya.ai.tool_service import ToolService
from riya.jarvis.agent import Agent
from riya.jarvis.audit import AuditLog
from riya.jarvis.brain import ScriptedBrain, Step, ToolCall
from riya.tools.api import ToolAPI
from riya.tools.builtin.helpers import make_tool, props, s
from riya.tools.registry import ToolRegistry
from riya.tools.safety import SafetyPolicy


def call(name, args=None, id="c1"):
    return ToolCall(id, name, args or {})


def tool_step(*calls, text=""):
    return Step(text=text, tool_calls=list(calls), stop="tool_use")


def answer(text):
    return Step(text=text)


class Env:
    """A tool service with one tool of every flavour, recording what ran."""

    def __init__(self):
        self.ran = []
        registry = ToolRegistry()

        def record(name):
            def handler(x):
                self.ran.append((name, {"x": x}))
                return {"name": name, "x": x}

            return handler

        schema = props(["x"], x=s("x"))

        for name, risk, tags in [
            ("t.safe", "safe", ()),
            ("t.danger", "dangerous", ()),
            ("input.click", "moderate", ("needs-consent",)),
            ("input.type", "moderate", ("needs-consent",)),
            ("power.off", "dangerous", ("always-confirm",)),
        ]:
            registry.register(make_tool(name, "d", record(name), schema, risk=risk, tags=tags))

        self.safety = SafetyPolicy()
        self.service = ToolService(api=ToolAPI(registry=registry, safety=self.safety))


@pytest.fixture
def env():
    return Env()


def run(env, steps, *, autonomy="supervised", confirm=None, **kwargs):
    brain = kwargs.pop("brain", None) or ScriptedBrain(steps)
    agent = Agent(brain, env.service, autonomy=autonomy, confirm=confirm, **kwargs)

    return agent, agent.run("go")


def test_answers_without_tools(env):
    _, result = run(env, [answer("Hello")])

    assert result.answer == "Hello" and result.stopped == "done" and result.steps == 1


def test_multi_step_loop_feeds_results_back(env):
    brain = ScriptedBrain([tool_step(call("t.safe", {"x": 1})), tool_step(call("t.safe", {"x": 2}, "c2")), answer("done")])
    agent, result = run(env, None, brain=brain)

    assert env.ran == [("t.safe", {"x": 1}), ("t.safe", {"x": 2})]
    assert result.steps == 3 and len(result.tool_calls) == 2

    # Second think() saw the first tool result.
    seen = brain.calls[1]["messages"][-1]["content"][0]

    assert seen["type"] == "tool_result" and seen["tool_use_id"] == "c1" and '"x": 1' in seen["content"]


def test_dangerous_tool_is_declined_with_nobody_to_ask(env):
    _, result = run(env, [tool_step(call("t.danger", {"x": 1})), answer("couldn't")])

    assert env.ran == []
    assert result.tool_calls[0]["approved"] == "denied"
    assert "nobody is available" in result.tool_calls[0]["result"]


def test_dangerous_tool_runs_after_user_approves(env):
    asked = []

    def confirm(tool, arguments):
        asked.append((tool.name, arguments))
        return True

    _, result = run(env, [tool_step(call("t.danger", {"x": 1})), answer("ok")], confirm=confirm)

    assert asked == [("t.danger", {"x": 1})]
    assert env.ran == [("t.danger", {"x": 1})]
    assert result.tool_calls[0]["approved"] == "user"


def test_declined_confirmation_blocks_the_tool(env):
    _, result = run(env, [tool_step(call("t.danger", {"x": 1})), answer("ok")], confirm=lambda t, a: False)

    assert env.ran == []
    assert "declined" in result.tool_calls[0]["result"]


def test_approval_is_one_shot_not_standing(env):
    answers = iter([True, False])
    steps = [tool_step(call("t.danger", {"x": 1})), tool_step(call("t.danger", {"x": 2}, "c2")), answer("ok")]
    run(env, steps, confirm=lambda t, a: next(answers))

    assert env.ran == [("t.danger", {"x": 1})]
    assert not env.safety.approvals.is_approved("t.danger")


def test_failed_dispatch_does_not_leak_an_approval(env):
    # Bad-argument calls are rejected before approval is granted, but a tool
    # that fails inside SafetyPolicy's reach must also leave no approval behind.
    env.service.api.registry.get("t.danger").disable()
    run(env, [tool_step(call("t.danger", {"x": 1})), answer("ok")], autonomy="autonomous")

    assert not env.safety.approvals.is_approved("t.danger")
    assert env.ran == []


def test_autonomous_mode_runs_dangerous_without_asking(env):
    asked = []
    _, result = run(
        env,
        [tool_step(call("t.danger", {"x": 1})), answer("ok")],
        autonomy="autonomous",
        confirm=lambda t, a: asked.append(1) or True,
    )

    assert asked == [] and env.ran == [("t.danger", {"x": 1})]
    assert result.tool_calls[0]["approved"] == "auto"


def test_always_confirm_asks_even_when_autonomous(env):
    asked = []
    run(env, [tool_step(call("power.off", {"x": 1})), answer("ok")], autonomy="autonomous",
        confirm=lambda t, a: asked.append(t.name) or False)

    assert asked == ["power.off"] and env.ran == []


def test_always_confirm_is_denied_when_unattended_even_if_autonomous(env):
    run(env, [tool_step(call("power.off", {"x": 1})), answer("ok")], autonomy="autonomous", confirm=None)

    assert env.ran == []


def test_consent_is_asked_once_per_group_per_session(env):
    asked = []
    steps = [
        tool_step(call("input.click", {"x": 1})),
        tool_step(call("input.type", {"x": 2}, "c2")),
        answer("ok"),
    ]
    run(env, steps, confirm=lambda t, a: asked.append(t.name) or True)

    assert asked == ["input.click"]  # input.type shares the "input" consent
    assert len(env.ran) == 2


def test_declined_consent_is_asked_again_next_time(env):
    asked = []
    steps = [tool_step(call("input.click", {"x": 1})), tool_step(call("input.click", {"x": 1}, "c2")), answer("ok")]
    run(env, steps, confirm=lambda t, a: asked.append(1) or False)

    assert len(asked) == 2 and env.ran == []


def test_autonomous_skips_consent(env):
    run(env, [tool_step(call("input.click", {"x": 1})), answer("ok")], autonomy="autonomous")

    assert env.ran == [("input.click", {"x": 1})]


def test_confirm_callback_failure_means_no(env):
    def broken(tool, arguments):
        raise RuntimeError("terminal closed")

    _, result = run(env, [tool_step(call("t.danger", {"x": 1})), answer("ok")], confirm=broken)

    assert env.ran == [] and "approval failed" in result.tool_calls[0]["result"]


# ---- argument handling ----

def test_unknown_tool_missing_and_extra_arguments_are_reported_to_the_model(env):
    steps = [
        tool_step(call("nope.nope", {}, "a"), call("t.safe", {}, "b"), call("t.safe", {"x": 1, "y": 2}, "c")),
        answer("ok"),
    ]
    brain = ScriptedBrain(steps)
    _, result = run(env, None, brain=brain)

    results = brain.calls[1]["messages"][-1]["content"]

    assert "No tool named" in results[0]["content"]
    assert "Missing required" in results[1]["content"]
    assert "Unknown argument" in results[2]["content"]
    assert all(r["is_error"] for r in results)
    assert env.ran == []


def test_argument_named_name_does_not_collide_with_execute_tool():
    registry = ToolRegistry()
    seen = []
    registry.register(make_tool("app.close", "d", lambda name, force=False: seen.append((name, force)) or "closed",
                                props(["name"], name=s("n"), force={"type": "boolean"}), risk="safe"))
    service = ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))
    agent = Agent(ScriptedBrain([tool_step(call("app.close", {"name": "firefox"})), answer("ok")]), service)
    agent.run("close it")

    assert seen == [("firefox", False)]


def test_tool_exceptions_become_error_results_not_crashes(env):
    registry = env.service.api.registry
    registry.register(make_tool("t.boom", "d", lambda: 1 / 0, risk="safe"))
    brain = ScriptedBrain([tool_step(call("t.boom")), answer("it failed")])
    _, result = run(env, None, brain=brain)

    assert result.answer == "it failed"
    assert brain.calls[1]["messages"][-1]["content"][0]["is_error"] is True


# ---- images ----

def test_screenshots_are_attached_as_images_for_vision_brains():
    registry = ToolRegistry()
    registry.register(make_tool("screen.capture", "d", lambda: {"width": 10, "_image": "QUJD"}, risk="safe"))
    service = ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))
    brain = ScriptedBrain([tool_step(call("screen.capture")), answer("I see a desktop")])
    Agent(brain, service).run("look")

    content = brain.calls[1]["messages"][-1]["content"][0]["content"]

    assert content[1]["type"] == "image" and content[1]["source"]["data"] == "QUJD"
    assert "_image" not in content[0]["text"]


def test_images_are_dropped_for_brains_that_cannot_see():
    registry = ToolRegistry()
    registry.register(make_tool("screen.capture", "d", lambda: {"width": 10, "_image": "QUJD"}, risk="safe"))
    service = ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))
    brain = ScriptedBrain([tool_step(call("screen.capture")), answer("meh")])
    brain.vision = False
    Agent(brain, service).run("look")

    content = brain.calls[1]["messages"][-1]["content"][0]["content"]

    assert isinstance(content, str) and "cannot see" in content and "QUJD" not in content


def test_huge_tool_output_is_truncated(env):
    env.service.api.registry.register(make_tool("t.big", "d", lambda: "x" * 50_000, risk="safe"))
    brain = ScriptedBrain([tool_step(call("t.big")), answer("ok")])
    run(env, None, brain=brain)

    assert len(brain.calls[1]["messages"][-1]["content"][0]["content"]) < 13_000


# ---- loop control ----

def test_max_steps_stops_a_runaway_loop(env):
    steps = [tool_step(call("t.safe", {"x": i}, f"c{i}"), text=f"try {i}") for i in range(10)]
    _, result = run(env, steps, max_steps=3)

    assert result.stopped == "max_steps" and result.steps == 3 and len(env.ran) == 3


def test_cancel_stops_after_current_call_and_answers_every_tool_use(env):
    brain = ScriptedBrain([tool_step(call("t.safe", {"x": 1}, "a"), call("t.safe", {"x": 2}, "b")), answer("never")])
    agent = Agent(brain, env.service)
    original = env.service.execute_tool

    def cancelling(*args, **kwargs):
        agent.cancel()
        return original(*args, **kwargs)

    env.service.execute_tool = cancelling
    result = agent.run("go")

    assert result.stopped == "cancelled"
    ids = [b["tool_use_id"] for b in agent.messages[-1]["content"]]

    assert ids == ["a", "b"]  # the skipped call still got an (error) result


def test_brain_exception_is_reported_and_history_rolled_back(env):
    class Down(ScriptedBrain):
        def think(self, *a):
            raise ConnectionError("offline")

    agent = Agent(Down([]), env.service)
    result = agent.run("hi")

    assert result.stopped == "error" and "offline" in result.answer
    assert agent.messages == []


def test_refusal_rolls_back_the_turn(env):
    agent, result = run(env, [Step(text="declined", stop="refusal")])

    assert result.stopped == "refused" and agent.messages == []


def test_keyboard_interrupt_leaves_history_valid(env):
    class Interrupted(ScriptedBrain):
        def think(self, *a):
            raise KeyboardInterrupt

    agent = Agent(Interrupted([]), env.service)

    with pytest.raises(KeyboardInterrupt):
        agent.run("hi")

    assert agent.messages == []


def test_history_persists_across_runs_and_reset_clears(env):
    agent = Agent(ScriptedBrain([answer("one"), answer("two")]), env.service)
    agent.run("a")
    agent.run("b")

    assert len(agent.messages) == 4

    agent.reset()
    assert agent.messages == []


def test_empty_goal_rejected(env):
    with pytest.raises(ValueError):
        Agent(ScriptedBrain([]), env.service).run("   ")


# ---- context ----

def test_context_includes_time_and_memories(env):
    class Memory:
        def recall(self, query, limit=3):
            return ["likes tea"]

    brain = ScriptedBrain([answer("ok")])
    Agent(brain, env.service, memory=Memory()).run("make a drink")

    first = brain.calls[0]["messages"][0]["content"]

    assert "Now:" in first and "likes tea" in first and first.endswith("make a drink")


def test_long_history_is_compacted_into_a_fresh_conversation(env):
    brain = ScriptedBrain([answer("first"), answer("SUMMARY TEXT"), answer("second")])
    brain.context_chars = 100
    agent = Agent(brain, env.service)
    agent.run("x" * 200)
    result = agent.run("next")

    assert result.answer == "second"
    assert agent.messages[0]["content"].startswith("[Earlier conversation]\nSUMMARY TEXT")
    assert len(agent.messages) == 4  # summary, ack, new user, new answer


# ---- audit ----

def test_every_goal_tool_and_answer_is_audited(env, tmp_path):
    audit = AuditLog(tmp_path / "audit.jsonl")
    run(env, [tool_step(call("t.safe", {"x": 1})), answer("done")], audit=audit)
    events = [e["event"] for e in audit.tail()]

    assert events == ["goal", "tool", "answer"]
    assert audit.tail()[1]["tool"] == "t.safe"


def test_audit_clips_long_values_and_never_stores_images(tmp_path):
    audit = AuditLog(tmp_path / "a.jsonl")
    audit.record("tool", result="y" * 5000, data={"_image": "AAAA", "ok": 1})
    entry = audit.tail()[0]

    assert len(entry["result"]) < 2100 and entry["data"] == {"ok": 1}


# ---- local-model features ----

def big_env(count=40):
    """A service with many tools, like the real one."""

    registry = ToolRegistry()
    seen = []

    for i in range(count):
        registry.register(make_tool(f"grp{i % 8}.tool{i}", f"does thing {i}", lambda x="": seen.append(i) or "ok",
                                    props(x=s("x")), risk="safe"))

    registry.register(make_tool("time.now", "now", lambda: "noon", risk="safe"))
    registry.register(make_tool("home.turn_on", "Turn on a light", lambda x="": "on", props(x=s("x")), risk="safe"))

    return ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy())), seen


def test_brains_with_a_tool_limit_see_a_subset_plus_the_finder():
    service, _ = big_env()
    brain = ScriptedBrain([answer("ok")])
    brain.max_tools = 6
    Agent(brain, service).run("turn on the lamp")
    offered = brain.calls[0]["tools"]

    assert len(offered) <= 7 and "tools.find" in offered and "time.now" in offered
    assert "home.turn_on" in offered  # the wording asked for it
    assert "tools.find" in brain.calls[0]["system"]  # and the model is told about the finder


def test_tools_find_unlocks_more_tools_for_the_rest_of_the_run():
    service, _ = big_env()
    brain = ScriptedBrain([
        tool_step(call("tools.find", {"query": "grp3 thing"})),
        answer("done"),
    ])
    brain.max_tools = 6
    agent = Agent(brain, service)
    result = agent.run("hello")

    result_text = brain.calls[1]["messages"][-1]["content"][0]["content"]

    assert "Now available" in result_text and result.stopped == "done"
    assert any(n.startswith("grp3.") for n in brain.calls[1]["tools"])
    assert not any(n.startswith("grp3.") for n in brain.calls[0]["tools"])


def test_tools_find_validates_its_argument():
    service, _ = big_env()
    brain = ScriptedBrain([tool_step(call("tools.find", {})), answer("ok")])
    brain.max_tools = 6
    Agent(brain, service).run("hello")

    assert "short description" in brain.calls[1]["messages"][-1]["content"][0]["content"]


def test_no_subsetting_for_brains_without_a_limit(env):
    brain = ScriptedBrain([answer("ok")])
    Agent(brain, env.service).run("x")

    assert "tools.find" not in brain.calls[0]["tools"] and "tools.find" not in brain.calls[0]["system"]


class FakeVision:
    def __init__(self):
        self.asked = []

    def describe(self, image, question=""):
        self.asked.append((image, question))
        return "A terminal. The OK button is at (120, 40)."


def screenshot_service():
    registry = ToolRegistry()
    registry.register(make_tool("screen.capture", "d", lambda question="": {"width": 4, "_image": "QUJD"},
                                props(question=s("q")), risk="safe"))

    return ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))


def test_text_only_brain_gets_screenshots_described_by_the_vision_model():
    brain = ScriptedBrain([tool_step(call("screen.capture", {"question": "where is OK?"})), answer("It is at 120,40")])
    brain.vision = False
    vision = FakeVision()
    Agent(brain, screenshot_service(), vision=vision).run("find the OK button")
    content = brain.calls[1]["messages"][-1]["content"][0]["content"]

    assert vision.asked == [("QUJD", "where is OK?")]
    assert isinstance(content, str) and "OK button is at (120, 40)" in content and "QUJD" not in content


def test_a_failing_vision_model_does_not_break_the_turn():
    class Broken:
        def describe(self, *a):
            raise RuntimeError("out of memory")

    brain = ScriptedBrain([tool_step(call("screen.capture")), answer("sorry")])
    brain.vision = False
    result = Agent(brain, screenshot_service(), vision=Broken()).run("look")

    assert "vision model failed: out of memory" in brain.calls[1]["messages"][-1]["content"][0]["content"]
    assert result.stopped == "done"


def test_a_seeing_brain_does_not_use_the_vision_helper():
    brain = ScriptedBrain([tool_step(call("screen.capture")), answer("ok")])
    vision = FakeVision()
    Agent(brain, screenshot_service(), vision=vision).run("look")

    assert vision.asked == [] and brain.calls[1]["messages"][-1]["content"][0]["content"][1]["type"] == "image"


def test_identical_repeated_calls_are_stopped(env):
    steps = [tool_step(call("t.safe", {"x": 1}, f"c{i}")) for i in range(6)] + [answer("gave up")]
    brain = ScriptedBrain(steps)
    _, result = run(env, None, brain=brain, max_steps=10)

    assert len(env.ran) == 3  # the 4th+ identical call never runs
    assert "exact call" in brain.calls[4]["messages"][-1]["content"][0]["content"]


def test_different_arguments_are_not_treated_as_repeats(env):
    steps = [tool_step(call("t.safe", {"x": i}, f"c{i}")) for i in range(6)] + [answer("ok")]
    run(env, steps, max_steps=10)

    assert len(env.ran) == 6


def test_tool_output_limit_scales_with_a_small_context(env):
    env.service.api.registry.register(make_tool("t.big", "d", lambda: "x" * 10_000, risk="safe"))
    brain = ScriptedBrain([tool_step(call("t.big")), answer("ok")])
    brain.context_chars = 2_000
    run(env, None, brain=brain)

    assert len(brain.calls[1]["messages"][-1]["content"][0]["content"]) < 1_600


# ---- per-site consent ----

def site_env():
    registry = ToolRegistry()
    visited = []

    for name in ("browser.click", "browser.type"):
        registry.register(make_tool(name, "d", lambda x="": visited.append(x) or "ok", props(x=s("x")),
                                    risk="moderate", tags=("needs-consent", "per-site")))

    return ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy())), visited


def test_browser_consent_is_asked_once_per_website():
    service, visited = site_env()
    site = {"now": "shop.example"}
    asked = []

    def confirm(tool, arguments):
        asked.append((tool.name, arguments.get("on_site")))
        return True

    steps = [
        tool_step(call("browser.click", {"x": "1"}, "a")),                 # shop.example: ask
        tool_step(call("browser.type", {"x": "2"}, "b")),                  # same site, same group: no ask
        tool_step(call("browser.click", {"x": "3"}, "c")),
        answer("done"),
    ]
    agent = Agent(ScriptedBrain(steps), service, confirm=confirm, site_of=lambda: site["now"])
    agent.run("buy it")

    assert asked == [("browser.click", "shop.example")] and visited == ["1", "2", "3"]

    site["now"] = "bank.example"
    agent.brain = ScriptedBrain([tool_step(call("browser.click", {"x": "9"}, "d")), answer("ok")])
    agent.run("now this")

    assert asked[-1] == ("browser.click", "bank.example") and len(asked) == 2  # a new site asks again


def test_a_declined_site_does_not_unlock_the_next_call():
    service, visited = site_env()
    steps = [tool_step(call("browser.click", {"x": "1"}, "a")), tool_step(call("browser.click", {"x": "2"}, "b")), answer("ok")]
    asked = []
    Agent(ScriptedBrain(steps), service, confirm=lambda t, a: asked.append(1) or False, site_of=lambda: "evil.example").run("go")

    assert visited == [] and len(asked) == 2


def test_unattended_runs_cannot_click_in_the_browser():
    service, visited = site_env()
    Agent(ScriptedBrain([tool_step(call("browser.click", {"x": "1"})), answer("no")]), service,
          confirm=None, site_of=lambda: "any.example").run("go")

    assert visited == []


def test_autonomous_mode_skips_site_consent():
    service, visited = site_env()
    Agent(ScriptedBrain([tool_step(call("browser.click", {"x": "1"})), answer("ok")]), service,
          autonomy="autonomous", site_of=lambda: "any.example").run("go")

    assert visited == ["1"]


def test_underscore_tool_names_resolve_even_when_not_in_this_turns_subset():
    service, _ = big_env()
    brain = ScriptedBrain([tool_step(call("home_turn_on", {"x": "lamp"})), answer("ok")])
    brain.max_tools = 4  # home.turn_on is not offered for this request
    _, result = None, Agent(brain, service).run("hello")

    assert result.tool_calls[0]["tool"] == "home.turn_on" and result.tool_calls[0]["success"] is True


def test_an_invented_underscore_name_is_still_rejected(env):
    brain = ScriptedBrain([tool_step(call("rm_everything", {})), answer("ok")])
    _, result = run(env, None, brain=brain)

    assert "No tool named" in result.tool_calls[0]["result"]

"""1.23 SELF-TEACH: a failed goal makes RIYA search, read, write a tool/steps with the local model, try it once and keep it."""

import pytest

from riya.agent.loop import AgentLoop, AgentResult, Step
from riya.agent.selfteach import GIVE_UP_AFTER, TaughtStore, Teacher, goal_key, parse_plan
from riya.agent.skills import SkillStore
from riya.agent.toolset import build_tool_service
from riya.forge import Forge

GOAL = "tell me the sha256 of the word riya"

TOOL_PLAN = """APPROACH: tool
NAME: sha_of_word
DESCRIPTION: The sha256 hex digest of a word
PARAMETERS: {"word": {"type": "string"}}
REQUIRED: word
NETWORK: no
CHANGES_SYSTEM: no
ARGUMENTS: {"word": "riya"}
CODE:
```python
import hashlib

def run(word):
    return {"sha256": hashlib.sha256(word.encode()).hexdigest()}

def test():
    assert run("a")["sha256"].startswith("ca978112")
```
"""

BROKEN_PLAN = TOOL_PLAN.replace("ca978112", "00000000")


class Web:
    def __init__(self):
        self.searches, self.reads = [], []

    def search(self, query):
        self.searches.append(query)

        return [{"title": "How to hash", "url": f"https://howto.example/{len(self.searches)}-{i}", "snippet": "use hashlib"} for i in range(3)]

    def read(self, url):
        self.reads.append(url)

        return {"title": "Hashing", "text": "Use python hashlib.sha256(word.encode()).hexdigest()"}


@pytest.fixture
def env(tmp_path):
    tools = build_tool_service()
    loop = AgentLoop(object(), tools, autonomous=True)
    loop.backend = None
    web = Web()
    clock = {"t": 0.0}
    prompts = []
    events = []
    answers = []
    queries = []
    verdicts = []

    def ask(prompt):
        if "ONE web search query" in prompt:
            return "" if not queries else queries.pop(0)

        if "VERIFY:" in prompt:
            return verdicts.pop(0) if verdicts else "yes"

        prompts.append(prompt)

        return answers.pop(0) if answers else "APPROACH: none\nNEED: nothing"

    def make(goal=GOAL, **kw):
        return Teacher(goal, loop, tools, None, on_event=lambda kind, **d: events.append((kind, d)), memory=kw.pop("memory", None),
                       store=store, skills=skills, forge=forge, search=web.search, read=web.read, ask=ask, clock=lambda: clock["t"], **kw)

    store = TaughtStore(tmp_path / "taught.json", clock=lambda: clock["t"])
    skills = SkillStore(tmp_path / "skills.json")
    forge = Forge(tmp_path / "tools")

    class E:
        pass

    e = E()
    e.queries, e.verdicts = queries, verdicts
    e.make, e.web, e.clock, e.prompts, e.events, e.answers, e.store, e.skills, e.forge, e.tools = make, web, clock, prompts, events, answers, store, skills, forge, tools

    return e


def failed(goal=GOAL, summary="I have no tool for that."):
    return AgentResult(goal=goal, summary=summary, success=False, steps=[Step(1, "riya.recall", {}, False, "nothing")])


class Mem:
    def __init__(self):
        self.facts = []

    def remember(self, text, importance=1, tags=None):
        self.facts.append(text)


def test_parse_plan_forms():
    plan = parse_plan(TOOL_PLAN)
    assert plan["approach"] == "tool" and plan["name"] == "sha_of_word" and plan["required"] == ["word"] and plan["arguments"] == {"word": "riya"}
    assert "def run(word)" in plan["code"] and plan["network"] is False
    assert parse_plan("APPROACH: steps\nSTEP: echo hi\nSTEP: date")["steps"] == ["echo hi", "date"]
    assert parse_plan("APPROACH: none\nNEED: a sound card")["need"] == "a sound card"
    assert parse_plan("I think you should google it") is None
    assert parse_plan("APPROACH: tool\nNAME: x") is None
    assert parse_plan('{"approach": "steps", "steps": ["uname -a"]}')["steps"] == ["uname -a"]


def test_goal_key_ignores_context_and_filler():
    assert goal_key("Riya, please tell me the SHA256 of the word riya!\n(Earlier in this chat: x)") == goal_key(GOAL.replace("tell me", "tell me"))
    assert goal_key("open it") == "open it"


def test_first_failure_learns_then_second_time_is_instant_without_the_web(env):
    memory = Mem()
    env.answers.append(TOOL_PLAN)
    result = env.make(memory=memory).learn(failed())
    assert result.success and "learned" in result.summary and "e3b0c442" not in result.summary
    assert len(env.web.searches) == 1 and len(env.web.reads) == 2
    # saved as a forge tool, a skill, a taught-ability and a memory note
    assert env.forge.meta("sha_of_word")["tested"]
    [(name, skill)] = env.skills.all().items()
    assert name.startswith("taught-") and skill["steps"] == [{"tool": "mine.sha_of_word", "arguments": {"word": "riya"}}]
    assert env.store.find(GOAL) is not None and env.store.lessons(GOAL) == []
    assert memory.facts and "mine.sha_of_word" in memory.facts[0]
    # the owner heard what was going on
    says = [d["arguments"]["say"] for kind, d in env.events if kind == "call" and d["tool"] == "learn.note"]
    assert says[0].startswith("I don't know how yet") and "I learned how to" in says[-1]
    assert any(k == "call" and d["tool"] == "web.search" and d["arguments"]["query"] == "how to tell sha256 of word riya on Linux command line" for k, d in env.events)

    # the same ask again (even with chat context): no web, no model
    searches, prompts = len(env.web.searches), len(env.prompts)
    again = env.make(goal=GOAL + "\n(Earlier in this chat: hi)").known()
    assert again is not None and again.success and len(again.summary) > 0 and "sha256" in again.summary
    assert (len(env.web.searches), len(env.prompts)) == (searches, prompts)
    assert env.store.find(GOAL)[1]["uses"] == 1
    assert env.make(goal="what is the weather on mars").known() is None


def test_a_dead_end_is_kept_as_a_lesson_and_a_different_approach_is_tried(env):
    env.answers += [BROKEN_PLAN, TOOL_PLAN]
    result = env.make().learn(failed())
    assert result.success
    assert len(env.web.searches) == 2  # a different search for the second try
    assert "did NOT work" in env.prompts[1] and "failed its own test" in env.prompts[1]
    assert env.store.lessons(GOAL) == []  # success clears the dead ends


def test_gives_up_after_the_tries_and_says_what_it_tried(env):
    env.answers += [BROKEN_PLAN, "nonsense", "APPROACH: none\nNEED: an api key"]
    result = env.make().learn(failed())
    assert not result.success and "could not" in result.summary and "api key" in result.summary
    assert len(env.store.lessons(GOAL)) == 3
    assert env.skills.all() == {} and env.store.find(GOAL) is None
    assert env.forge.tools() == []  # the failed tool is not registered


def test_the_two_minute_cap(env):
    env.answers += [TOOL_PLAN]

    class Slow(Teacher):
        def _research(self, attempt, sources, started):
            env.clock["t"] += 125  # a slow search

            return []

    teacher = Slow(GOAL, None, env.tools, None, store=env.store, skills=env.skills, forge=env.forge, ask=lambda p: env.prompts.append(p) or TOOL_PLAN, clock=lambda: env.clock["t"])
    result = teacher.learn(failed())
    assert not result.success and env.prompts == []  # out of time: the model is not even asked


def test_stop_request_ends_it(env):
    env.answers += [TOOL_PLAN]
    result = env.make(stop=lambda: True).learn(failed())
    assert not result.success and env.web.searches == []


def test_shell_steps_run_and_are_saved_and_never_allowed_ones_are_refused(env):
    env.answers += ["APPROACH: steps\nSTEP: echo learned-by-itself"]
    result = env.make(goal="print a test phrase from the shell").learn(failed("print a test phrase from the shell"))
    assert result.success and "learned-by-itself" in result.summary
    [(name, skill)] = env.skills.all().items()
    assert skill["steps"][0]["tool"] == "os.run"
    env2 = env
    env2.answers += ["APPROACH: steps\nSTEP: rm -rf /"] * 3
    bad = env2.make(goal="wipe everything now please").learn(failed("wipe everything now please"))
    assert not bad.success and "never allowed" in bad.summary


def test_what_is_not_worth_learning(env):
    teacher = env.make()
    assert teacher.worth_learning(failed())
    assert not teacher.worth_learning(failed(summary="You declined, so I did not do it."))
    assert not teacher.worth_learning(AgentResult(GOAL, "I could not finish: model down", False, [], "error"))
    assert not teacher.worth_learning(AgentResult(GOAL, "Done.", True, [Step(1, "x", {}, True, "ok")]))
    assert teacher.worth_learning(AgentResult(GOAL, "Sorry, I can't do that, no tool fits.", True, []))
    hedge = "I don't have live access to check the exact position right now."
    assert teacher.worth_learning(AgentResult(GOAL, hedge, True, []))
    assert not teacher.worth_learning(AgentResult(GOAL, hedge, True, [Step(1, "x", {}, True, "ok")]))
    assert not env.make(goal="hello").worth_learning(failed("hello"))


def test_many_recent_dead_ends_stop_the_searching(env):
    for i in range(GIVE_UP_AFTER):
        env.store.lesson(GOAL, f"try {i}", "nope")

    original = failed()
    assert env.make().learn(original) is original and env.web.searches == []
    env.clock["t"] += 8 * 86400  # a week later the lessons are stale
    assert env.store.lessons(GOAL) == []


def test_a_saved_way_that_stops_working_twice_is_forgotten(env):
    env.store.learned(GOAL, "taught-missing", "tool x", [])
    assert env.make().known() is None  # the skill is gone: counts as a failure
    assert env.make().known() is None
    assert env.store.find(GOAL) is None



def test_the_model_words_the_search_and_a_repeat_falls_back_to_a_template(env):
    env.queries += ["iss position free api json", "iss position free api json"]
    env.answers += [BROKEN_PLAN, TOOL_PLAN]
    assert env.make().learn(failed()).success
    assert env.web.searches[0] == "iss position free api json" and env.web.searches[1].startswith("tell sha256 of word riya python script")


def test_an_attempt_that_returns_an_error_or_does_not_answer_is_not_kept(env):
    err = TOOL_PLAN.replace('return {"sha256": hashlib.sha256(word.encode()).hexdigest()}', 'return {"error": "HTTP Error 404: Not Found"}').replace("assert run(\"a\")[\"sha256\"].startswith(\"ca978112\")", "pass")
    env.answers += [err, TOOL_PLAN, TOOL_PLAN]
    env.verdicts += ["no"]  # the second attempt runs fine but the model says it does not answer
    result = env.make(tries=2).learn(failed())
    assert not result.success and env.skills.all() == {} and env.store.find(GOAL) is None
    errors = [x["error"] for x in env.store.lessons(GOAL)]
    assert any("gave an error" in e for e in errors) and any("did not do what was asked" in e for e in errors)


def test_a_small_model_that_skips_the_header_lines_is_still_understood():
    plan = parse_plan("Here you go:\n```python\nimport json\n\ndef run(city, units='c'):\n    return {'t': 1}\n```\nNETWORK: yes")
    assert plan["approach"] == "tool" and plan["name"].startswith("tool_") and set(plan["parameters"]) == {"city", "units"}
    assert plan["network"] is True


def test_a_single_result_is_said_plainly():
    from riya.agent.selfteach import readable

    assert readable("{'result': 'abc'}") == "abc" and readable("{'a': 1, 'b': 2}") == "{'a': 1, 'b': 2}"

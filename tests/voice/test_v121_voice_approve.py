import types

import pytest

from riya.approvals import Approvals
from riya.voice.assistant import HoldAnnouncer, VoiceAssistant, describe_hold


class STT:
    def __init__(self, *phrases):
        self.phrases = list(phrases)

    def transcribe(self, pcm):
        return self.phrases.pop(0)


def make(tmp_path, phrase, approved=None, undone=None, agent=None):
    guard = Approvals(tmp_path)
    said = []
    bot = VoiceAssistant(
        STT("riya " + phrase), types.SimpleNamespace(speak=said.append), types.SimpleNamespace(record=lambda: b"x"),
        agent or (lambda goal, confirm: types.SimpleNamespace(summary="agent ran")), emit=lambda *_: None, guard=guard,
        approver=lambda hold_id: (approved.append(hold_id), "Done.")[1] if approved is not None else "Done.",
        undoer=lambda change_id: (undone.append(change_id), "Undone: update x")[1] if undone is not None else "Undone.")

    return bot, guard, said


def hold(guard, tool="demo.w_update", source="automation", summary="demo.w_update(id=1)"):
    return guard.hold(source, tool, {"id": 1}, summary)


@pytest.mark.parametrize("phrase", ["what's waiting", "what is waiting for me", "any pending approvals"])
def test_whats_waiting_reads_holds_in_plain_words(tmp_path, phrase):
    bot, guard, said = make(tmp_path, phrase)
    hold(guard)
    hold(guard, source="mcp", summary="os.power(action='restart')")
    bot.step()

    assert said[0].startswith("2 waiting. 1, An automation wants to run") or said[0].startswith("2 waiting. 1, An automation wants to demo.w update")
    assert "An MCP client wants to os.power" in said[0] and "Say approve or reject" in said[0]


def test_nothing_waiting_is_said_plainly(tmp_path):
    bot, _, said = make(tmp_path, "what's waiting")
    bot.step()

    assert said == ["Nothing is waiting for your approval."]


def test_approve_runs_the_newest_hold_and_first_picks_the_oldest(tmp_path):
    approved = []
    bot, guard, said = make(tmp_path, "approve", approved)
    old, new = hold(guard), hold(guard)
    bot.step()

    assert approved == [new] and said == ["Approved. Done."]
    approved = []
    bot2, guard2, said2 = make(tmp_path, "approve the first one", approved)
    bot2.step()

    assert approved == [old]


def test_approve_all_and_bare_yes_only_when_something_waits(tmp_path):
    approved = []
    bot, guard, said = make(tmp_path, "approve all", approved)
    a, b = hold(guard), hold(guard)
    bot.step()

    assert approved == [a, b]
    guard.deny(a)
    guard.deny(b)
    approved = []
    bot, guard, said = make(tmp_path, "yes", approved)
    bot.step()

    assert approved == [] and said == ["agent ran"]  # nothing pending: "yes" goes to the agent, not an approval
    c = hold(guard)
    approved = []
    bot, _, said = make(tmp_path, "yes", approved)
    bot.step()

    assert approved == [c]


def test_reject_and_no_deny_the_hold(tmp_path):
    bot, guard, said = make(tmp_path, "reject")
    hold_id = hold(guard)
    bot.step()

    assert guard.get_hold(hold_id)["status"] == "denied" and said == ["Rejected."]
    bot, guard, said = make(tmp_path, "no")
    hold_id = hold(guard)
    bot.step()

    assert guard.get_hold(hold_id)["status"] == "denied"


def test_long_sentences_are_not_mistaken_for_approvals(tmp_path):
    bot, guard, said = make(tmp_path, "please approve the budget document and send it to everyone on the team today")
    hold(guard)
    bot.step()

    assert said == ["agent ran"]


def test_undo_the_last_change(tmp_path):
    undone = []
    bot, guard, said = make(tmp_path, "undo the last change", undone=undone)
    guard.record_change("demo", "t", "update w", "id=1", {}, {}, None)
    ok = guard.record_change("demo", "t", "update w", "id=2", {}, {}, {"tool": "t", "arguments": {}})
    bot.step()

    assert undone == [ok] and said == ["Undone: update x"]


def test_undo_with_nothing_to_undo(tmp_path):
    bot, _, said = make(tmp_path, "undo the last change")
    bot.step()

    assert said == ["There is no change I can undo."]


def test_failed_approval_is_spoken_not_raised(tmp_path):
    bot, guard, said = make(tmp_path, "approve")
    hold(guard)

    def boom(hold_id):
        raise RuntimeError("service down")

    bot.approver = boom
    bot.step()

    assert said == ["I could not run it: service down"]


def test_announcer_speaks_each_new_hold_once_and_skips_old_ones(tmp_path):
    guard = Approvals(tmp_path)
    old = hold(guard)
    said = []
    announcer = HoldAnnouncer(guard, said.append)

    assert announcer.check() == []
    hold(guard, source="device:abc", summary="os.power(action='lock')")

    assert len(announcer.check()) == 1 and "Another device wants to os.power" in said[0] and "approve or reject" in said[0]
    assert announcer.check() == []
    guard.deny(old)


def test_describe_hold_names_the_source():
    assert describe_hold({"source": "mcp", "summary": "a_b(x=1)"}).startswith("An MCP client wants to a b")
    assert describe_hold({"source": "device:xyz", "summary": "t()"}).startswith("Another device")

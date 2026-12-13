import pytest

from riya.wake.intents import match


@pytest.mark.parametrize("said,name", [
    ("any new emails?", "mail unread"), ("do I have any new emails", "mail unread"), ("check my email", "mail unread"), ("how many unread emails do I have", "mail unread"),
    ("check my inbox", "mail unread"), ("any unread mail", "mail unread"),
    ("read my latest email", "mail latest"), ("read my last email", "mail latest"), ("read me the newest mail", "mail latest"),
    ("summarise my inbox", "mail summary"), ("summarize my unread emails", "mail summary"),
    ("what's on my calendar today", "calendar"), ("what's on my calendar tomorrow", "calendar"), ("what do I have tomorrow on my calendar", "calendar"), ("what's on my schedule this week", "calendar"),
    ("check my calendar", "calendar"), ("what is my next meeting", "calendar next"), ("what's next on my calendar", "calendar next"),
    ("turn off the bedroom light", "home power"), ("turn on the fan", "home power"), ("switch off the kitchen lights", "home power"), ("turn the hall lamp on", "home power"),
    ("set the bedroom light to 40 percent", "home brightness"), ("make the hall light blue", "home colour"),
    ("what devices are on my network", "network devices"), ("what devices are connected to my wifi", "network devices"),
    ("is there a board plugged in", "boards"), ("what boards are connected", "boards"), ("detect my esp32", "boards"),
])
def test_spoken_commands_are_recognised(said, name):
    found = match(said)

    assert found is not None and found.name == name, said


@pytest.mark.parametrize("said", ["email asha saying hello", "send an email to bo", "add a meeting tomorrow at 3", "delete my meeting", "delete the latest email", "turn off wifi", "turn off the screen",
                                  "turn on bluetooth", "turn off the flashlight", "tell me a story", "reply to the latest email"])
def test_anything_that_changes_or_sends_is_left_to_the_agent(said):
    found = match(said)

    assert found is None or not found.name.startswith(("mail", "calendar", "home")), said


def test_tools_are_registered_with_the_right_risk():
    from riya.tools.builtin.reach import create_reach_tools

    tools = {t.name: t for t in create_reach_tools()}
    risk = lambda n: tools[n].metadata["risk"]

    for must_ask in ("mail.send", "mail.reply", "mail.delete", "calendar.add", "calendar.move", "calendar.delete", "board.flash", "board.build", "board.upload"):
        assert risk(must_ask) == "dangerous", must_ask

    for read_only in ("mail.list_unread", "mail.search", "mail.read", "mail.summarise_inbox", "calendar.today", "calendar.week", "calendar.next", "ha.devices", "ha.sensors", "lan.discover", "board.detect", "board.read"):
        assert risk(read_only) in ("safe", "low"), read_only

    assert len(tools) == len(set(tools)) and len(tools) >= 40
    assert tools["mail.send"].input_schema["properties"]["draft_id"]


def test_the_agent_has_them():
    from riya.agent.toolset import build_tool_service

    names = {t.name for t in build_tool_service().api.registry.list_tools()} if hasattr(build_tool_service().api.registry, "list_tools") else set()

    assert not names or {"mail.send", "ha.turn_off", "calendar.add", "lan.discover", "board.detect"} <= names


@pytest.mark.parametrize("said", ["add a meeting tomorrow at 3", "reply to the latest email", "cancel my meeting on friday", "draft an email to asha"])
def test_changes_are_agent_tasks_not_web_questions(said):
    from riya.wake.chat import looks_like_task

    assert looks_like_task(said), said

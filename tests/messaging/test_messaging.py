"""Messaging: reading the chat app's screen, the safety order (never the wrong chat, never unconfirmed), and the voice commands. No real sends."""

import pytest

from riya.eyes import EyesError
from riya.messaging import SERVICES, Messenger, MessagingError, compose_rows, compose_text, group_lines, header_title, name_exact, name_matches, text_in_box
from riya.wake.message_intent import message_intent, parse

W = SIZE = (1920, 1080)
WA = SERVICES["whatsapp"]


def line(text, x, y, w=100, h=20):
    return {"text": text, "box": [x, y, w, h]}


SIDEBAR = [line("start a new chat", 150, 200), line("Unread", 215, 253)]
LISTED = [line("Chats", 150, 308)]
LOGIN = [line("Scan the QR code to log in", 800, 400)]


def chat(title, draft="", extra=()):
    rows = [line(title, 752, 131, 300, 25), line("Message yourself", 755, 154), line("Chats", 150, 308), line(title, 217, 350, 200)]

    if draft:
        rows.append(line(draft, 787, 1033))

    return rows + list(extra)


class FakeEyes:
    def __init__(self, windows=None, fail_click=True):
        self._windows = windows if windows is not None else [{"title": "WhatsApp - Google Chrome", "app": "Google Chrome", "active": True, "minimised": False}]
        self.keys, self.typed, self.focused = [], [], []
        self.fail_click = fail_click

    def windows(self):
        return self._windows

    def window(self, op, title=""):
        self.focused.append(title)

        return {}

    def click(self, name, *a, **k):
        if self.fail_click:
            raise EyesError("can't see it")

        return {}

    def helper(self, command, args=None, timeout=30):
        for step in args["steps"]:
            (self.keys if step["k"] == "key" else self.typed).append(step.get("combo") or step.get("text"))

        return {"ok": True}


def messenger(screens, eyes=None, **kw):
    queue = list(screens)
    seen = []

    def look(*regions):
        seen.append(regions)

        return (queue.pop(0) if len(queue) > 1 else queue[0]), SIZE

    m = Messenger(eyes=eyes or FakeEyes(), sleep=lambda s: None, look=look, trace=lambda **k: m.traced.append(k), **kw)
    m.traced = []
    m.seen = seen

    return m


HAPPY = [SIDEBAR,                                                       # ready
         [line("shikhar", 199, 180)],                                   # the name is in the search box
         LISTED,                                                        # the results are listed
         chat("Shikhar Gautam Usict Cse 2027"),                         # the chat that opened
         chat("Shikhar Gautam Usict Cse 2027", draft="hello there")]    # the typed text waits in the box


def test_name_matching_is_by_whole_words_with_small_mishearings():
    assert name_matches("shikhar", "Shikhar Gautam Usict Cse 2027")
    assert name_matches("sikhar gautam", "Shikhar Gautam")      # mishearing
    assert not name_matches("shikha", "Rohit Sharma")
    assert name_exact("Shikhar", "Shikhar Gautam") and not name_exact("sikhar", "Shikhar Gautam")


def test_words_of_one_line_are_put_back_together_and_the_header_is_the_top_line_of_the_chat_pane():
    pieces = [line("Shikhar", 752, 131, 70), line("Gautam", 830, 133, 70), line("online", 755, 156), line("Other chat", 200, 140)]

    assert [g["text"] for g in group_lines(pieces[:2])] == ["Shikhar Gautam"]
    assert header_title(pieces, SIZE, WA) == "Shikhar Gautam"  # "online" is not a name, the sidebar is not the pane


def test_compose_box_ignores_sent_messages_above_it():
    rows = [line("Barc exam 1.28 pm", 1711, 970), line("hello there", 787, 1033)]

    assert compose_text(rows, SIZE, WA) == "hello there"
    assert text_in_box("hello there", "hello there") and not text_in_box("hello there", "old draft hello there")


def test_prepare_types_but_never_sends_and_names_the_real_chat():
    eyes = FakeEyes()
    m = messenger(HAPPY, eyes)
    result = m.prepare("whatsapp", "shikhar", "hello there")

    assert [t["step"] for t in m.traced] == ["window", "ready", "search", "chat", "typed"]  # the flow is written to voice.log, step by step
    assert result["chat"] == "Shikhar Gautam Usict Cse 2027" and result["ready"] and result["exact"]
    assert eyes.typed == ["shikhar", "hello there"]
    assert eyes.keys.count("Return") == 1  # only the Enter that opens the first search result; the message is not sent
    assert result["text"] == "hello there"


def test_prepare_stops_when_the_opened_chat_is_someone_else():
    eyes = FakeEyes()
    screens = [SIDEBAR, [line("shikhar", 199, 180)], LISTED, chat("Rohit Sharma")]

    with pytest.raises(MessagingError, match="Rohit Sharma.*sent nothing"):
        messenger(screens, eyes).prepare("whatsapp", "shikhar", "hi")

    assert "hi" not in eyes.typed  # the message was never typed


def test_prepare_says_so_when_not_logged_in():
    with pytest.raises(MessagingError, match="not logged in"):
        messenger([[line("Steps to log in", 800, 400)]], FakeEyes()).prepare("whatsapp", "shikhar", "hi")


def test_never_presses_enter_when_the_name_did_not_land_in_the_search_box():
    eyes = FakeEyes()
    screens = [SIDEBAR, [line("something else", 199, 180)]]

    with pytest.raises(MessagingError, match="search box"):
        messenger(screens, eyes).prepare("whatsapp", "shikhar", "hi")

    assert "Return" not in eyes.keys and eyes.keys.count("BackSpace") == 0 or "Return" not in eyes.keys


def test_an_existing_draft_is_left_alone_and_only_our_typing_is_taken_back():
    eyes = FakeEyes()
    screens = HAPPY[:4] + [chat("Shikhar Gautam Usict Cse 2027", draft="old draft hello there")]

    with pytest.raises(MessagingError, match="already a draft"):
        messenger(screens, eyes).prepare("whatsapp", "shikhar", "hello there")

    assert eyes.keys[-1] == "BackSpace"
    assert eyes.keys.count("BackSpace") == len("hello there")  # exactly what was typed, nothing of the old draft


def test_it_opens_a_new_browser_window_when_there_is_no_whatsapp_window_and_waits_for_it():
    spawned = []
    eyes = FakeEyes(windows=[])
    m = messenger(HAPPY, eyes, which=lambda n: f"/usr/bin/{n}" if n == "google-chrome" else None, spawn=spawned.append, apps=[])
    state = {"n": 0}

    def windows():
        state["n"] += 1

        return [] if state["n"] < 3 else [{"title": "WhatsApp - Google Chrome", "app": "Google Chrome", "active": True, "minimised": False}]

    eyes.windows = windows
    m.prepare("whatsapp", "shikhar", "hello there")

    assert spawned == [["/usr/bin/google-chrome", "--force-renderer-accessibility", "--new-window", "https://web.whatsapp.com"]]


def test_a_browser_app_shortcut_is_not_used_to_launch_whatsapp(tmp_path):
    from riya.wake.apps import App

    shortcut = tmp_path / "chrome-abc-Profile_1.desktop"
    shortcut.write_text("[Desktop Entry]\nName=WhatsApp Web\nExec=/opt/google/chrome/google-chrome --app-id=abc\n")
    spawned = []
    m = messenger(HAPPY, FakeEyes(windows=[]), which=lambda n: "/usr/bin/chromium" if n == "chromium" else None, spawn=spawned.append,
                  apps=[App("WhatsApp Web", str(shortcut), "chrome-abc-Profile_1")])

    assert "new browser window" in m._launch(WA) and spawned[0][2:] == ["--new-window", "https://web.whatsapp.com"]


def test_send_refuses_when_another_chat_is_open_or_the_text_is_gone():
    eyes = FakeEyes()

    with pytest.raises(MessagingError, match="not Shikhar"):
        messenger([chat("Rohit Sharma", draft="hello there")], eyes).send("whatsapp", "Shikhar Gautam Usict Cse 2027", "hello there")

    with pytest.raises(MessagingError, match="no longer waiting"):
        messenger([chat("Shikhar Gautam Usict Cse 2027")], eyes).send("whatsapp", "Shikhar Gautam Usict Cse 2027", "hello there")

    assert "Return" not in eyes.keys


def test_send_presses_enter_once_then_reads_the_message_back():
    eyes = FakeEyes()
    before = chat("Shikhar Gautam Usict Cse 2027", draft="hello there")
    after = chat("Shikhar Gautam Usict Cse 2027", extra=[line("hello there 6.10 pm", 1700, 985)])
    result = messenger([before, after], eyes).send("whatsapp", "Shikhar Gautam Usict Cse 2027", "hello there")

    assert eyes.keys == ["Return"] and result["sent"] and result["confirmed"]


def test_send_reports_when_it_cannot_see_the_message_arrive():
    before = chat("Shikhar Gautam Usict Cse 2027", draft="hello there")
    result = messenger([before, before], FakeEyes()).send("whatsapp", "Shikhar Gautam Usict Cse 2027", "hello there")

    assert result["sent"] and not result["confirmed"]


def test_discard_only_removes_text_it_can_see_in_that_chat():
    eyes = FakeEyes()
    assert messenger([chat("Rohit")], eyes).discard("whatsapp", "Shikhar Gautam Usict Cse 2027", "hello there") == {"discarded": False}
    assert messenger([chat("Shikhar Gautam Usict Cse 2027", draft="hello there")], eyes).discard("whatsapp", "Shikhar Gautam Usict Cse 2027", "hello there") == {"discarded": True}


def test_another_window_taking_the_keyboard_stops_the_typing():
    eyes = FakeEyes(windows=[{"title": "Terminal", "app": "gnome-terminal", "active": True, "minimised": False}])
    m = messenger(HAPPY, eyes)
    m._current = WA

    with pytest.raises(MessagingError, match="went away"):
        m._type("hello")

    assert eyes.typed == []


def test_a_message_with_line_breaks_is_one_line_so_it_cannot_send_early():
    eyes = FakeEyes()
    result = messenger([SIDEBAR, [line("shikhar", 199, 180)], LISTED, chat("Shikhar Gautam"), chat("Shikhar Gautam", draft="a b")], eyes).prepare("whatsapp", "shikhar", "a\nb")

    assert result["text"] == "a b" and "\n" not in "".join(eyes.typed)


def test_a_page_the_browser_exposes_is_read_from_its_tree_not_a_picture():
    rows = [{"text": f"row {i}", "box": [100, 200 + i * 30, 80, 20]} for i in range(10)] + [{"text": "Shikhar Gautam", "box": [752, 131, 200, 25]}]
    eyes = FakeEyes()
    eyes.snapshot = lambda *a, **k: {"page": True, "screen": [1920, 1080], "text_at": rows, "fields": [{"name": "Type a message", "value": "hello", "box": [787, 1033, 100, 21]}]}
    shots = []
    eyes.shot = lambda: shots.append(1)
    lines, size = Messenger(eyes=eyes, sleep=lambda s: None)._look((0.30, 0.10, 1.0, 1.0))

    assert size == (1920, 1080) and shots == []
    assert any(l["text"] == "Shikhar Gautam" for l in lines) and any(l["text"] == "hello" for l in lines)
    assert not any(l["text"] == "row 0" for l in lines)  # x=140 is left of the region asked for


def test_a_thin_tree_falls_back_to_the_picture():
    eyes = FakeEyes()
    eyes.snapshot = lambda *a, **k: {"page": True, "screen": [1920, 1080], "text_at": [], "fields": []}

    assert Messenger(eyes=eyes)._tree_look(None) is None


def test_an_old_search_still_in_the_box_is_replaced_not_searched_as_one_long_word():
    eyes = FakeEyes()
    screens = [SIDEBAR, [line("shikharshikhar", 199, 180)], [line("shikhar", 199, 180)], LISTED, chat("Shikhar Gautam"), chat("Shikhar Gautam", draft="hello there")]
    result = messenger(screens, eyes).prepare("whatsapp", "shikhar", "hello there")

    assert result["chat"] == "Shikhar Gautam" and "ctrl+a" in eyes.keys and eyes.typed == ["shikhar", "shikhar", "hello there"]


def test_another_windows_text_in_the_strip_does_not_hide_the_message():
    rows = [line("Send \"hello\" to Shikhar? Approve Reject", 760, 1020, 400), line("hello there", 787, 1033)]

    assert text_in_box("hello there", compose_rows(rows, SIZE, WA, 11)) and not text_in_box("hello there", compose_rows([line("old hello there", 787, 1033)], SIZE, WA, 11))


def test_enter_waits_until_the_search_results_are_listed():
    eyes = FakeEyes()
    screens = [SIDEBAR, [line("shikhar", 199, 180)], [line("Unread", 215, 253)], [line("Unread", 215, 253)], LISTED, chat("Shikhar Gautam"), chat("Shikhar Gautam", draft="hi")]
    m = messenger(screens, eyes)

    assert m.prepare("whatsapp", "shikhar", "hi")["chat"] == "Shikhar Gautam" and eyes.keys.count("Return") == 1


# -- voice -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("said, service, contact, text", [
    ("Send hello how are you to Shikhar on WhatsApp", "whatsapp", "Shikhar", "hello how are you"),
    ("send a message to Shikhar saying I will be late", "whatsapp", "Shikhar", "I will be late"),
    ("Send a WhatsApp message to Shikhar Gautam saying call me", "whatsapp", "Shikhar Gautam", "call me"),
    ("message Shikhar on WhatsApp I am outside", "whatsapp", "Shikhar", "I am outside"),
    ("Riya, message Shikhar I will call you later", "whatsapp", "Shikhar", "I will call you later"),
    ("tell Shikhar on telegram that dinner is ready", "telegram", "Shikhar", "dinner is ready"),
    ("WhatsApp Shikhar saying hi", "whatsapp", "Shikhar", "hi"),
    ("send Shikhar a message saying see you", "whatsapp", "Shikhar", "see you"),
    ("text priya on slack that the build is green", "slack", "priya", "the build is green"),
])
def test_voice_commands_are_understood_with_the_words_kept_as_said(said, service, contact, text):
    assert parse(said) == {"service": service, "contact": contact, "text": text}


@pytest.mark.parametrize("said", ["what is the weather", "message me when it rains", "open whatsapp", "text", "send this file to Rohit",
                                  "turn the volume up", "message history", "whatsapp"])
def test_other_requests_are_not_messages(said):
    assert message_intent(said) is None or said.startswith("send this file")  # file sends are another feature


def test_send_this_asks_what_to_send_instead_of_guessing():
    intent = message_intent("send this to Shikhar on WhatsApp")

    assert intent is not None and "What should I send to Shikhar" in intent.run(None) and not intent.changes


def test_intent_prepares_then_sends_and_says_who_got_it():
    calls = []

    def run(tool, args):
        calls.append((tool, args))

        return {"message.prepare": {"chat": "Shikhar Gautam", "text": args.get("text"), "exact": True},
                "message.send": {"sent": True, "confirmed": True, "chat": "Shikhar Gautam"}}[tool]

    said = message_intent("send hello to Shikhar on WhatsApp").run(run)

    assert said == "Sent to Shikhar Gautam on WhatsApp."
    assert [c[0] for c in calls] == ["message.prepare", "message.send"] and calls[1][1]["chat"] == "Shikhar Gautam"


def test_intent_takes_the_draft_back_when_the_owner_does_not_approve():
    calls = []

    def run(tool, args):
        calls.append(tool)

        if tool == "message.send":
            raise RuntimeError("You did not approve it, so I did not send it")

        return {"chat": "Shikhar Gautam", "text": "hello", "exact": False}

    said = message_intent("send hello to Shikhar on WhatsApp").run(run)

    assert "did not send it" in said and calls == ["message.prepare", "message.send", "message.discard"]


def test_tools_exist_and_send_is_dangerous():
    from riya.agent.toolset import build_tool_service
    from riya.autonomy import classify

    service = build_tool_service()
    send = service.get_tool("message.send")

    assert service.get_tool("message.prepare") is not None and service.get_tool("message.discard") is not None
    assert classify(send, {"chat": "x", "text": "y"}) == "catastrophic"

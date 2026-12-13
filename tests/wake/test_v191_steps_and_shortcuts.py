"""1.9.1: "close the chrome and open YouTube" was taken as goodbye, several requests in one sentence went to the
slow planner, and everyday browser and settings actions needed the model."""

from riya.wake import intents as I
from riya.wake.session import PopupSession


def test_close_something_and_do_more_is_not_goodbye():
    assert not PopupSession._is_closer("close the chrome and open youtube")
    assert not PopupSession._is_closer("close chrome")
    assert not PopupSession._is_closer("stop the music")
    for bye in ("close", "stop", "bye", "close riya", "cancel that", "never mind", "that is all thanks", "close it up, thanks"):
        assert PopupSession._is_closer(bye), bye


def test_requests_are_split_at_commas_and_joining_words():
    assert I.split_steps("Open Chrome, set the volume to 30 and then take a screenshot.") == ["open chrome", "set the volume to 30", "take a screenshot"]
    assert I.split_steps("close the chrome and open YouTube") == ["close the chrome", "open youtube"]


def test_every_known_step_runs_in_order():
    calls = []

    def run(tool, args):
        calls.append((tool, args))

        if tool == "window.list":
            return {"windows": [{"app": "Google Chrome", "title": "Inbox - Google Chrome", "active": True}]}

        return {"ok": True, "verified": True, "level": 30}

    steps = I.match_steps("close chrome and set the volume to 30", system="linux")
    assert steps is not None and steps.name == "steps" and steps.changes
    said = steps.run(run)

    assert ("window.close", {"title": "Inbox - Google Chrome"}) in calls
    assert [c[0] for c in calls].index("window.close") < len(calls) - 1  # the volume came after
    assert said.startswith("Closed chrome.")


def test_an_unknown_part_leaves_the_whole_sentence_to_the_planner():
    assert I.match_steps("open chrome and write me a poem about the sea", system="linux") is None
    assert I.match_steps("play rock and roll", system="linux") is None
    assert I.match("play rock and roll", system="linux").name == "youtube"


def test_a_failing_step_stops_and_says_which():
    def run(tool, args):
        raise RuntimeError("no window")

    said = I.match_steps("minimise this window and take a screenshot", system="linux").run(run)
    assert said.startswith("Step 1") and "did not work" in said


def test_browser_keys_go_to_the_browser_window():
    sent = []

    def run(tool, args):
        if tool == "window.list":
            return {"windows": [{"app": "gedit", "title": "notes", "active": True}, {"app": "Firefox", "title": "News — Mozilla Firefox", "active": False}]}

        sent.append(args)
        return {"verified": True}

    for said, combo in (("open a new tab", "ctrl+t"), ("close this tab", "ctrl+w"), ("reopen the closed tab", "ctrl+shift+t"),
                        ("reload the page", "F5"), ("go back", "alt+Left"), ("zoom in", "ctrl+plus"), ("next tab", "ctrl+Tab")):
        intent = I.match(said, system="linux")
        assert intent is not None and intent.name == "browser key", said
        intent.run(run)
        assert sent[-1] == {"combo": combo, "window": "News — Mozilla Firefox"}


def test_settings_pages_open_directly_on_every_system():
    assert I.match("open bluetooth settings", system="linux").name == "settings page"
    assert I.settings_command("bluetooth", "linux") == ["gnome-control-center", "bluetooth"]
    assert I.settings_command("wifi", "win32")[-1] == "ms-settings:network-wifi"
    assert I.settings_command("sound", "darwin")[0] == "open"


def test_dark_mode_and_media_words():
    assert I.match("turn on dark mode", system="linux").name == "theme"
    assert I.theme_command(True, "linux")[-1] == "prefer-dark" and I.theme_command(False, "linux")[-1] == "default"
    assert I.match("stop the music", system="linux").name == "media pause"
    assert I.match("shut down the computer", system="linux") is None  # never a quick shortcut


def test_raw_errors_become_plain_spoken_sentences():
    from riya.wake.intents import plain_error

    assert plain_error("OSControlError: playerctl failed (1): No players found") == "No players found."
    assert plain_error("SystemAccessError: sudo needs a password; run riya-full-access once") == "Sudo needs a password; run riya-full-access once."
    assert plain_error("Failed: mail not set up: add an account with riya reach mail add") == "Mail not set up: add an account with riya reach mail add."
    assert plain_error("HomeAssistantError: no home assistant connected") == "No home assistant connected."
    assert plain_error("") == "I could not do that."
    assert plain_error("value out of range") == "Value out of range."

from riya.jarvis.assistant import Jarvis
from riya.jarvis.brain import ScriptedBrain
from riya.jarvis.settings import JarvisSettings
from riya.jarvis.toolselect import CORE, find_tools, select_tools


def full_toolset(**settings):
    return Jarvis(JarvisSettings(ha_url="http://x", ha_token="t", **settings), brain=ScriptedBrain([])).tools.list_tools()


def names(tools):
    return {t.name for t in tools}


def test_everything_is_shown_when_the_limit_allows():
    tools = full_toolset()

    assert select_tools("anything", tools, set(), None) == tools
    assert select_tools("anything", tools, set(), len(tools)) == tools


def test_core_tools_are_always_present_and_the_set_is_small():
    tools = full_toolset()
    chosen = names(select_tools("tell me a joke", tools, set(), 16))

    assert (CORE & names(tools)) <= chosen and len(chosen) <= 16 and len(tools) > 40
    assert not any(n.startswith("home.") for n in chosen)


def test_wording_pulls_in_the_right_groups():
    tools = full_toolset()

    lights = names(select_tools("turn off the living room lamp", tools, set(), 30))
    assert {"home.turn_off", "home.turn_on"} <= lights and "input.click" not in lights

    screen = names(select_tools("click the save button on my screen", tools, set(), 30))
    assert {"screen.capture", "input.click"} <= screen and "home.turn_on" not in screen

    sound = names(select_tools("make it louder", tools, set(), 30))
    assert "audio.volume" in sound


def test_already_used_tools_stay_available_even_over_the_limit():
    tools = full_toolset()
    chosen = names(select_tools("hello", tools, {"home.secure", "power.lock"}, 12))

    assert {"home.secure", "power.lock"} <= chosen


def test_find_tools_ranks_by_description():
    tools = full_toolset()

    assert find_tools("lock the front door", tools)[0].name.startswith("home.")
    assert "audio.volume" in names(find_tools("change the speaker volume", tools))
    assert find_tools("qwertyuiop zzz", tools) == []


def test_new_capabilities_are_reachable_by_natural_wording():
    tools = full_toolset()
    cases = {
        "open youtube and play lofi music": {"youtube.play", "video.control", "browser.open"},
        "pause the video": {"video.control", "video.status"},
        "go to google.com and search for pizza in chrome": {"browser.open", "browser.snapshot", "browser.click"},
        "connect my bluetooth headphones": {"bluetooth.connect", "bluetooth.devices"},
        "what devices are on my wifi network": {"net.scan", "wifi.status"},
        "cast this video to the chromecast": {"cast.play"},
        "use the roku remote to go home": {"tv.roku"},
        "take a picture of the room with the webcam": {"camera.capture"},
        "find my lease pdf in downloads": {"files.search"},
        "tell me when the battery gets low": {"watch.add"},
        "switch to a smarter model": {"ai.set_model", "ai.models"},
        "teach yourself how to convert files": {"skills.create"},
        "maximize the terminal window": {"window.manage"},
        "print this document": {"print.file"},
        "check my android phone": {"adb.devices"},
        "ssh into the raspberry pi": {"ssh.run"},
    }

    for goal, expected in cases.items():
        chosen = names(select_tools(goal, tools, set(), 20))

        assert expected <= chosen, (goal, expected - chosen)


def test_the_set_stays_small_even_with_130_tools():
    tools = full_toolset()

    assert len(tools) > 120

    for goal in ("hello", "open youtube and play something then turn the volume down and dim the lights", "what time is it"):
        assert len(select_tools(goal, tools, set(), 20)) <= 20

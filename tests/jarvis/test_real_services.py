"""Opt-in tests against real, running services (no mocks).

    RIYA_REAL_HA_URL=http://127.0.0.1:8123 RIYA_REAL_HA_TOKEN=... pytest tests/jarvis/test_real_services.py
    RIYA_REAL_OLLAMA=http://127.0.0.1:11434 pytest tests/jarvis/test_real_services.py

HA: `pip install homeassistant`, run it with `demo:` in configuration.yaml and
complete onboarding to get a token. Each group skips itself when its service is
not configured.
"""

import os

import pytest

from riya.jarvis.assistant import Jarvis
from riya.jarvis.brain import ScriptedBrain, Step, ToolCall
from riya.jarvis.settings import JarvisSettings

HA_URL = os.environ.get("RIYA_REAL_HA_URL", "")
HA_TOKEN = os.environ.get("RIYA_REAL_HA_TOKEN", "")
OLLAMA = os.environ.get("RIYA_REAL_OLLAMA", "")

needs_ha = pytest.mark.skipif(not (HA_URL and HA_TOKEN), reason="set RIYA_REAL_HA_URL and RIYA_REAL_HA_TOKEN")
needs_ollama = pytest.mark.skipif(not OLLAMA, reason="set RIYA_REAL_OLLAMA")


def call(name, args, id="c1"):
    return Step(tool_calls=[ToolCall(id, name, args)], stop="tool_use")


@pytest.fixture
def ha():
    from riya.tools.builtin.home import HomeAssistant, HomeTools

    return HomeTools(HomeAssistant(HA_URL, HA_TOKEN))


@needs_ha
def test_real_ha_lights_and_state(ha):
    ha.turn_off("kitchen lights")
    assert ha.state("kitchen lights")["state"] == "off"

    result = ha.turn_on("kitchen lights", brightness_pct=40)
    assert result["state"] == "on"
    assert abs(ha.ha.state("light.kitchen_lights")["attributes"]["brightness"] - 102) <= 1


@needs_ha
def test_real_ha_climate_cover_media_and_limits(ha):
    from riya.tools.builtin.home import HomeError

    assert ha.set_climate("hvac", hvac_mode="heat")["state"] == "heat"
    ha.set_climate("hvac", temperature=21)
    assert ha.ha.state("climate.hvac")["attributes"]["temperature"] == 21

    ha.set_climate("ecobee", hvac_mode="heat_cool")

    with pytest.raises(HomeError, match="temp_low and temp_high"):
        ha.set_climate("ecobee", temperature=20)

    assert ha.set_cover("hall window", action="close")["state"] in ("closed", "closing")

    with pytest.raises(HomeError, match="only opens and closes"):
        ha.set_cover("kitchen window", position=50)

    ha.media("bedroom", "volume_set", volume_pct=30)
    assert ha.ha.state("media_player.bedroom")["attributes"]["volume_level"] == 0.3

    with pytest.raises(HomeError, match="security device"):
        ha.turn_on("garage door")


@needs_ha
def test_real_ha_secure_and_alarm_code(ha):
    assert ha.secure("front door", "lock")["state"] == "locked"
    assert ha.secure("front door", "unlock")["state"] == "unlocked"

    with pytest.raises(Exception, match="needs a code"):
        ha.secure("security", "alarm_arm_home")

    assert ha.secure("security", "alarm_arm_home", code="1234")["state"] in ("arming", "armed_home")
    assert ha.secure("security", "alarm_disarm", code="1234")["state"] == "disarmed"
    ha.secure("front door", "lock")


@needs_ha
def test_real_ha_through_the_agent_with_approval():
    settings = JarvisSettings(ha_url=HA_URL, ha_token=HA_TOKEN)
    brain = ScriptedBrain([
        call("home.turn_off", {"target": "kitchen lights"}),
        Step(tool_calls=[ToolCall("c2", "home.secure", {"target": "front door", "action": "unlock"})], stop="tool_use"),
        Step(text="done"),
    ])
    asked = []
    jarvis = Jarvis(settings, brain=brain, out=lambda text: None)
    agent = jarvis.new_agent(confirm=lambda tool, args: asked.append(tool.name) or False)

    result = agent.run("lights off and unlock the door")

    assert result.answer == "done"
    assert asked == ["home.secure"]  # lights ran freely; the door needed a yes, got a no
    assert jarvis.ha.state("light.kitchen_lights")["state"] == "off"
    assert jarvis.ha.state("lock.front_door")["state"] == "locked"


@needs_ollama
def test_real_ollama_errors_are_readable():
    from riya.jarvis.models import LocalModel, discover_ollama
    from riya.jarvis.transports import OllamaTransport, TransportError

    assert isinstance(discover_ollama(OLLAMA), list)

    with pytest.raises(TransportError) as error:
        OllamaTransport(OLLAMA).chat(LocalModel(id="no-such-model:latest", kind="ollama", endpoint=OLLAMA),
                                      [{"role": "user", "content": "hi"}])

    assert "no-such-model" in str(error.value) or "not found" in str(error.value).lower()

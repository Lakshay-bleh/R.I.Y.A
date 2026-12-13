import json

import pytest

from riya.reach.homeassistant import HomeAssistant
from riya.reach.store import ReachError
from tests.reach.conftest import MemVault

STATES = [
    {"entity_id": "light.bedroom_lamp", "state": "on", "attributes": {"friendly_name": "Bedroom Light", "brightness": 200}},
    {"entity_id": "light.hall", "state": "off", "attributes": {"friendly_name": "Hall Light"}},
    {"entity_id": "light.kitchen_strip", "state": "off", "attributes": {"friendly_name": "Kitchen Strip"}},
    {"entity_id": "light.kitchen_main", "state": "off", "attributes": {"friendly_name": "Kitchen Main"}},
    {"entity_id": "climate.lounge", "state": "heat", "attributes": {"friendly_name": "Lounge AC", "temperature": 22}},
    {"entity_id": "cover.blinds", "state": "open", "attributes": {"friendly_name": "Living Room Blinds"}},
    {"entity_id": "scene.movie", "state": "scening", "attributes": {"friendly_name": "Movie Night"}},
    {"entity_id": "sensor.temp", "state": "21.5", "attributes": {"friendly_name": "Hall Temperature", "unit_of_measurement": "°C"}},
]


class Fake:
    def __init__(self, token="tok-123456"):
        self.calls, self.token = [], token

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, json.loads(body) if body else None))

        if headers["Authorization"] != f"Bearer {self.token}":
            return 401, b"unauthorized"

        if url.endswith("/api/"):
            return 200, b'{"message": "API running."}'

        if url.endswith("/api/states"):
            return 200, json.dumps(STATES).encode()

        return 200, b"[]"


@pytest.fixture
def ha():
    fake = Fake()
    h = HomeAssistant(http=fake, vault=MemVault())
    h.connect("http://ha.local:8123/", "tok-123456")
    h.fake = fake

    return h


def test_not_connected_says_how():
    with pytest.raises(ReachError, match="Long-lived access tokens"):
        HomeAssistant(http=Fake(), vault=MemVault()).devices()


def test_bad_token_is_explained():
    with pytest.raises(ReachError, match="refused the token"):
        HomeAssistant(http=Fake("other"), vault=MemVault()).connect("http://ha.local:8123", "wrong-token")


def test_token_in_vault_not_settings(home):
    vault = MemVault()
    HomeAssistant(http=Fake(), vault=vault).connect("http://ha.local:8123", "tok-123456")

    assert vault.data["homeassistant:token"] == "tok-123456"
    assert "tok-123456" not in (home / "riya" / "reach" / "homeassistant.json").read_text()


def test_turn_off_the_bedroom_light(ha):
    out = ha.power("the bedroom light", False)

    assert out["message"] == "Turned off Bedroom Light." and ha.fake.calls[-1] == ("POST", "http://ha.local:8123/api/services/light/turn_off", {"entity_id": "light.bedroom_lamp"})


def test_ambiguous_name_asks(ha):
    with pytest.raises(ReachError, match="Which one"):
        ha.power("kitchen light", True)


def test_unknown_name(ha):
    with pytest.raises(ReachError, match="could not find"):
        ha.power("garage door", True)


def test_brightness_colour_temperature_cover_scene(ha):
    ha.brightness("hall light", 40)
    ha.colour("hall light", "blue")
    ha.colour("hall light", kelvin=2700)
    ha.temperature("lounge ac", 24)
    ha.cover("living room blinds", 30)
    ha.run("movie night")
    sent = [c[1:] for c in ha.fake.calls if c[0] == "POST"]
    base = "http://ha.local:8123/api/services/"

    assert (base + "light/turn_on", {"entity_id": "light.hall", "brightness_pct": 40}) in sent
    assert (base + "light/turn_on", {"entity_id": "light.hall", "rgb_color": [0, 0, 255]}) in sent
    assert (base + "light/turn_on", {"entity_id": "light.hall", "kelvin": 2700}) in sent
    assert (base + "climate/set_temperature", {"entity_id": "climate.lounge", "temperature": 24.0}) in sent
    assert (base + "cover/set_cover_position", {"entity_id": "cover.blinds", "position": 30}) in sent
    assert (base + "scene/turn_on", {"entity_id": "scene.movie"}) in sent


def test_zero_brightness_turns_off(ha):
    ha.brightness("hall light", 0)

    assert ha.fake.calls[-1][1].endswith("light/turn_off")


def test_lists_and_sensors(ha):
    assert ha.devices(domain="light")["count"] == 4
    assert ha.state("hall temperature")["message"] == "Hall Temperature is 21.5 °C."
    assert "21.5" in ha.sensors()["message"]

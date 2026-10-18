import pytest

from riya.tools.builtin.home import HomeAssistant, HomeError, HomeTools, create_home_tools

STATES = [
    {"entity_id": "light.living_room_lamp", "state": "off", "attributes": {"friendly_name": "Living Room Lamp"}},
    {"entity_id": "light.kitchen", "state": "on", "attributes": {"friendly_name": "Kitchen Light"}},
    {"entity_id": "light.bedroom_lamp", "state": "off", "attributes": {"friendly_name": "Bedroom Lamp"}},
    {"entity_id": "switch.fan", "state": "off", "attributes": {"friendly_name": "Desk Fan"}},
    {"entity_id": "climate.hall", "state": "heat", "attributes": {"friendly_name": "Hall Thermostat", "temperature": 20}},
    {"entity_id": "cover.blinds", "state": "open", "attributes": {"friendly_name": "Blinds", "device_class": "blind"}},
    {"entity_id": "cover.garage", "state": "closed", "attributes": {"friendly_name": "Garage Door", "device_class": "garage"}},
    {"entity_id": "lock.front_door", "state": "locked", "attributes": {"friendly_name": "Front Door"}},
    {"entity_id": "scene.movie", "state": "scening", "attributes": {"friendly_name": "Movie Night"}},
    {"entity_id": "media_player.tv", "state": "playing", "attributes": {"friendly_name": "Living Room TV"}},
    {"entity_id": "alarm_control_panel.house", "state": "disarmed", "attributes": {"friendly_name": "House Alarm"}},
]


class FakeResponse:
    def __init__(self, data, status=200):
        self.data, self.status_code, self.text = data, status, str(data)

    def json(self):
        return self.data


class FakeSession:
    def __init__(self, status=200):
        self.headers = {}
        self.requests = []
        self.status = status

    def request(self, method, url, timeout=None, json=None):
        self.requests.append((method, url, json))

        if self.status != 200:
            return FakeResponse({}, self.status)

        path = url.split("/api", 1)[1]

        if path == "/states":
            return FakeResponse(STATES)

        if path.startswith("/states/"):
            wanted = path.split("/states/")[1]
            return FakeResponse(next(s for s in STATES if s["entity_id"] == wanted))

        return FakeResponse([])


@pytest.fixture
def session():
    return FakeSession()


@pytest.fixture
def home(session):
    return HomeTools(HomeAssistant("http://ha.local:8123/", "token", session=session))


def calls(session):
    return [(url.split("/api")[1], body) for method, url, body in session.requests if method == "POST"]


def test_auth_header_and_url(session):
    HomeAssistant("http://ha.local:8123/", "tok", session=session)

    assert session.headers["Authorization"] == "Bearer tok"


def test_requires_url_and_token():
    with pytest.raises(HomeError):
        HomeAssistant("", "x")


def test_friendly_names_resolve(home, session):
    home.turn_on("living room lamp")

    assert calls(session) == [("/services/light/turn_on", {"entity_id": "light.living_room_lamp"})]


def test_entity_ids_resolve(home, session):
    home.turn_off("switch.fan")

    assert calls(session) == [("/services/switch/turn_off", {"entity_id": "switch.fan"})]


def test_ambiguous_target_lists_candidates_instead_of_guessing(home, session):
    with pytest.raises(HomeError, match="ambiguous") as error:
        home.turn_on("lamp")

    assert "light.living_room_lamp" in str(error.value) and "light.bedroom_lamp" in str(error.value)
    assert calls(session) == []


def test_unknown_target(home):
    with pytest.raises(HomeError, match="No device matches"):
        home.turn_on("jacuzzi")


def test_light_options_only_apply_to_lights(home, session):
    home.turn_on("kitchen", brightness_pct=150, color="Warm Orange", color_temp_kelvin=2700)
    home.turn_on("desk fan", brightness_pct=50)

    first, second = calls(session)

    assert first[1] == {"entity_id": "light.kitchen", "brightness_pct": 100,
                        "color_name": "warmorange", "color_temp_kelvin": 2700}
    assert second[1] == {"entity_id": "switch.fan"}


def test_security_devices_are_blocked_from_everyday_tools(home, session):
    for target in ("front door", "garage door", "house alarm"):
        with pytest.raises(HomeError, match="home.secure"):
            home.turn_off(target)

    with pytest.raises(HomeError, match="home.secure"):
        home.set_cover("garage door", position=100)

    assert calls(session) == []


def test_blinds_are_not_security_devices(home, session):
    home.set_cover("blinds", position=40)

    assert calls(session) == [("/services/cover/set_cover_position", {"entity_id": "cover.blinds", "position": 40})]


def test_secure_actions(home, session):
    home.secure("front door", "unlock")
    home.secure("garage door", "open")
    home.secure("house alarm", "alarm_arm_away")

    assert [c[0] for c in calls(session)] == [
        "/services/lock/unlock", "/services/cover/open_cover", "/services/alarm_control_panel/alarm_arm_away"
    ]


def test_secure_rejects_wrong_actions_and_non_security_devices(home, session):
    with pytest.raises(HomeError):
        home.secure("front door", "alarm_disarm")

    with pytest.raises(HomeError, match="not a security device"):
        home.secure("kitchen", "unlock")

    assert calls(session) == []


def test_climate(home, session):
    home.set_climate("hall", temperature=21.5, hvac_mode="heat")

    assert [c[0] for c in calls(session)] == ["/services/climate/set_hvac_mode", "/services/climate/set_temperature"]

    with pytest.raises(HomeError):
        home.set_climate("hall")

    with pytest.raises(HomeError):
        home.set_climate("kitchen", temperature=20)  # not a climate entity


def test_media(home, session):
    home.media("tv", "pause")
    home.media("tv", "volume_set", volume_pct=30)

    assert calls(session)[0][0] == "/services/media_player/media_pause"
    assert calls(session)[1][1]["volume_level"] == 0.3

    with pytest.raises(HomeError):
        home.media("tv", "volume_set")


def test_scene(home, session):
    home.scene("movie night")

    assert calls(session) == [("/services/scene/turn_on", {"entity_id": "scene.movie"})]


def test_list_filters_and_state_reports_attributes(home):
    assert {e["entity_id"] for e in home.list(domain="light")} == {
        "light.living_room_lamp", "light.kitchen", "light.bedroom_lamp"}
    assert [e["entity_id"] for e in home.list(query="bedroom lamp")] == ["light.bedroom_lamp"]
    assert home.state("hall")["attributes"] == {"temperature": 20}


def test_call_service_passes_data_through(home, session):
    home.call_service("notify", "mobile_app", entity_id="", data={"message": "hi"})

    assert calls(session) == [("/services/notify/mobile_app", {"message": "hi"})]


def test_http_errors_become_readable_failures():
    bad_token = HomeTools(HomeAssistant("http://x", "t", session=FakeSession(401)))
    broken = HomeTools(HomeAssistant("http://x", "t", session=FakeSession(500)))

    with pytest.raises(HomeError, match="rejected the token"):
        bad_token.list()

    with pytest.raises(HomeError, match="error 500"):
        broken.list()


def test_unreachable_server_is_a_homeerror(session):
    def explode(*a, **k):
        raise ConnectionError("no route")

    session.request = explode

    with pytest.raises(HomeError, match="Could not reach"):
        HomeAssistant("http://x", "t", session=session).states()


def test_tool_risk_levels():
    from riya.tools.safety import is_dangerous

    tools = {t.name: t for t in create_home_tools(HomeAssistant("http://x", "t", session=FakeSession()))}

    for name in ("home.secure", "home.call_service"):
        assert is_dangerous(tools[name]) and "always-confirm" in tools[name].metadata.tags

    for name in ("home.turn_on", "home.turn_off", "home.set_climate", "home.list"):
        assert not is_dangerous(tools[name])

    assert all(t.input_schema for t in tools.values())


# ---- behaviours found against a real Home Assistant ----

def test_commands_report_the_state_after_the_call(home, monkeypatch):
    seen = iter([{"entity_id": "light.kitchen", "state": "off", "attributes": {"friendly_name": "Kitchen Light"}}])
    monkeypatch.setattr(home.ha, "state", lambda eid: next(seen))

    assert home.turn_off("kitchen")["state"] == "off"


def test_range_only_climate_mode_explains_itself(home, session):
    STATES.append({"entity_id": "climate.range", "state": "heat_cool",
                   "attributes": {"friendly_name": "Range Stat", "target_temp_low": 19, "target_temp_high": 24}})

    try:
        with pytest.raises(HomeError, match="temp_low and temp_high"):
            home.set_climate("range stat", temperature=21)

        home.set_climate("range stat", temp_low=19, temp_high=24)
        assert calls(session)[-1][1] == {"entity_id": "climate.range", "target_temp_low": 19, "target_temp_high": 24}

        with pytest.raises(HomeError, match="both"):
            home.set_climate("range stat", temp_low=19)
    finally:
        STATES.pop()


def test_cover_without_position_support_says_so(home, session):
    STATES.append({"entity_id": "cover.window", "state": "closed",
                   "attributes": {"friendly_name": "Window", "supported_features": 3}})

    try:
        with pytest.raises(HomeError, match="only opens and closes"):
            home.set_cover("window", position=40)

        home.set_cover("window", action="open")
        assert calls(session)[-1][0] == "/services/cover/open_cover"
    finally:
        STATES.pop()


def test_alarm_code_is_passed_through(home, session):
    home.secure("house alarm", "alarm_disarm", code="1234")

    assert calls(session)[-1] == (
        "/services/alarm_control_panel/alarm_disarm",
        {"entity_id": "alarm_control_panel.house", "code": "1234"},
    )


def test_refused_service_calls_get_a_helpful_message():
    ha = HomeAssistant("http://x", "t", session=FakeSession(500))

    with pytest.raises(HomeError, match="could not do that"):
        ha.call("climate", "set_temperature", {})

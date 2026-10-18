"""Smart home control through Home Assistant's REST API.

Home Assistant already speaks to Hue, Zigbee, Matter, Google Home, Alexa,
Tasmota, MQTT and a thousand other things, so one integration covers the
house. Doors, garage doors, alarms and arbitrary service calls are kept out
of the everyday tools and behind `home.secure` / `home.call_service`, which
ask for approval every single time.
"""

from __future__ import annotations

from riya.tools.builtin.helpers import enum, i, make_tool, n, props, s

SECURE_DOMAINS = {"lock", "alarm_control_panel"}
SECURE_COVER_CLASSES = {"garage", "gate", "door"}


class HomeError(RuntimeError):
    pass


class HomeAssistant:
    def __init__(self, url: str, token: str, session=None, timeout: float = 10):
        if not url or not token:
            raise HomeError("Home Assistant needs both a URL and a token.")

        import requests

        self.base = url.rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        })

    def _request(self, method: str, path: str, **kwargs):
        try:
            response = self.session.request(
                method, f"{self.base}/api{path}", timeout=self.timeout, **kwargs
            )
        except Exception as error:
            raise HomeError(f"Could not reach Home Assistant: {error}")

        if response.status_code == 401:
            raise HomeError("Home Assistant rejected the token.")

        if response.status_code >= 500 and method == "POST":
            # HA reports "that device cannot do this" (wrong mode, missing
            # code, unsupported feature) as a bodyless 500.
            raise HomeError(
                f"Home Assistant could not do that ({response.status_code}). The device may not "
                "support it in its current mode, or it needs a code."
            )

        if response.status_code >= 400:
            raise HomeError(f"Home Assistant error {response.status_code}: {response.text[:200]}")

        return response.json()

    def states(self) -> list:
        return self._request("GET", "/states")

    def state(self, entity_id: str) -> dict:
        return self._request("GET", f"/states/{entity_id}")

    def call(self, domain: str, service: str, data: dict | None = None):
        return self._request("POST", f"/services/{domain}/{service}", json=data or {})

    def resolve(self, target: str, allowed_domains=None) -> dict:
        """Turn 'living room lamp' or 'light.living_room' into one entity state."""

        wanted = target.strip().lower()
        states = self.states()

        if allowed_domains:
            states = [x for x in states if x["entity_id"].split(".")[0] in allowed_domains]

        for entity in states:
            if entity["entity_id"].lower() == wanted:
                return entity

        def name(entity):
            return str(entity.get("attributes", {}).get("friendly_name", "")).lower()

        exact = [e for e in states if name(e) == wanted]

        if len(exact) == 1:
            return exact[0]

        words = wanted.replace(".", " ").replace("_", " ").split()
        loose = exact or [
            e for e in states
            if all(w in name(e) or w in e["entity_id"].lower() for w in words)
        ]

        if len(loose) == 1:
            return loose[0]

        if not loose:
            raise HomeError(f"No device matches '{target}'. Use home.list to see what exists.")

        options = ", ".join(f"{e['entity_id']} ({name(e)})" for e in loose[:8])

        raise HomeError(f"'{target}' is ambiguous. Which one: {options}")


def _is_secure(entity: dict) -> bool:
    domain = entity["entity_id"].split(".")[0]
    device_class = entity.get("attributes", {}).get("device_class")

    return domain in SECURE_DOMAINS or (
        domain == "cover" and device_class in SECURE_COVER_CLASSES
    )


def _summary(entity: dict) -> dict:
    attributes = entity.get("attributes", {})

    return {
        "entity_id": entity["entity_id"],
        "name": attributes.get("friendly_name", ""),
        "state": entity["state"],
    }


def _supports(entity: dict, feature: int) -> bool:
    """False only when the device says it lacks the feature; unknown means try."""
    flags = entity.get("attributes", {}).get("supported_features")

    return True if flags is None else bool(int(flags) & feature)


class HomeTools:
    def __init__(self, client: HomeAssistant):
        self.ha = client

    def _after(self, entity: dict) -> dict:
        """The device's state once the command has run, not before."""
        try:
            return _summary(self.ha.state(entity["entity_id"]))
        except Exception:
            return _summary(entity)

    def _device(self, target: str, domains=None) -> dict:
        entity = self.ha.resolve(target, domains)

        if _is_secure(entity):
            raise HomeError(
                f"{entity['entity_id']} is a security device. Use home.secure for it."
            )

        return entity

    def list(self, query: str = "", domain: str = "") -> list:
        found = []

        for entity in self.ha.states():
            summary = _summary(entity)
            haystack = f"{summary['entity_id']} {summary['name']}".lower()

            if domain and not summary["entity_id"].startswith(domain + "."):
                continue

            if query and not all(w in haystack for w in query.lower().split()):
                continue

            found.append(summary)

        return found[:60]

    def state(self, target: str) -> dict:
        entity = self.ha.resolve(target)
        keep = (
            "brightness", "color_temp_kelvin", "rgb_color", "temperature",
            "current_temperature", "hvac_mode", "current_position",
            "volume_level", "media_title", "unit_of_measurement", "device_class",
            "battery_level",
        )
        attributes = {
            k: v for k, v in entity.get("attributes", {}).items() if k in keep
        }

        return {**_summary(entity), "attributes": attributes}

    def _act(self, entity: dict, service: str, data: dict | None = None) -> dict:
        domain = entity["entity_id"].split(".")[0]
        payload = {"entity_id": entity["entity_id"], **(data or {})}

        # homeassistant.* works across lights, switches, fans, scenes...
        if domain in ("light", "switch", "fan", "input_boolean", "media_player"):
            self.ha.call(domain, service, payload)
        else:
            self.ha.call("homeassistant", service, payload)

        return {**self._after(entity), "requested": service}

    def _switch(self, service: str, target: str, data: dict | None = None) -> dict:
        return self._act(self._device(target), service, data)

    def turn_on(self, target: str, brightness_pct: int | None = None,
                color: str = "", color_temp_kelvin: int | None = None) -> dict:
        data = {}
        entity = self._device(target)

        if entity["entity_id"].startswith("light."):
            if brightness_pct is not None:
                data["brightness_pct"] = max(0, min(100, int(brightness_pct)))

            if color:
                data["color_name"] = color.strip().lower().replace(" ", "")

            if color_temp_kelvin:
                data["color_temp_kelvin"] = int(color_temp_kelvin)

        return self._act(entity, "turn_on", data)

    def turn_off(self, target: str) -> dict:
        return self._switch("turn_off", target)

    def toggle(self, target: str) -> dict:
        return self._switch("toggle", target)

    def set_climate(self, target: str, temperature: float | None = None,
                    hvac_mode: str = "", temp_low: float | None = None,
                    temp_high: float | None = None) -> dict:
        entity = self._device(target, {"climate"})
        eid = entity["entity_id"]
        done = []

        if hvac_mode:
            self.ha.call("climate", "set_hvac_mode", {"entity_id": eid, "hvac_mode": hvac_mode})
            done.append(f"mode {hvac_mode}")
            entity = self.ha.state(eid)

        if temp_low is not None or temp_high is not None:
            if temp_low is None or temp_high is None:
                raise HomeError("Give both temp_low and temp_high for a temperature range.")

            self.ha.call("climate", "set_temperature",
                         {"entity_id": eid, "target_temp_low": temp_low, "target_temp_high": temp_high})
            done.append(f"range {temp_low}-{temp_high}")

        if temperature is not None:
            attributes = entity.get("attributes", {})

            # Auto/heat_cool modes hold a low-high range instead of one target.
            if "temperature" not in attributes and "target_temp_low" in attributes:
                raise HomeError(
                    f"{eid} is in {entity['state']} mode, which uses a range. "
                    "Give temp_low and temp_high, or switch to heat or cool first."
                )

            self.ha.call("climate", "set_temperature", {"entity_id": eid, "temperature": temperature})
            done.append(f"temperature {temperature}")

        if not done:
            raise HomeError("Give a temperature and/or an hvac_mode.")

        return {**self._after(entity), "set": done}

    def set_cover(self, target: str, position: int | None = None, action: str = "") -> dict:
        entity = self._device(target, {"cover"})
        eid = entity["entity_id"]

        if position is not None:
            if not _supports(entity, 4):
                raise HomeError(f"{eid} only opens and closes; it cannot be set to a position.")

            self.ha.call("cover", "set_cover_position",
                         {"entity_id": eid, "position": max(0, min(100, int(position)))})
        elif action in ("open", "close", "stop"):
            self.ha.call("cover", f"{action}_cover", {"entity_id": eid})
        else:
            raise HomeError("Give a position (0-100) or an action: open, close, stop.")

        return {**self._after(entity), "requested": position if position is not None else action}

    def media(self, target: str, action: str, volume_pct: int | None = None) -> dict:
        entity = self._device(target, {"media_player"})
        eid = entity["entity_id"]
        services = {
            "play": "media_play", "pause": "media_pause", "stop": "media_stop",
            "next": "media_next_track", "previous": "media_previous_track",
            "volume_up": "volume_up", "volume_down": "volume_down",
        }

        if action == "volume_set":
            if volume_pct is None:
                raise HomeError("volume_pct is required for volume_set.")

            self.ha.call("media_player", "volume_set",
                         {"entity_id": eid, "volume_level": max(0, min(100, int(volume_pct))) / 100})
        elif action in ("mute", "unmute"):
            self.ha.call("media_player", "volume_mute",
                         {"entity_id": eid, "is_volume_muted": action == "mute"})
        elif action in services:
            self.ha.call("media_player", services[action], {"entity_id": eid})
        else:
            raise HomeError(f"Unknown media action '{action}'.")

        return {**self._after(entity), "requested": action}

    def scene(self, target: str) -> dict:
        entity = self.ha.resolve(target, {"scene", "script"})
        domain = entity["entity_id"].split(".")[0]

        if domain == "scene":
            self.ha.call("scene", "turn_on", {"entity_id": entity["entity_id"]})
        else:
            self.ha.call("script", "turn_on", {"entity_id": entity["entity_id"]})

        return {**_summary(entity), "activated": True}

    def secure(self, target: str, action: str, code: str = "") -> dict:
        entity = self.ha.resolve(target)

        if not _is_secure(entity):
            raise HomeError(f"{entity['entity_id']} is not a security device; use the normal tools.")

        domain = entity["entity_id"].split(".")[0]
        allowed = {
            "lock": {"lock", "unlock", "open"},
            "cover": {"open", "close"},
            "alarm_control_panel": {
                "alarm_arm_home", "alarm_arm_away", "alarm_arm_night", "alarm_disarm",
            },
        }

        if action not in allowed.get(domain, set()):
            raise HomeError(
                f"{domain} supports: {', '.join(sorted(allowed.get(domain, [])))}."
            )

        service = f"{action}_cover" if domain == "cover" else action
        payload = {"entity_id": entity["entity_id"]}

        if code:
            payload["code"] = code

        self.ha.call(domain, service, payload)

        return {**self._after(entity), "requested": action}

    def call_service(self, domain: str, service: str, entity_id: str = "",
                     data: dict | None = None) -> dict:
        payload = dict(data or {})

        if entity_id:
            payload["entity_id"] = entity_id

        self.ha.call(domain, service, payload)

        return {"called": f"{domain}.{service}", "data": payload}


def create_home_tools(client: HomeAssistant) -> list:
    h = HomeTools(client)
    T = make_tool
    target = s("Device name ('living room lamp') or entity id ('light.living_room').")
    kw = {"category": "home", "capabilities": ("home",)}

    return [
        T("home.list", "List smart home devices, optionally filtered by words or domain "
          "(light, switch, climate, cover, media_player, sensor, scene...).",
          h.list, props(query=s("Words to match in the device name."),
                        domain=s("Entity domain, e.g. light.")),
          risk="safe", **kw),
        T("home.state", "Get the current state and key attributes of a device.",
          h.state, props(["target"], target=target), risk="safe", **kw),
        T("home.turn_on", "Turn a device on. For lights you can also set brightness, "
          "a color name, or a white temperature in kelvin.",
          h.turn_on, props(["target"], target=target,
                           brightness_pct=i("0-100."), color=s("CSS color name such as red, orange or blue."),
                           color_temp_kelvin=i("2000 (warm) to 6500 (cool).")),
          **kw),
        T("home.turn_off", "Turn a device off.", h.turn_off,
          props(["target"], target=target), **kw),
        T("home.toggle", "Toggle a device.", h.toggle, props(["target"], target=target), **kw),
        T("home.set_climate", "Set a thermostat/AC temperature and/or mode.",
          h.set_climate, props(["target"], target=target, temperature=n("Target temperature."),
                               temp_low=n("Low end, for heat_cool/auto range modes."),
                               temp_high=n("High end, for heat_cool/auto range modes."),
                               hvac_mode=enum("Mode.", "heat", "cool", "heat_cool", "auto", "dry", "fan_only", "off")),
          **kw),
        T("home.set_cover", "Open, close or position blinds, curtains and shutters "
          "(not garage doors or gates).",
          h.set_cover, props(["target"], target=target, position=i("0 closed - 100 open."),
                             action=enum("Or an action.", "open", "close", "stop")),
          **kw),
        T("home.media", "Control a speaker or TV: play, pause, stop, next, previous, volume.",
          h.media, props(["target", "action"], target=target,
                         action=enum("Action.", "play", "pause", "stop", "next", "previous",
                                     "volume_up", "volume_down", "volume_set", "mute", "unmute"),
                         volume_pct=i("0-100, for volume_set.")),
          **kw),
        T("home.scene", "Activate a scene or run a script.", h.scene,
          props(["target"], target=s("Scene or script name.")), **kw),
        T("home.secure", "Lock, unlock or open doors, garage doors and gates; arm or disarm "
          "the alarm. Always asks the user first.",
          h.secure, props(["target", "action"], target=target,
                          action=enum("Action.", "lock", "unlock", "open", "close",
                                      "alarm_arm_home", "alarm_arm_away", "alarm_arm_night", "alarm_disarm"),
                          code=s("Alarm or lock code, if the device needs one.")),
          risk="dangerous", tags=("always-confirm",), **kw),
        T("home.call_service", "Call any Home Assistant service directly. Last resort for "
          "things the other home tools cannot do.",
          h.call_service, props(["domain", "service"], domain=s("Service domain."),
                                service=s("Service name."), entity_id=s("Target entity."),
                                data={"type": "object", "description": "Service data."}),
          risk="dangerous", tags=("always-confirm",), **kw),
    ]

"""Home Assistant over its REST API: a web address and a long-lived access token (kept in the vault)."""

from __future__ import annotations

import json
import re
import urllib.request

from riya.reach.store import ReachError, load, save

HOW = ("Home Assistant is not connected. In Home Assistant open your profile (bottom left), Security, then 'Create token' under Long-lived access tokens. "
       "Then tell me the address (like http://homeassistant.local:8123) and the token and I will connect.")
COLOURS = {"red": (255, 0, 0), "green": (0, 200, 0), "blue": (0, 0, 255), "yellow": (255, 220, 0), "orange": (255, 140, 0), "purple": (150, 0, 220), "pink": (255, 105, 180),
           "white": (255, 255, 255), "cyan": (0, 220, 220), "magenta": (255, 0, 255), "warm white": (255, 190, 110), "cool white": (200, 220, 255)}
DOMAINS = ("light", "switch", "fan", "cover", "climate", "scene", "script", "media_player", "lock", "sensor", "binary_sensor", "input_boolean", "vacuum", "humidifier", "automation")


def _http(method, url, headers, body, timeout=15):
    req = urllib.request.Request(url, data=body, method=method, headers=headers)

    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()

    except urllib.error.HTTPError as error:
        return error.code, error.read()


class HomeAssistant:
    """`http(method, url, headers, body)` returns (status, bytes); replaceable for tests."""

    def __init__(self, http=_http, vault=None):
        self.http = http
        self.vault = vault

    def _vault(self):
        if self.vault is not None:
            return self.vault

        from riya.connect import secrets

        return secrets

    def _settings(self) -> tuple[str, str]:
        url = load("homeassistant", {}).get("url", "")
        token = self._vault().get_secret("homeassistant:token") if url else ""

        if not url or not token:
            raise ReachError(HOW)

        return url, token

    def connected(self) -> bool:
        try:
            self._settings()

            return True

        except ReachError:
            return False

    def _call(self, method: str, path: str, data=None, url: str = "", token: str = ""):
        if not url:
            url, token = self._settings()

        try:
            status, body = self.http(method, url.rstrip("/") + path, {"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                                     json.dumps(data).encode() if data is not None else None)

        except Exception as error:
            raise ReachError(f"I could not reach Home Assistant at {url}: {str(error)[:120]}. Is it on and on the same network?") from None

        if status == 401:
            raise ReachError("Home Assistant refused the token. Make a new long-lived access token in your Home Assistant profile and connect again.")

        if status >= 400:
            raise ReachError(f"Home Assistant answered {status}: {body.decode('utf-8', 'replace')[:150]}")

        return json.loads(body or b"null")

    def connect(self, url: str, token: str, check: bool = True) -> dict:
        url = (url or "").strip().rstrip("/")

        if not re.match(r"https?://", url) or not token:
            raise ReachError(HOW)

        if check:
            info = self._call("GET", "/api/", url=url, token=token)
            version = (info or {}).get("message", "")
        else:
            version = ""

        self._vault().set_secret("homeassistant:token", token)
        save("homeassistant", {"url": url})

        return {"message": f"Connected to Home Assistant at {url}. {version}".strip()}

    def disconnect(self) -> dict:
        self._vault().delete_secret("homeassistant:token")
        save("homeassistant", {})

        return {"message": "Disconnected Home Assistant and removed its token."}

    # ----------------------------------------------------------- reading

    def states(self) -> list[dict]:
        return self._call("GET", "/api/states") or []

    @staticmethod
    def _entity(s: dict) -> dict:
        a = s.get("attributes", {})
        unit = a.get("unit_of_measurement", "")

        return {"entity_id": s["entity_id"], "name": a.get("friendly_name", s["entity_id"]), "state": s["state"] + (f" {unit}" if unit else ""), "domain": s["entity_id"].split(".")[0]}

    def devices(self, domain: str = "", query: str = "", limit: int = 60) -> dict:
        found = []

        for s in self.states():
            e = self._entity(s)

            if (domain and e["domain"] != domain) or (not domain and e["domain"] not in DOMAINS):
                continue

            if query and query.lower() not in (e["name"] + " " + e["entity_id"]).lower():
                continue

            found.append(e)

        shown = found[:limit]
        text = "; ".join(f"{e['name']} is {e['state']}" for e in shown[:15])

        return {"count": len(found), "entities": shown, "message": (f"{len(found)} devices. " + text + ("." if text else "")) if found else "I found no matching devices in Home Assistant."}

    def resolve(self, name: str, domains: tuple = ()) -> dict:
        """The one entity a spoken name means: 'bedroom light' -> light.bedroom_lamp (asks when two fit equally)."""

        key = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower()).split()
        key = [w for w in key if w not in ("the", "my", "a")]

        if not key:
            raise ReachError("Which device?")

        if "." in name and " " not in name:
            for s in self.states():
                if s["entity_id"] == name:
                    return s

        scored = []

        for s in self.states():
            dom = s["entity_id"].split(".")[0]

            if domains and dom not in domains:
                continue

            hay = re.sub(r"[^a-z0-9 ]", " ", (s.get("attributes", {}).get("friendly_name", "") + " " + s["entity_id"].split(".")[1].replace("_", " ") + " " + dom).lower()).split()
            hits = sum(1 for w in key if w in hay or any(h.startswith(w) for h in hay))

            if hits == len(key):
                scored.append((len(hay) - hits, s))  # fewer extra words = closer match

        if not scored:
            raise ReachError(f"I could not find a device called '{name}' in Home Assistant. Ask me to list your devices.")

        scored.sort(key=lambda x: x[0])
        best = [s for score, s in scored if score == scored[0][0]]

        if len(best) > 1:
            raise ReachError(f"More than one device fits '{name}': " + ", ".join(self._entity(s)["name"] for s in best[:5]) + ". Which one?")

        return best[0]

    def state(self, name: str) -> dict:
        s = self.resolve(name)
        e = self._entity(s)

        return {**e, "attributes": {k: v for k, v in s.get("attributes", {}).items() if k in ("brightness", "temperature", "current_temperature", "humidity", "battery_level", "rgb_color", "current_position")},
                "message": f"{e['name']} is {e['state']}."}

    def sensors(self, query: str = "") -> dict:
        found = [self._entity(s) for s in self.states() if s["entity_id"].split(".")[0] in ("sensor", "binary_sensor")]

        if query:
            found = [e for e in found if query.lower() in (e["name"] + e["entity_id"]).lower()]

        return {"count": len(found), "sensors": found[:60], "message": "; ".join(f"{e['name']}: {e['state']}" for e in found[:12]) or "I found no matching sensors."}

    # ----------------------------------------------------------- doing

    def service(self, domain: str, service: str, data: dict | None = None) -> None:
        self._call("POST", f"/api/services/{domain}/{service}", data or {})

    def _do(self, name: str, domains: tuple, service: str, data: dict | None = None, done: str = "Done.") -> dict:
        s = self.resolve(name, domains)
        domain, entity = s["entity_id"].split(".")[0], s["entity_id"]
        friendly = s.get("attributes", {}).get("friendly_name", entity)
        self.service(domain if domain not in ("input_boolean",) else "input_boolean", service, {"entity_id": entity, **(data or {})})

        return {"entity_id": entity, "message": done.format(name=friendly)}

    def power(self, name: str, on: bool) -> dict:
        s = self.resolve(name, ("light", "switch", "fan", "input_boolean", "media_player", "humidifier", "automation", "climate"))
        domain = s["entity_id"].split(".")[0]
        friendly = s.get("attributes", {}).get("friendly_name", s["entity_id"])
        self.service(domain, "turn_on" if on else "turn_off", {"entity_id": s["entity_id"]})

        return {"entity_id": s["entity_id"], "message": f"Turned {'on' if on else 'off'} {friendly}."}

    def brightness(self, name: str, percent: int) -> dict:
        pct = max(0, min(100, int(percent)))

        if pct == 0:
            return self.power(name, False)

        return self._do(name, ("light",), "turn_on", {"brightness_pct": pct}, "Set {name} to " + f"{pct} percent.")

    def colour(self, name: str, colour: str = "", kelvin: int = 0) -> dict:
        if kelvin:
            return self._do(name, ("light",), "turn_on", {"kelvin": int(kelvin)}, "Set {name} to " + f"{int(kelvin)} kelvin.")

        rgb = COLOURS.get((colour or "").lower().strip())

        if rgb is None:
            m = re.fullmatch(r"#?([0-9a-f]{6})", (colour or "").strip().lower())

            if not m:
                raise ReachError(f"I know these colours: {', '.join(COLOURS)}. Or give a hex code like #ff8800.")

            rgb = tuple(int(m[1][i:i + 2], 16) for i in (0, 2, 4))

        return self._do(name, ("light",), "turn_on", {"rgb_color": list(rgb)}, "Made {name} " + f"{colour}.")

    def temperature(self, name: str, degrees: float) -> dict:
        return self._do(name, ("climate",), "set_temperature", {"temperature": float(degrees)}, "Set {name} to " + f"{degrees:g} degrees.")

    def cover(self, name: str, position: int) -> dict:
        pos = max(0, min(100, int(position)))

        return self._do(name, ("cover",), "set_cover_position", {"position": pos}, "Set {name} to " + f"{pos} percent open.")

    def run(self, name: str) -> dict:
        s = self.resolve(name, ("scene", "script"))
        domain = s["entity_id"].split(".")[0]
        self.service(domain, "turn_on", {"entity_id": s["entity_id"]})

        return {"entity_id": s["entity_id"], "message": f"Ran {s.get('attributes', {}).get('friendly_name', s['entity_id'])}."}

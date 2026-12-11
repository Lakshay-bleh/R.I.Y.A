"""REST, Home Assistant, MQTT and serial connectors, exposed as RIYA tools."""

from __future__ import annotations

import json
import time
from urllib.parse import urlparse

from riya.tools.definition import Tool

MAX_BODY = 20000


def _tool(name, description, handler, props, required, risk, caps):
    return Tool(
        name=name,
        description=description,
        handler=handler,
        input_schema={"type": "object", "properties": props, "required": list(required)},
        metadata={
            "version": "1.0.0",
            "author": "RIYA",
            "category": "connect",
            "tags": ["connector"],
            "capabilities": list(caps),
            "input_description": ", ".join(props) or "No arguments.",
            "output_description": "Reply from the connected service.",
            "risk": risk,
        },
    )


def _session(session):
    if session is not None:
        return session

    import requests

    return requests.Session()


def _clip(text: str) -> str:
    return text if len(text) <= MAX_BODY else text[:MAX_BODY] + "... [cut]"


def _join(base_url: str, path: str) -> str:
    """Join a relative path to the base URL; refuse anything that leaves it."""

    parsed = urlparse(path)

    if parsed.scheme or parsed.netloc or path.startswith("//"):
        raise ValueError("path must be relative to the connection's base URL")

    if ".." in path.split("?")[0].split("/"):
        raise ValueError("path may not contain '..'")

    return base_url.rstrip("/") + "/" + path.lstrip("/")


# ---------------------------------------------------------------- REST


def rest_tools(name: str, settings: dict, secret: str | None, session=None) -> list[Tool]:
    base = settings["base_url"]
    header = settings.get("auth_header", "Authorization")
    http = _session(session)

    def call(method, path, query=None, body=None):
        headers = {"Accept": "application/json"}

        if secret:
            headers[header] = secret

        kwargs = {"headers": headers, "params": query or None, "timeout": 30}

        if body is not None:
            if isinstance(body, (dict, list)):
                kwargs["json"] = body
            else:
                kwargs["data"] = str(body)

        response = http.request(method.upper(), _join(base, path), **kwargs)

        return {"status": response.status_code, "body": _clip(response.text)}

    def get(path, query=None):
        return call("GET", path, query)

    def request(method, path, query=None, body=None):
        if method.upper() not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            raise ValueError("method must be GET, POST, PUT, PATCH or DELETE")

        return call(method, path, query, body)

    path = {"type": "string", "description": f"Path under {base}"}
    query = {"type": "object", "description": "Query string parameters"}

    return [
        _tool(f"rest.{name}.get", f"GET from the {name} API ({base}).", get,
              {"path": path, "query": query}, ["path"], "low", ["network", "read"]),
        _tool(f"rest.{name}.request", f"Send a GET/POST/PUT/PATCH/DELETE request to the {name} API ({base}).",
              request,
              {"method": {"type": "string", "enum": ["GET", "POST", "PUT", "PATCH", "DELETE"]},
               "path": path, "query": query, "body": {"type": "object", "description": "JSON body"}},
              ["method", "path"], "dangerous", ["network", "write"]),
    ]


# ------------------------------------------------------- Home Assistant

# Domains where a wrong call is a physical-safety problem.
SENSITIVE_DOMAINS = {"lock", "alarm_control_panel", "cover", "shell_command", "script", "hassio", "homeassistant"}


def homeassistant_tools(name: str, settings: dict, secret: str | None, session=None) -> list[Tool]:
    base = settings["base_url"].rstrip("/")
    http = _session(session)
    headers = {"Authorization": f"Bearer {secret}"} if secret else {}

    def states(entity_id=None):
        url = f"{base}/api/states" + (f"/{entity_id}" if entity_id else "")
        response = http.get(url, headers=headers, timeout=20)

        if response.status_code >= 400:
            raise RuntimeError(f"Home Assistant {response.status_code}: {response.text[:200]}")

        data = response.json()

        if entity_id:
            return data

        return [
            {"entity_id": item["entity_id"], "state": item["state"],
             "name": item.get("attributes", {}).get("friendly_name")}
            for item in data
        ]

    def call_service(domain, service, entity_id=None, data=None, *, allow_sensitive=False):
        if domain in SENSITIVE_DOMAINS and not allow_sensitive:
            raise ValueError(
                f"'{domain}' is sensitive; use the ha.{name}.call_sensitive_service tool (asks first)."
            )

        body = dict(data or {})

        if entity_id:
            body["entity_id"] = entity_id

        response = http.post(f"{base}/api/services/{domain}/{service}", headers=headers, json=body, timeout=30)

        if response.status_code >= 400:
            raise RuntimeError(f"Home Assistant {response.status_code}: {response.text[:200]}")

        return {"status": response.status_code, "changed": len(response.json()) if response.text else 0}

    props = {
        "domain": {"type": "string", "description": "e.g. light, switch, climate"},
        "service": {"type": "string", "description": "e.g. turn_on, turn_off"},
        "entity_id": {"type": "string", "description": "e.g. light.living_room"},
        "data": {"type": "object", "description": "Extra service data"},
    }

    return [
        _tool(f"ha.{name}.states", f"List Home Assistant entities and states ({name}); pass entity_id for one.",
              states, {"entity_id": {"type": "string"}}, [], "safe", ["network", "read"]),
        _tool(f"ha.{name}.call_service", f"Call a Home Assistant service on {name} (lights, switches, climate...).",
              lambda domain, service, entity_id=None, data=None: call_service(domain, service, entity_id, data),
              props, ["domain", "service"], "moderate", ["network", "write"]),
        _tool(f"ha.{name}.call_sensitive_service",
              f"Call a SENSITIVE Home Assistant service (locks, alarms, covers, scripts) on {name}. Asks first.",
              lambda domain, service, entity_id=None, data=None: call_service(
                  domain, service, entity_id, data, allow_sensitive=True),
              props, ["domain", "service"], "dangerous", ["network", "write"]),
    ]


# ----------------------------------------------------------------- MQTT


def mqtt_tools(name: str, settings: dict, secret: str | None, client_factory=None) -> list[Tool]:
    host = settings["host"]
    port = int(settings.get("port", 1883))
    user = settings.get("username")

    def make():
        if client_factory is not None:
            return client_factory()

        try:
            import paho.mqtt.client as paho

        except ImportError as error:
            raise RuntimeError("MQTT needs paho-mqtt: pip install riya[connect]") from error

        try:  # paho 2.x
            client = paho.Client(paho.CallbackAPIVersion.VERSION2)
        except AttributeError:  # paho 1.x
            client = paho.Client()

        return client

    def connect(client):
        if user:
            client.username_pw_set(user, secret)

        client.connect(host, port, 20)

    def publish(topic, payload, retain=False):
        client = make()
        connect(client)
        client.loop_start()

        try:
            info = client.publish(topic, payload, retain=bool(retain))
            info.wait_for_publish(10)

        finally:
            client.loop_stop()
            client.disconnect()

        return f"Published to {topic}"

    def read(topic, timeout=5):
        client = make()
        box: list = []
        client.on_message = lambda c, u, m, *a: box.append(m.payload.decode("utf-8", "replace"))
        connect(client)
        client.subscribe(topic)
        client.loop_start()
        deadline = time.monotonic() + min(float(timeout), 60)

        try:
            while not box and time.monotonic() < deadline:
                time.sleep(0.05)

        finally:
            client.loop_stop()
            client.disconnect()

        return box[0] if box else None

    return [
        _tool(f"mqtt.{name}.publish", f"Publish a message to the {name} MQTT broker.", publish,
              {"topic": {"type": "string"}, "payload": {"type": "string"}, "retain": {"type": "boolean"}},
              ["topic", "payload"], "moderate", ["network", "write"]),
        _tool(f"mqtt.{name}.read", f"Wait for the next message on a topic from the {name} MQTT broker.", read,
              {"topic": {"type": "string"}, "timeout": {"type": "integer", "description": "seconds, max 60"}},
              ["topic"], "low", ["network", "read"]),
    ]


# --------------------------------------------------------------- serial


def serial_tools(name: str, settings: dict, serial_module=None) -> list[Tool]:
    port = settings["port"]
    baud = int(settings.get("baud", 9600))

    def module():
        if serial_module is not None:
            return serial_module

        try:
            import serial

            return serial

        except ImportError as error:
            raise RuntimeError("Serial devices need pyserial: pip install riya[connect]") from error

    def send(data, read_bytes=0, timeout=2):
        with module().Serial(port, baud, timeout=float(timeout)) as device:
            device.write(str(data).encode("utf-8"))
            device.flush()
            reply = device.read(int(read_bytes)) if read_bytes else b""

        return {"sent": len(str(data)), "reply": reply.decode("utf-8", "replace")}

    def read(read_bytes=64, timeout=2):
        with module().Serial(port, baud, timeout=float(timeout)) as device:
            return device.read(int(read_bytes)).decode("utf-8", "replace")

    return [
        _tool(f"serial.{name}.send", f"Send text to the {name} serial device ({port}) and optionally read the reply.",
              send, {"data": {"type": "string"}, "read_bytes": {"type": "integer"}, "timeout": {"type": "number"}},
              ["data"], "dangerous", ["write", "hardware"]),
        _tool(f"serial.{name}.read", f"Read bytes from the {name} serial device ({port}).", read,
              {"read_bytes": {"type": "integer"}, "timeout": {"type": "number"}}, [], "low", ["read", "hardware"]),
    ]


def list_serial_ports(serial_module=None) -> list[dict]:
    try:
        if serial_module is None:
            import serial.tools.list_ports as lp
        else:
            lp = serial_module.tools.list_ports

        return [{"device": p.device, "description": p.description} for p in lp.comports()]

    except ImportError:
        return []

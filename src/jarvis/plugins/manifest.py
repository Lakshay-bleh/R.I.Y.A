"""No-code plugins.

A user plugin can be described entirely by a `plugin.json` manifest, so a
user never has to write or edit Python to add commands to JARVIS.

    ~/.jarvis/plugins/<name>/plugin.json

At load time the manifest is turned into a real Plugin subclass, so manifest
plugins are indistinguishable from hand-written ones to the loader, the
registry and enable/disable.

Manifest shape:

    {
      "name": "greet",
      "version": "1.0.0",
      "description": "Greeting commands.",
      "commands": [
        {
          "name": "greet",
          "description": "Greet someone by name.",
          "usage": "greet <name>",
          "steps": [
            {"action": "say", "value": "Hello, {1}!"}
          ]
        }
      ]
    }

Supported step actions - all of them declarative, none requiring code:

    say   print text
    run   run a program and show its output
    open  open a URL or file with the OS default application
    ask   prompt the user and remember the answer for later steps
"""

import json
import os
import shlex
import subprocess
import sys
import webbrowser
from pathlib import Path


MANIFEST_NAME = "plugin.json"

ACTIONS = ("say", "run", "open", "ask")

ACTION_HELP = {
    "say": "Print a message",
    "run": "Run a program and show its output",
    "open": "Open a URL or file",
    "ask": "Ask the user a question and reuse the answer",
}


# =====================================================
# Placeholders
# =====================================================

def substitute(text, args, variables=None):
    """Replace {1}, {2}, {*} and {name} placeholders.

    Deliberately not str.format(): a user's literal text may contain braces,
    and format() would raise or expose attribute access.
    """

    if not isinstance(text, str):
        return ""

    variables = variables or {}

    result = []
    index = 0

    while index < len(text):

        char = text[index]

        if char != "{":
            result.append(char)
            index += 1
            continue

        end = text.find("}", index)

        if end == -1:
            # Unclosed brace - keep it literal.
            result.append(text[index:])
            break

        key = text[index + 1:end].strip()

        result.append(_resolve(key, args, variables))

        index = end + 1

    return "".join(result)


def _resolve(key, args, variables):

    if key == "*":
        return " ".join(args)

    if key.isdigit():
        position = int(key)

        if 1 <= position <= len(args):
            return args[position - 1]

        return ""

    if key in variables:
        return str(variables[key])

    # Unknown placeholder - render nothing rather than crashing.
    return ""


# =====================================================
# Validation
# =====================================================

def validate_manifest(data):
    """Return (ok, errors). Kept strict so a bad manifest fails loudly."""

    errors = []

    if not isinstance(data, dict):
        return False, ["Manifest must be a JSON object."]

    name = data.get("name")

    if not isinstance(name, str) or not name.strip():
        errors.append("Manifest needs a non-empty 'name'.")

    version = data.get("version", "1.0.0")

    if not isinstance(version, str) or not version.strip():
        errors.append("'version' must be a non-empty string.")

    description = data.get("description", "")

    if not isinstance(description, str):
        errors.append("'description' must be a string.")

    commands = data.get("commands")

    if not isinstance(commands, list) or not commands:
        errors.append("Manifest needs at least one command.")
        return False, errors

    seen = set()

    for position, command in enumerate(commands, start=1):

        label = f"command #{position}"

        if not isinstance(command, dict):
            errors.append(f"{label} must be an object.")
            continue

        command_name = command.get("name")

        if not isinstance(command_name, str) or not command_name.strip():
            errors.append(f"{label} needs a non-empty 'name'.")
            continue

        label = f"command '{command_name}'"

        if command_name in seen:
            errors.append(f"{label} is defined twice.")

        seen.add(command_name)

        if " " in command_name:
            errors.append(f"{label} may not contain spaces.")

        steps = command.get("steps")

        if not isinstance(steps, list) or not steps:
            errors.append(f"{label} needs at least one step.")
            continue

        for step_number, step in enumerate(steps, start=1):

            step_label = f"{label} step {step_number}"

            if not isinstance(step, dict):
                errors.append(f"{step_label} must be an object.")
                continue

            action = step.get("action")

            if action not in ACTIONS:
                errors.append(
                    f"{step_label} has unknown action "
                    f"'{action}'. Valid: {', '.join(ACTIONS)}."
                )
                continue

            if not isinstance(step.get("value"), str) or not step["value"].strip():
                errors.append(f"{step_label} needs a non-empty 'value'.")

            if action == "ask" and not step.get("save_as", "").strip():
                errors.append(
                    f"{step_label} is an 'ask' step and needs "
                    f"'save_as' so the answer can be reused."
                )

    return (not errors), errors


# =====================================================
# Reading / writing
# =====================================================

def manifest_path(plugin_dir):
    return Path(plugin_dir) / MANIFEST_NAME


def load_manifest(plugin_dir):
    """Return (data, error)."""

    path = manifest_path(plugin_dir)

    if not path.exists():
        return None, f"No {MANIFEST_NAME} in {plugin_dir}."

    try:
        data = json.loads(path.read_text(encoding="utf-8"))

    except json.JSONDecodeError as exc:
        return None, f"{path} is not valid JSON: {exc}"

    except OSError as exc:
        return None, f"Could not read {path}: {exc}"

    ok, errors = validate_manifest(data)

    if not ok:
        return None, f"{path} is invalid:\n  - " + "\n  - ".join(errors)

    return data, None


def save_manifest(plugin_dir, data):
    """Return (ok, error). Validates before writing."""

    ok, errors = validate_manifest(data)

    if not ok:
        return False, "Refusing to save an invalid plugin:\n  - " + "\n  - ".join(errors)

    path = manifest_path(plugin_dir)

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(data, indent=2) + "\n",
            encoding="utf-8",
        )

    except OSError as exc:
        return False, f"Could not write {path}: {exc}"

    return True, None


# =====================================================
# Step execution
# =====================================================

def default_prompt(question):
    """Read a line using the app's prompt session when one is available.

    Falls back to input() outside the REPL (tests, headless use). Builtin
    input() and prompt_toolkit fight over the same stdin buffer and silently
    drop lines, so everything user-facing funnels through here.
    """

    try:
        from jarvis.core.terminal import read_plain

        return read_plain(question)

    except Exception:
        return input(question)


def run_steps(steps, args, prompt=None):
    """Execute a command's steps. Returns the text to display."""

    prompt = prompt or default_prompt

    variables = {}
    output = []

    for step in steps:

        action = step.get("action")
        value = substitute(step.get("value", ""), args, variables)

        if action == "say":
            output.append(value)

        elif action == "ask":
            try:
                answer = prompt(value + " ")

            except (EOFError, KeyboardInterrupt):
                return "Cancelled."

            variables[step.get("save_as", "").strip()] = answer

        elif action == "run":
            output.append(_run_program(value))

        elif action == "open":
            output.append(_open_target(value))

    return "\n".join(part for part in output if part)


def _run_program(command_line):
    """Run a program without a shell.

    No shell means a plugin argument containing ; or | is passed through as a
    literal argument instead of being executed, so a plugin cannot be turned
    into an injection vector by whatever the user types at the prompt.
    """

    if not command_line.strip():
        return ""

    try:
        parts = shlex.split(command_line)

    except ValueError as exc:
        return f"Could not parse command: {exc}"

    if not parts:
        return ""

    try:
        completed = subprocess.run(
            parts,
            capture_output=True,
            text=True,
            timeout=120,
        )

    except FileNotFoundError:
        return f"Command not found: {parts[0]}"

    except subprocess.TimeoutExpired:
        return f"Command timed out: {command_line}"

    except OSError as exc:
        return f"Could not run '{parts[0]}': {exc}"

    text = (completed.stdout or "") + (completed.stderr or "")

    return text.rstrip("\n")


def _open_target(target):

    if not target.strip():
        return ""

    if "://" in target:
        webbrowser.open(target)
        return f"Opened {target}"

    path = Path(target).expanduser()

    if not path.exists():
        return f"Not found: {path}"

    try:
        if sys.platform.startswith("darwin"):
            subprocess.run(["open", str(path)], check=False)

        elif os.name == "nt":
            os.startfile(str(path))  # noqa: S606 - Windows default opener

        else:
            subprocess.run(["xdg-open", str(path)], check=False)

    except OSError as exc:
        return f"Could not open {path}: {exc}"

    return f"Opened {path}"


# =====================================================
# Manifest -> Plugin class
# =====================================================

def build_plugin_class(data):
    """Turn a validated manifest into a real Plugin subclass."""

    from jarvis.plugins.api import Plugin, Command

    plugin_name = data["name"]
    plugin_version = data.get("version", "1.0.0")
    plugin_description = data.get("description", "") or f"{plugin_name} (no-code plugin)"
    command_specs = data["commands"]

    def setup(self, context):

        for spec in command_specs:
            context.register_command(
                Command(
                    name=spec["name"],
                    description=spec.get("description", "") or spec["name"],
                    usage=spec.get("usage") or spec["name"],
                    handler=_make_handler(spec),
                    plugin=self,
                )
            )

    namespace = {
        "name": property(lambda self: plugin_name),
        "version": property(lambda self: plugin_version),
        "description": property(lambda self: plugin_description),
        "dependencies": property(lambda self: list(data.get("dependencies", []))),
        "setup": setup,
        "shutdown": lambda self: None,
        "is_manifest_plugin": True,
        "manifest": data,
    }

    class_name = "".join(
        part.capitalize()
        for part in plugin_name.replace("-", "_").split("_")
        if part
    ) + "ManifestPlugin"

    return type(class_name, (Plugin,), namespace)


def _make_handler(spec):

    steps = spec["steps"]

    def handler(args=None):
        return run_steps(steps, list(args or []))

    handler.__name__ = spec["name"].replace("-", "_")

    return handler

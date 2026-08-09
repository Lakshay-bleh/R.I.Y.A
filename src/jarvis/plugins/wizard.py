"""Interactive, no-code plugin builder.

Asks plain questions and writes a plugin.json. The user never sees Python.
Every prompt goes through an injectable `prompt` callable so the whole flow
can be driven by tests.
"""

from jarvis.plugins.manifest import (
    ACTIONS,
    ACTION_HELP,
    default_prompt,
    save_manifest,
    validate_manifest,
)
from jarvis.plugins.user_plugin import (
    USER_PLUGIN_DIR,
    ensure_user_plugin_dir,
    validate_plugin_name,
)


class Cancelled(Exception):
    """Raised when the user backs out of the wizard."""


def _ask(prompt, question, default=None):

    suffix = f" [{default}]" if default else ""

    try:
        answer = prompt(f"{question}{suffix}: ").strip()

    except (EOFError, KeyboardInterrupt):
        raise Cancelled()

    if not answer and default is not None:
        return default

    return answer


def _ask_required(prompt, question, validate=None):

    while True:

        answer = _ask(prompt, question)

        if not answer:
            print("  Please enter a value (or press Ctrl-C to cancel).")
            continue

        if validate is not None:

            ok, message = validate(answer)

            if not ok:
                print(f"  {message}")
                continue

        return answer


def _ask_yes_no(prompt, question, default=True):

    hint = "Y/n" if default else "y/N"

    while True:

        answer = _ask(prompt, f"{question} ({hint})", default="")

        if not answer:
            return default

        if answer.lower() in ("y", "yes"):
            return True

        if answer.lower() in ("n", "no"):
            return False

        print("  Please answer y or n.")


def _ask_choice(prompt, question, options):
    """options: list of (key, label)."""

    print()
    print(f"  {question}")

    for number, (_, label) in enumerate(options, start=1):
        print(f"    {number}. {label}")

    while True:

        answer = _ask(prompt, "  Choose", default="1")

        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1][0]

        # Allow typing the action name directly.
        for key, _ in options:
            if answer.lower() == key:
                return key

        print(f"  Enter a number from 1 to {len(options)}.")


# =====================================================
# Steps
# =====================================================

def _build_step(prompt):

    action = _ask_choice(
        prompt,
        "What should this step do?",
        [(name, f"{name:5} - {ACTION_HELP[name]}") for name in ACTIONS],
    )

    if action == "say":
        value = _ask_required(
            prompt,
            "  Text to print (use {1} for the first word typed, {*} for all)",
        )
        return {"action": "say", "value": value}

    if action == "run":
        value = _ask_required(
            prompt,
            "  Program to run (e.g. 'git status', placeholders allowed)",
        )
        return {"action": "run", "value": value}

    if action == "open":
        value = _ask_required(
            prompt,
            "  URL or file path to open",
        )
        return {"action": "open", "value": value}

    question = _ask_required(prompt, "  Question to ask the user")

    save_as = _ask_required(
        prompt,
        "  Remember the answer as (a short name, used later as {name})",
    )

    return {
        "action": "ask",
        "value": question,
        "save_as": save_as,
    }


def existing_command_names():
    """Names already taken by core commands, aliases and loaded plugins.

    Registering a duplicate makes the whole plugin fail to load, so the wizard
    catches the clash while the user can still pick another name.
    """

    try:
        from jarvis.core.aliases import aliases
        from jarvis.core.registry import commands

        return set(commands) | set(aliases)

    except Exception:
        return set()


def _build_command(prompt, existing_names, reserved=None):

    if reserved is None:
        reserved = existing_command_names()

    def check_name(name):

        if " " in name:
            return False, "Command names cannot contain spaces."

        if name in existing_names:
            return False, f"'{name}' is already used in this plugin."

        if name in reserved:
            return False, (
                f"'{name}' is already a JARVIS command. "
                f"Pick a different name."
            )

        return True, name

    name = _ask_required(
        prompt,
        "\nCommand name (what you will type in JARVIS)",
        validate=check_name,
    )

    description = _ask(
        prompt,
        "Short description",
        default=f"Run {name}.",
    )

    usage = _ask(prompt, "Usage line", default=name)

    steps = []

    while True:

        steps.append(_build_step(prompt))

        if not _ask_yes_no(prompt, "\nAdd another step to this command?", default=False):
            break

    return {
        "name": name,
        "description": description,
        "usage": usage,
        "steps": steps,
    }


# =====================================================
# Preview
# =====================================================

def describe_manifest(data):

    lines = [
        f"Plugin:      {data['name']}",
        f"Version:     {data.get('version', '1.0.0')}",
        f"Description: {data.get('description', '')}",
        "",
        "Commands:",
    ]

    for command in data["commands"]:

        lines.append(f"  {command['name']} - {command.get('description', '')}")

        for step in command["steps"]:

            action = step.get("action")
            value = step.get("value", "")

            if action == "ask":
                lines.append(
                    f"      ask   \"{value}\" -> {{{step.get('save_as')}}}"
                )
            else:
                lines.append(f"      {action:5} {value}")

    return "\n".join(lines)


# =====================================================
# Entry point
# =====================================================

def run_wizard(prompt=None, name=None, reserved=None):
    """Build a plugin interactively.

    Returns (ok, message, plugin_name).
    """

    prompt = prompt or default_prompt

    if reserved is None:
        reserved = existing_command_names()

    print()
    print("Let's build a plugin. No coding required.")
    print("Press Ctrl-C at any point to cancel.")

    try:

        def check_plugin_name(candidate):

            ok, result = validate_plugin_name(candidate)

            if not ok:
                return False, result

            if (USER_PLUGIN_DIR / result).exists():
                return False, f"Plugin '{result}' already exists."

            return True, result

        if name:

            ok, message = check_plugin_name(name)

            if not ok:
                return False, message, None

            plugin_name = name

        else:
            plugin_name = _ask_required(
                prompt,
                "\nPlugin name",
                validate=check_plugin_name,
            )

        description = _ask(
            prompt,
            "What does this plugin do",
            default=f"{plugin_name} commands.",
        )

        commands = []
        used_names = set()

        while True:

            command = _build_command(prompt, used_names, reserved)

            commands.append(command)
            used_names.add(command["name"])

            if not _ask_yes_no(prompt, "\nAdd another command?", default=False):
                break

        data = {
            "name": plugin_name,
            "version": "1.0.0",
            "description": description,
            "commands": commands,
        }

        ok, errors = validate_manifest(data)

        if not ok:
            return False, "Could not build plugin:\n  - " + "\n  - ".join(errors), None

        print()
        print(describe_manifest(data))
        print()

        if not _ask_yes_no(prompt, "Save this plugin?", default=True):
            return False, "Cancelled - nothing was saved.", None

    except Cancelled:
        return False, "\nCancelled - nothing was saved.", None

    ensure_user_plugin_dir()

    plugin_dir = USER_PLUGIN_DIR / plugin_name
    plugin_dir.mkdir(parents=True, exist_ok=True)

    ok, error = save_manifest(plugin_dir, data)

    if not ok:
        return False, error, None

    return (
        True,
        f"Plugin '{plugin_name}' saved to {plugin_dir / 'plugin.json'}",
        plugin_name,
    )


def add_command_to_plugin(plugin_dir, prompt=None):
    """Append one more command to an existing manifest plugin."""

    prompt = prompt or default_prompt

    from jarvis.plugins.manifest import load_manifest

    data, error = load_manifest(plugin_dir)

    if error:
        return False, error

    used_names = {command["name"] for command in data["commands"]}

    try:
        command = _build_command(prompt, used_names)

    except Cancelled:
        return False, "\nCancelled - nothing was saved."

    data["commands"].append(command)

    ok, error = save_manifest(plugin_dir, data)

    if not ok:
        return False, error

    return True, f"Command '{command['name']}' added to '{data['name']}'."

"""1.20.0: the owner can add his own tools. `riya tools new` scaffolds a template, and a tool whose own
argument is called "name" can still be run (it used to clash with Forge.run's first argument)."""

import json

from riya.forge import Forge
from riya.tool_templates import TEMPLATES


def test_templates_are_valid_python_with_run():
    for kind, (code, props, network, changes) in TEMPLATES.items():
        compile(code, f"{kind}.py", "exec")
        assert "def run(" in code and isinstance(props, dict)


def test_new_scaffolds_a_runnable_tool(tmp_path):
    forge = Forge(folder=tmp_path)
    code, props, network, changes = TEMPLATES["basic"]
    out = forge.create("greet", "my greeter", code.strip(), parameters=props, network=network, changes_system=changes)
    assert out["tested"]
    assert (tmp_path / "greet.py").exists() and (tmp_path / "greet.json").exists()


def test_a_tool_argument_called_name_still_runs(tmp_path):
    forge = Forge(folder=tmp_path)
    code, props, _, _ = TEMPLATES["basic"]
    forge.create("greet", "my greeter", code.strip(), parameters=props)
    result = forge.run("greet", name="Lakshay")          # positional tool name, keyword arg "name" -> no clash
    assert "Lakshay" in json.dumps(result, default=str)

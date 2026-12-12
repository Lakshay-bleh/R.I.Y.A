"""1.6 BUILD UNLIMITED TOOLS: the agent writes a tool, it is tested in a sandbox, registered, listed, and approved before its first real run."""

import json

import pytest

from riya.forge import Forge, ForgeError, forge_tools

COUNT = '''
import glob, os

def run(folder="~/Downloads"):
    return {"count": len(glob.glob(os.path.join(os.path.expanduser(folder), "**", "*.pdf"), recursive=True))}

def test():
    import tempfile
    d = tempfile.mkdtemp()
    open(os.path.join(d, "a.pdf"), "w").close()
    open(os.path.join(d, "b.txt"), "w").close()
    assert run(folder=d) == {"count": 1}
'''


@pytest.fixture
def forge(tmp_path):
    return Forge(tmp_path / "tools")


def test_create_tests_saves_and_lists(forge, tmp_path):
    made = forge.create("count_pdfs", "Count the PDF files in a folder", COUNT, {"folder": {"type": "string"}})
    assert made["tested"] and made["test"] == "test passed" and not made["replaced"]
    assert (tmp_path / "tools" / "count_pdfs.py").exists()
    [meta] = forge.mine()
    assert meta["name"] == "count_pdfs" and meta["approved"] is False and meta["parameters"] == {"folder": {"type": "string"}}
    folder = tmp_path / "pdfs"
    folder.mkdir()
    (folder / "x.pdf").write_text("x")
    (folder / "y.PDF").write_text("y")
    assert forge.run("count_pdfs", folder=str(folder)) == {"count": 1}
    assert forge.meta("count_pdfs")["approved"] and forge.meta("count_pdfs")["runs"] == 1


def test_bad_tools_are_refused_before_anything_is_saved(forge):
    for name, code, message in [("Bad Name", COUNT, "lowercase"), ("nodefs", "x = 1", "def run"), ("syntax_bad", "def run(:\n", "syntax error")]:
        with pytest.raises(ForgeError, match=message):
            forge.create(name, "d", code)

    with pytest.raises(ForgeError, match="description"):
        forge.create("fine_name", " ", COUNT)

    assert forge.mine() == []


def test_a_failing_test_is_reported_and_not_registered(forge):
    code = "def run():\n    return 1\n\ndef test():\n    assert run() == 2\n"
    made = forge.create("wrong_answer", "returns one", code)
    assert made["tested"] is False and "AssertionError" in forge.meta("wrong_answer")["test"]
    assert forge.tools() == []


def test_sandbox_blocks_changes_and_network_unless_declared(forge, tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("keep me")
    forge.create("deleter", "deletes a file", f"import os\ndef run():\n    os.remove({str(victim)!r})\n    return 'gone'\n")

    with pytest.raises(ForgeError, match="needs changes_system"):
        forge.run("deleter")

    forge.create("writer", "writes a file", f"def run():\n    open({str(tmp_path / 'w.txt')!r}, 'w').write('x')\n")

    with pytest.raises(ForgeError, match="changes_system"):
        forge.run("writer")

    forge.create("runner", "runs a program", "import subprocess\ndef run():\n    return subprocess.run(['echo', 'hi'], capture_output=True).stdout.decode()\n")

    with pytest.raises(ForgeError, match="changes_system"):
        forge.run("runner")

    forge.create("online", "fetches", "import urllib.request\ndef run():\n    return urllib.request.urlopen('http://127.0.0.1:9/').read()\n")

    with pytest.raises(ForgeError, match="network"):
        forge.run("online")

    assert victim.read_text() == "keep me"
    forge.create("writer2", "writes with permission", f"def run():\n    open({str(tmp_path / 'w2.txt')!r}, 'w').write('ok')\n    return 'done'\n", changes_system=True)
    assert forge.run("writer2") == "done" and (tmp_path / "w2.txt").read_text() == "ok"


def test_runs_have_a_time_limit(forge):
    forge.create("slow_one", "never ends", "import time\ndef run():\n    time.sleep(30)\n")
    forge.runner = lambda path, mode, network, changes, args=None, timeout=1, python=None: __import__("riya.forge", fromlist=["x"]).sandbox_run(path, mode, network, changes, args, 1)

    with pytest.raises(ForgeError, match="timed out"):
        forge.run("slow_one")


def test_new_tools_need_approval_until_their_first_run(forge):
    forge.create("count_pdfs", "Count PDFs", COUNT, {"folder": {"type": "string"}})
    tool = forge.tools()[0]
    assert tool.name == "mine.count_pdfs" and tool.metadata["risk"] == "dangerous"
    forge.run("count_pdfs", folder="/nonexistent")
    assert forge.tools()[0].metadata["risk"] == "low"

    forge.create("net_tool", "needs internet", "def run():\n    return 1\n", network=True)
    forge.run("net_tool")
    assert {t.name: t.metadata["risk"] for t in forge.tools()}["mine.net_tool"] == "dangerous"


def test_a_whole_schema_given_as_parameters_is_unwrapped(forge):
    schema = {"type": "object", "properties": {"directory": {"type": "string"}}, "required": ["directory"], "network": False}
    forge.create("count_in", "count", "def run(directory):\n    return 1\n", schema)
    meta = forge.meta("count_in")
    assert meta["parameters"] == {"directory": {"type": "string"}} and meta["required"] == ["directory"] and meta["network"] is False
    assert forge.tools()[0].input_schema == {"type": "object", "properties": {"directory": {"type": "string"}}, "required": ["directory"]}


def test_agent_tools_create_and_register_live(forge):
    registered = []
    tools = {t.name: t for t in forge_tools(forge, registered.append)}
    result = tools["forge.create_tool"].handler(name="count_pdfs", description="Count PDFs", code=COUNT, parameters='{"folder": {"type": "string"}}')
    assert result["tool"] == "mine.count_pdfs" and registered[0].name == "mine.count_pdfs"
    assert registered[0].handler(folder="/nonexistent") == {"count": 0}
    assert tools["forge.list_tools"].handler()["tools"][0]["name"] == "count_pdfs"

    with pytest.raises(ForgeError, match="JSON object"):
        tools["forge.create_tool"].handler(name="other_one", description="d", code=COUNT, parameters="{bad")

    assert tools["forge.delete_tool"].handler(name="count_pdfs") == {"deleted": True} and forge.mine() == []


def test_tool_service_includes_the_forge_and_mine_tools(tmp_path, monkeypatch):
    monkeypatch.setenv("RIYA_TOOLS_DIR", str(tmp_path / "t"))
    Forge().create("count_pdfs", "Count PDFs", COUNT)
    from riya.agent.toolset import build_tool_service

    names = {t.name for t in build_tool_service().list_tools()}
    assert {"forge.create_tool", "forge.list_tools", "mine.count_pdfs", "screen.read", "sound.list", "devices.plugged"} <= names


def test_riya_tools_mine_lists_them(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("RIYA_TOOLS_DIR", str(tmp_path / "t"))
    from riya.cli_ext import dispatch

    assert dispatch(["riya", "tools", "mine"]) == 0
    assert "No tools of my own yet" in capsys.readouterr().out
    Forge().create("count_pdfs", "Count PDFs", COUNT)
    assert dispatch(["riya", "tools", "mine"]) == 0
    shown = capsys.readouterr().out
    assert "count_pdfs" in shown and "tested" in shown
    assert dispatch(["riya", "tools", "delete", "count_pdfs"]) == 0
    assert dispatch(["riya", "tools"]) == 0

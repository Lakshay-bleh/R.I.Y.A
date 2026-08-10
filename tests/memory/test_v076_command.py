import pytest

from riya.commands import memory as memory_command_module
from riya.commands.memory import memory_command
from riya.core.help_data import help_data
from riya.core.registry import commands
from riya.memory.manager import MemoryManager
from riya.memory.store import MemoryStore


@pytest.fixture(autouse=True)
def isolated_command_manager(tmp_path):
    """Give the command its own store, and never touch the real one."""

    memory_command_module._manager = MemoryManager(
        store=MemoryStore(path=tmp_path / "memory.json")
    )

    yield

    memory_command_module.reset_manager()


def run(capsys, *args):
    memory_command(list(args))

    return capsys.readouterr().out


def only_id(capsys, *args):
    """Run a command that reports an id, and return that id."""

    out = run(capsys, *args)

    return out.split()[-1].rstrip(".")


# ============================================================
# REGISTRATION
# ============================================================


def test_memory_is_registered():
    assert "memory" in commands


def test_memory_has_a_help_entry():
    assert "memory" in help_data
    assert help_data["memory"]["category"] == "Memory"


# ============================================================
# USAGE
# ============================================================


def test_no_arguments_shows_usage(capsys):
    assert "Usage:" in run(capsys)


def test_unknown_action(capsys):
    out = run(capsys, "frobnicate")

    assert "Unknown memory command" in out


# ============================================================
# ADD
# ============================================================


def test_add(capsys):
    out = run(capsys, "add", "RIYA", "is", "an", "AI", "OS")

    assert "Remembered as mem_" in out


def test_add_without_text(capsys):
    assert "Usage: memory add" in run(capsys, "add")


def test_add_with_type(capsys):
    memory_id = only_id(
        capsys,
        "add",
        "dark",
        "mode",
        "--type",
        "user_preference",
    )

    out = run(capsys, "show", memory_id)

    assert "[user_preference]" in out


def test_add_with_unknown_type(capsys):
    out = run(capsys, "add", "x", "--type", "nonsense")

    assert "Unknown memory type" in out


def test_add_with_importance_and_tags(capsys):
    memory_id = only_id(
        capsys,
        "add",
        "ship",
        "it",
        "--importance",
        "8",
        "--tag",
        "work",
    )

    out = run(capsys, "show", memory_id)

    assert "(!8)" in out
    assert "#work" in out


def test_add_with_bad_importance(capsys):
    assert "whole number" in run(
        capsys,
        "add",
        "x",
        "--importance",
        "high",
    )


def test_add_with_out_of_range_importance(capsys):
    assert "between" in run(
        capsys,
        "add",
        "x",
        "--importance",
        "99",
    )


def test_add_with_expiry(capsys):
    out = run(capsys, "add", "temporary", "--expires-in", "3600")

    assert "Remembered as mem_" in out


def test_add_with_bad_expiry(capsys):
    assert "number of seconds" in run(
        capsys,
        "add",
        "x",
        "--expires-in",
        "soon",
    )


def test_option_without_a_value(capsys):
    assert "Missing value" in run(capsys, "add", "x", "--tag")


# ============================================================
# LIST / COUNT / SHOW
# ============================================================


def test_list_when_empty(capsys):
    assert "No memories." in run(capsys, "list")


def test_list(capsys):
    run(capsys, "add", "first thing")
    run(capsys, "add", "second thing")

    out = run(capsys, "list")

    assert "first thing" in out
    assert "second thing" in out


def test_list_filtered_by_tag(capsys):
    run(capsys, "add", "tagged one", "--tag", "work")
    run(capsys, "add", "untagged one")

    out = run(capsys, "list", "--tag", "work")

    assert "tagged one" in out
    assert "untagged one" not in out


def test_count(capsys):
    assert run(capsys, "count").strip() == "0"

    run(capsys, "add", "one")

    assert run(capsys, "count").strip() == "1"


def test_show_missing(capsys):
    assert "not found" in run(capsys, "show", "mem_missing")


def test_show_requires_one_id(capsys):
    assert "Usage: memory show" in run(capsys, "show")


# ============================================================
# SEARCH / SIMILAR
# ============================================================


def test_search(capsys):
    run(capsys, "add", "python is useful")
    run(capsys, "add", "bread is tasty")

    out = run(capsys, "search", "python")

    assert "python is useful" in out
    assert "bread" not in out


def test_search_with_no_match(capsys):
    run(capsys, "add", "python")

    assert "Nothing matched." in run(capsys, "search", "rust")


def test_search_without_text(capsys):
    assert "Usage: memory search" in run(capsys, "search")


def test_similar(capsys):
    run(capsys, "add", "RIYA remembers things between sessions")
    run(capsys, "add", "bread is baked in an oven")

    out = run(capsys, "similar", "sessions remembers")

    assert "RIYA remembers" in out
    assert "bread" not in out


def test_similar_with_no_match(capsys):
    run(capsys, "add", "python")

    assert "Nothing similar." in run(
        capsys,
        "similar",
        "quantum chromodynamics",
    )


# ============================================================
# TAGS
# ============================================================


def test_tag_and_untag(capsys):
    memory_id = only_id(capsys, "add", "taggable")

    assert "Tagged" in run(capsys, "tag", memory_id, "work")
    assert "work" in run(capsys, "tags")

    assert "Untagged" in run(capsys, "untag", memory_id, "work")
    assert "No tags." in run(capsys, "tags")


def test_tag_missing_memory(capsys):
    assert "not found" in run(capsys, "tag", "mem_missing", "work")


def test_tag_requires_both_arguments(capsys):
    assert "Usage: memory tag" in run(capsys, "tag", "mem_x")


# ============================================================
# FORGET / CLEANUP / CLEAR
# ============================================================


def test_forget(capsys):
    memory_id = only_id(capsys, "add", "temporary")

    assert "forgotten" in run(capsys, "forget", memory_id)
    assert "not found" in run(capsys, "show", memory_id)


def test_forget_missing(capsys):
    assert "not found" in run(capsys, "forget", "mem_missing")


def test_cleanup(capsys):
    out = run(capsys, "cleanup")

    assert "Removed 0 expired memories." in out


def test_clear(capsys):
    run(capsys, "add", "one")
    run(capsys, "add", "two")

    assert "cleared" in run(capsys, "clear")
    assert run(capsys, "count").strip() == "0"

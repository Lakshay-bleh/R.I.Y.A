"""RIYA is its own project. It must not mention, depend on, or borrow the identity of another
product that happens to live on the same machine."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = "es" + "canor"  # spelled in two pieces so this file does not trip its own check
SUFFIXES = {".py", ".md", ".json", ".toml", ".txt", ".yml", ".yaml", ".ps1", ".sh", ".cfg"}


def scan(relative: str) -> list[str]:
    base = ROOT / relative
    files = [base] if base.is_file() else [p for p in base.rglob("*") if p.is_file() and p.suffix in SUFFIXES]
    hits = []

    for path in files:
        if "__pycache__" in path.parts:
            continue

        for number, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if FORBIDDEN in line.lower():
                hits.append(f"{path.relative_to(ROOT)}:{number}")

    return hits


def test_no_other_product_name_in_source_docs_readme_changelog_or_tests():
    hits = []

    for target in ("src", "docs", "tests", "README.md", "CHANGELOG.md", "requirements.txt", "pyproject.toml", ".github"):
        if (ROOT / target).exists():
            hits += scan(target)

    assert hits == [], f"RIYA must not reference the other project: {hits}"


def test_no_old_internal_feature_name_either():
    old = "guard" + "ian"
    hits = []

    for target in ("src", "docs", "README.md", "CHANGELOG.md"):
        base = ROOT / target
        files = [base] if base.is_file() else [p for p in base.rglob("*") if p.is_file() and p.suffix in SUFFIXES]

        for path in files:
            if old in path.read_text(encoding="utf-8", errors="ignore").lower() and path.name != "CHANGELOG.md":
                hits.append(str(path.relative_to(ROOT)))

    assert hits == []


def test_the_catalogue_has_no_entry_for_it_and_no_model_preference_for_it():
    from riya.mcpcat.catalog import CATALOG
    from riya.ai.providers import _pick_ollama_model

    assert FORBIDDEN not in {e.id for e in CATALOG}
    assert _pick_ollama_model([FORBIDDEN + "-fast:latest", "qwen3.5:2b"]) == "qwen3.5:2b"
    assert _pick_ollama_model([FORBIDDEN + "-fast:latest", "llama3.2:1b"]) == "llama3.2:1b"

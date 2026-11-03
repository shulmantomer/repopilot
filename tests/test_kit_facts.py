"""Per-file facts: the one-pass tables behind find_symbol and related_tests (kit-v1.1)."""

import ast
from pathlib import Path

import pytest

from gitfixture import make_shop_repo
from repopilot import symbols
from repopilot.symbols import file_facts, find_symbol, parse, python_files, references, save_facts


@pytest.fixture(scope="module")
def shop(tmp_path_factory) -> Path:
    return make_shop_repo(tmp_path_factory.mktemp("shop") / "shop")


@pytest.fixture(autouse=True)
def fresh_caches():
    symbols.clear_caches()
    yield
    symbols.clear_caches()


def walked_references(tree: ast.Module, name: str, attributes_only: bool) -> list[int]:
    """kit-v1's algorithm: walk the whole tree for each name."""
    found: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == name:
            if not attributes_only and not isinstance(node.ctx, ast.Store):
                found.add(node.lineno)
        elif isinstance(node, ast.Attribute) and node.attr == name:
            found.add(node.end_lineno)
        elif isinstance(node, ast.alias) and name in (node.asname, node.name.split(".")[-1]):
            found.add(node.lineno)
    return sorted(found)


def identifiers(tree: ast.Module) -> set[str]:
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.alias):
            names.update(filter(None, (node.asname, node.name.split(".")[-1])))
    return names


def test_facts_give_the_same_references_as_walking_the_tree(shop):
    checked = 0
    for path, kind in python_files(shop):
        tree, lines = parse(shop / path)
        facts = file_facts(path, tree, lines, kind)
        for name in identifiers(tree) | {"missing_name"}:
            for attributes_only in (False, True):
                got = [r.line for r in references(path, facts, lines, name, attributes_only)]
                assert got == walked_references(tree, name, attributes_only), (path, name)
                checked += 1
    assert checked > 50


def test_every_name_a_file_records_appears_in_its_text(shop):
    # The text pre-filter skips a file when the name isn't in its text; that is exact only if
    # every name its facts can match is spelled out in the source.
    for path, kind in python_files(shop):
        tree, lines = parse(shop / path)
        text = (shop / path).read_bytes().decode("utf-8", errors="replace")
        facts = file_facts(path, tree, lines, kind)
        recorded = set(facts.names) | set(facts.attributes) | set(facts.aliases)
        recorded |= {d.qualname.split(".")[-1] for d in facts.definitions}
        recorded |= {name for _, used in facts.tests for name in used}
        assert all(name in text for name in recorded), path


def test_saved_facts_are_used_until_the_file_changes(tmp_path, monkeypatch):
    repo = make_shop_repo(tmp_path / "shop")
    before = find_symbol(repo, "Cart")
    save_facts(repo, tmp_path / "index")
    symbols.clear_caches()
    symbols.use_saved_facts(tmp_path / "index")

    parsed = []
    real_parse = symbols.parse
    monkeypatch.setattr(symbols, "parse", lambda file: parsed.append(file) or real_parse(file))
    assert find_symbol(repo, "Cart") == before
    assert parsed == []  # every file came from the saved facts

    edited = next(path for path, _ in python_files(repo) if "Cart" in (repo / path).read_text())
    target = repo / edited
    target.write_text(target.read_text() + "\nCart  # a new use\n")
    after = find_symbol(repo, "Cart")

    assert parsed == [target]
    assert after != before and "# a new use" in after

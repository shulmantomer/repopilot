import re
from pathlib import Path

import pytest

from gitfixture import make_shop_repo
from repopilot.index.store import build_index
from repopilot.mcp_server import ToolError
from repopilot.search.engine import SearchEngine
from repopilot.tools import Toolbox


@pytest.fixture(scope="module")
def shop(tmp_path_factory) -> Path:
    return make_shop_repo(tmp_path_factory.mktemp("shop") / "shop")


def toolbox(root: Path) -> Toolbox:
    return Toolbox(root, lambda: SearchEngine(build_index(root)))


def test_the_tools_and_their_texts_fit_claude_codes_limits():
    tools = Toolbox(Path("."), lambda: None)
    definitions = tools.definitions()

    names = [tool["name"] for tool in definitions]
    assert names == ["search", "find_symbol", "related_tests", "get_conventions"]
    assert len(tools.instructions) <= 2048
    for tool in definitions:
        assert len(tool["description"]) <= 2048
        assert tool["inputSchema"]["type"] == "object"
        for name in tool["inputSchema"].get("properties", {}):
            assert re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", name)


# --- search ---------------------------------------------------------------------------------


def test_search_returns_ranked_hits_with_citations_and_snippets(shop):
    text = toolbox(shop).call("search", {"query": "total price with tax"})

    first = text.split("\n2. ")[0]
    assert "1. shop/cart.py:21-27" in first
    assert "def total(cart, tax=TAX):" in first


def test_search_filters_by_kind(shop):
    text = toolbox(shop).call("search", {"query": "tax totals", "kinds": ["commit"]})

    assert text.startswith('1 result for "tax totals":')
    assert "1. commit " in text and "Add tax to totals" in text
    assert "shop/cart.py:" not in text


@pytest.mark.parametrize(
    "arguments",
    [{"query": " "}, {"query": "x", "kinds": ["nope"]}, {"query": "x", "k": 0}, {"k": 3}],
)
def test_search_rejects_bad_arguments(shop, arguments):
    with pytest.raises(ToolError):
        toolbox(shop).call("search", arguments)


def test_search_marks_hits_in_files_changed_since_indexing(tmp_path):
    repo = make_shop_repo(tmp_path / "shop")
    tools = toolbox(repo)
    tools.call("search", {"query": "fmt"})  # builds the index
    (repo / "shop" / "util.py").write_text("def fmt(value):\n    return str(value)\n")

    text = tools.call("search", {"query": "fmt value"})

    assert "shop/util.py:1-2" in text and "changed since indexing" in text


def test_a_failed_index_load_is_reported_to_claude(shop):
    def broken():
        raise OSError("no index here")

    with pytest.raises(ToolError, match="no index here"):
        Toolbox(shop, broken).call("search", {"query": "cart"})


# --- find_symbol ----------------------------------------------------------------------------


def test_find_symbol_shows_a_class_and_where_it_is_used(shop):
    text = toolbox(shop).call("find_symbol", {"name": "Cart"})

    assert "shop/cart.py:6-18" in text and "class Cart:" in text and "A cart of items." in text
    for reference in (
        "shop/__init__.py:1",
        "tests/test_cart.py:1",
        "tests/test_cart.py:5",
        "tests/test_cart.py:14",
    ):
        assert reference in text


def test_find_symbol_takes_a_qualified_method_name(shop):
    text = toolbox(shop).call("find_symbol", {"name": "Cart.add"})

    assert "shop/cart.py:16-18" in text
    assert "def add(self, name, price):" in text and "Add an item." in text
    assert "tests/test_cart.py:6" in text


def test_find_symbol_includes_decorators_and_finds_module_constants(shop):
    tools = toolbox(shop)

    assert "shop/cart.py:12-14" in tools.call("find_symbol", {"name": "size"})
    constant = tools.call("find_symbol", {"name": "TAX"})
    assert "- shop/cart.py:3  variable TAX" in constant  # one line: no range
    assert "shop/cart.py:21" in constant


def test_a_class_members_references_are_attribute_uses_only(shop):
    text = toolbox(shop).call("find_symbol", {"name": "size"})

    assert "shop/report.py:2" in text  # cart.size
    assert "shop/report.py:3" not in text  # a local variable that happens to be called size


def test_find_symbol_says_when_nothing_matches(shop):
    assert "No definition" in toolbox(shop).call("find_symbol", {"name": "missing_name"})


def test_find_symbol_needs_a_name(shop):
    with pytest.raises(ToolError):
        toolbox(shop).call("find_symbol", {"name": " "})


# --- related_tests --------------------------------------------------------------------------


def test_related_tests_of_a_file_are_the_tests_using_its_names(shop):
    text = toolbox(shop).call("related_tests", {"target": "shop/cart.py"})

    assert "tests/test_cart.py::test_add" in text
    assert "tests/test_cart.py::TestTotal::test_total_of_an_empty_cart" in text
    assert "test_unrelated" not in text and "test_fmt" not in text
    command = (
        "python -m pytest tests/test_cart.py::test_add "
        "tests/test_cart.py::TestTotal::test_total_of_an_empty_cart shop/cart.py"
    )
    assert command in text  # the module's doctests run with --doctest-modules


def test_related_tests_of_a_symbol(shop):
    tools = toolbox(shop)

    function = tools.call("related_tests", {"target": "total"})
    method = tools.call("related_tests", {"target": "Cart.add"})

    assert "TestTotal::test_total_of_an_empty_cart" in function and "::test_add" not in function
    assert "tests/test_cart.py::test_add" in method and "TestTotal" not in method


def test_related_tests_says_when_no_test_uses_a_symbol(shop):
    text = toolbox(shop).call("related_tests", {"target": "nothing_uses_this"})

    assert "No test" in text and "python -m pytest" in text


def test_an_untested_symbol_points_to_its_modules_tests(shop):
    text = toolbox(shop).call("related_tests", {"target": "describe"})

    assert "No test uses `describe`" in text
    assert "shop/report.py:1-3" in text and 'related_tests("shop/report.py")' in text


@pytest.mark.parametrize("target", ["../outside.py", "shop/missing.py", " "])
def test_related_tests_refuses_missing_or_outside_paths(shop, target):
    with pytest.raises(ToolError):
        toolbox(shop).call("related_tests", {"target": target})


# --- get_conventions ------------------------------------------------------------------------


def test_conventions_come_from_the_repositorys_files_with_citations(shop):
    text = toolbox(shop).call("get_conventions", {})

    assert 'requires-python = ">=3.9"' in text and "pyproject.toml:3" in text
    assert "3.9, 3.12" in text  # classifiers
    assert "[tool.pytest.ini_options]" in text and "--doctest-modules" in text
    assert "python -m pytest" in text
    assert "Makefile:1-2  test: python -m pytest" in text
    assert "Makefile:7-9  docs (after clean): sphinx-build docs docs/_build" in text  # no echo
    assert "tests/: 2" in text  # where the test files are
    assert "line-length = 88" in text
    assert "CHANGELOG.md" in text and "## 1.1.1" in text
    assert "docs/: 1 file (.rst 1)" in text

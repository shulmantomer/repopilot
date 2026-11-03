"""mypy-style data-driven test cases: ``[case name]`` sections in ``*.test`` files (kit-v1.1)."""

from pathlib import Path

import pytest

from gitfixture import FixtureRepo
from repopilot import symbols
from repopilot.cases import case_chunks, data_files, parse_cases, suites
from repopilot.index.files import classify
from repopilot.index.store import build_index
from repopilot.related import related_tests

CHECK_TEST = """\
-- Methods
-- -------

[case testMethodCall]
class A:
    def foo(self, x: 'A') -> None: pass
A().foo(1)  # E: Argument 1 to "foo" of "A" has incompatible type "int"; expected "A"

[case testOverloadedMethod]
from typing import overload
A().bar()  # E: "A" has no attribute "bar"


[case testMethodCallWithSubtype]
class A: pass
"""

SUITES = """\
from mypy.test.data import DataSuite
from mypy.test.helpers import find_test_files

typecheck_files = find_test_files(pattern="check-*.test")


class TypeCheckSuite(DataSuite):
    files = typecheck_files


class ParserSuite(DataSuite):
    files = find_test_files(pattern="parse*.test", exclude=["parse-errors.test"])


class ParseErrorSuite(DataSuite):
    files = ["parse-errors.test"]


diff_files = ["diff.test"]


class DiffSuite(DataSuite):
    files = diff_files
"""


@pytest.fixture(scope="module")
def checker(tmp_path_factory) -> Path:
    repo = FixtureRepo(tmp_path_factory.mktemp("checker") / "checker")
    repo.write("checker/__init__.py", "")
    repo.write("checker/core.py", "def is_subtype(left, right):\n    return left is right\n")
    repo.write("checker/test/__init__.py", "")
    repo.write("checker/test/testcheck.py", SUITES)
    repo.write(
        "checker/test/testunit.py",
        "from checker.core import is_subtype\n\n\ndef test_same():\n    assert is_subtype(1, 1)\n",
    )
    repo.write("test-data/unit/check-classes.test", CHECK_TEST)
    repo.write("test-data/unit/parse.test", "[case testParseIs_subtype]\nx = 1\n")
    repo.write("test-data/unit/parse-errors.test", "[case testParseError]\n1 +\n")
    repo.write("test-data/unit/diff.test", "[case testDiffMethodCall]\nx = 1\n")
    repo.write("test-data/unit/fixtures/notes.test", "no cases here\n")
    repo.commit("Add the checker")
    return repo.path


@pytest.fixture(autouse=True)
def fresh_caches():
    symbols.clear_caches()
    yield
    symbols.clear_caches()


def test_case_files_are_tests_only_under_a_test_data_folder():
    assert classify("test-data/unit/check-classes.test") == "test"
    assert classify("mypyc/test-data/run.test") == "test"
    assert classify("tests/testdata/sample.test") == "test"
    assert classify("pkg/notes.test") is None


def test_cases_have_exact_line_ranges():
    cases = parse_cases(CHECK_TEST)

    assert [(c.name, c.start, c.end) for c in cases] == [
        ("testMethodCall", 4, 7),
        ("testOverloadedMethod", 9, 11),
        ("testMethodCallWithSubtype", 14, 15),
    ]


def test_each_case_is_one_test_chunk():
    chunks = [c for c in case_chunks("test-data/unit/check-classes.test", CHECK_TEST) if c.symbol]

    assert [(c.symbol, c.citation, c.kind) for c in chunks] == [
        ("testMethodCall", "test-data/unit/check-classes.test:4-7", "test"),
        ("testOverloadedMethod", "test-data/unit/check-classes.test:9-11", "test"),
        ("testMethodCallWithSubtype", "test-data/unit/check-classes.test:14-15", "test"),
    ]


def test_the_index_holds_case_chunks(checker):
    chunks = build_index(checker).chunks

    assert "testOverloadedMethod" in {c.symbol for c in chunks if c.kind == "test"}


def test_each_data_file_maps_to_the_suite_that_collects_it(checker):
    found = suites(checker, data_files(checker))

    assert found == {
        "test-data/unit/check-classes.test": ("checker/test/testcheck.py", "TypeCheckSuite"),
        "test-data/unit/parse.test": ("checker/test/testcheck.py", "ParserSuite"),
        "test-data/unit/parse-errors.test": ("checker/test/testcheck.py", "ParseErrorSuite"),
        "test-data/unit/diff.test": ("checker/test/testcheck.py", "DiffSuite"),
    }


def test_related_tests_of_a_name_lists_matching_cases_with_their_node_ids(checker):
    text = related_tests(checker, "testMethodCall")

    node = "checker/test/testcheck.py::TypeCheckSuite::check-classes.test::testMethodCall"
    assert f"- {node}  (test-data/unit/check-classes.test:4-7)" in text
    assert "testMethodCallWithSubtype" in text  # its name contains the name asked for
    assert "testDiffMethodCall" not in text
    assert f"python -m pytest {node}" in text


def test_related_tests_of_a_symbol_also_lists_the_cases_that_mention_it(checker):
    text = related_tests(checker, "is_subtype")

    assert "checker/test/testunit.py::test_same" in text  # the Python test, as before
    assert "ParserSuite::parse.test::testParseIs_subtype" not in text  # a word, not a substring


def test_related_tests_of_a_source_file_points_to_the_data_driven_cases(checker):
    text = related_tests(checker, "checker/core.py")

    assert "checker/test/testunit.py::test_same" in text
    assert "6 data-driven test cases in 4 files" in text

"""Grading data-driven hidden tests: a hidden *.test file stands for its suite's node prefix."""

from pathlib import Path

import pytest

from gitfixture import FixtureRepo
from repopilot_eval.grading import Outcomes, hidden_states, is_hidden
from repopilot_eval.validate import hidden_selectors

SUITES = '''\
from mypy.test.data import DataSuite
from mypy.test.helpers import find_test_files


class TypeCheckSuite(DataSuite):
    files = find_test_files(pattern="check-*.test")
'''


@pytest.fixture(scope="module")
def checkout(tmp_path_factory) -> Path:
    repo = FixtureRepo(tmp_path_factory.mktemp("checker") / "checker")
    repo.write("checker/__init__.py", "")
    repo.write("checker/test/__init__.py", "")
    repo.write("checker/test/testcheck.py", SUITES)
    repo.write("checker/test/test_unit.py", "def test_x():\n    pass\n")
    repo.write("test-data/unit/check-classes.test", "[case testA]\nx = 1\n")
    repo.write("test-data/unit/fixtures/list.pyi", "class list: ...\n")
    repo.commit("Add the checker")
    return repo.path


def test_without_data_files_the_hidden_files_are_unchanged(checkout):
    files = ["tests/test_a.py", "tests/testdata/sample.txt"]

    assert hidden_selectors(checkout, files) == files


def test_a_hidden_data_file_becomes_its_suites_node_prefix(checkout):
    files = [
        "checker/test/test_unit.py",
        "test-data/unit/check-classes.test",
        "test-data/unit/fixtures/list.pyi",  # a fixture, not a test: pytest never collects it
    ]

    assert hidden_selectors(checkout, files) == [
        "checker/test/test_unit.py",
        "checker/test/testcheck.py::TypeCheckSuite::check-classes.test",
    ]


def test_a_test_is_hidden_by_its_file_or_by_a_node_prefix():
    hidden = ["checker/test/test_unit.py", "checker/test/testcheck.py::TypeCheckSuite::a.test"]

    assert is_hidden("checker/test/test_unit.py::test_x", hidden)
    assert is_hidden("checker/test/testcheck.py::TypeCheckSuite::a.test::testA", hidden)
    assert not is_hidden("checker/test/testcheck.py::TypeCheckSuite::b.test::testB", hidden)
    assert not is_hidden("checker/test/testcheck.py::TypeCheckSuite::a.test2::testC", hidden)

    run = Outcomes(
        {
            "checker/test/testcheck.py::TypeCheckSuite::a.test::testA": "failed",
            "checker/test/testcheck.py::TypeCheckSuite::b.test::testB": "passed",
        },
        {},
    )
    assert hidden_states(run, hidden) == {
        "checker/test/testcheck.py::TypeCheckSuite::a.test::testA": "fail"
    }

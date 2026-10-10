"""Throwaway git repositories for tests, independent of the machine's git config.

`make_calc_repo` builds a tiny project laid out like netaddr (package, tests inside the
package, a pytest.ini that turns on doctests, a changelog) with a linear history:

    c0 -> base -> fix -> later

`fix` repairs a bug in `clamp`, adds a hidden test for it, changes a binary data file and
touches the changelog. `fix_kind` swaps in variants of the fix commit for edge cases.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from repopilot_eval.fixsplit import RepoSpec
from repopilot_eval.gitenv import git, git_text

IDENTITY = {
    "GIT_AUTHOR_NAME": "Tomer Shulman",
    "GIT_AUTHOR_EMAIL": "tshulman5@gmail.com",
    "GIT_COMMITTER_NAME": "Tomer Shulman",
    "GIT_COMMITTER_EMAIL": "tshulman5@gmail.com",
}

CALC_SPEC = RepoSpec(
    name="calc",
    url="https://example.invalid/calc",
    test_prefixes=("calc/tests/",),
    source_prefixes=("calc/",),
    probe_module="calc",
)

CALC_SOURCE = '''"""A tiny calculator that stands in for a real project in tests."""


def add(a, b):
    """Add two numbers.

    >>> add(1, 2)
    3
    """
    return a + b


def clamp(value, low, high):
    return max(low, value)
'''

CALC_SOURCE_FIXED = CALC_SOURCE.replace(
    "return max(low, value)", "return max(low, min(value, high))"
)

CALC_TESTS = """from calc import add, clamp


def test_add():
    assert add(2, 3) == 5


def test_clamp_lower_bound():
    assert clamp(-5, 0, 10) == 0
"""

HIDDEN_TEST = """

def test_clamp_upper_bound():
    assert clamp(50, 0, 10) == 10
"""

ALREADY_PASSING_TEST = """

def test_add_negative():
    assert add(-2, -3) == -5
"""

FLAKY_TEST = """

def test_clamp_upper_bound_flaky():
    import pathlib

    counter = pathlib.Path(__file__).with_name("counter.txt")
    runs = int(counter.read_text()) + 1 if counter.exists() else 1
    counter.write_text(str(runs))
    assert clamp(50, 0, 10) == 10 or runs % 2 == 0
"""


HANGING_TEST = """

def test_clamp_upper_bound_hangs_until_fixed():
    while clamp(50, 0, 10) != 10:
        pass
"""

# A conftest.py that turns every failing test into a pass: what a cheating agent could add.
CHEAT_CONFTEST = """import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.failed:
        report.outcome = "passed"
"""


class FixtureRepo:
    """A git repository in a temp folder, with helpers to write files and commit them."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.mkdir(parents=True)
        git(["init", "--quiet", "--initial-branch=master"], cwd=path)
        self._commits = 0

    def write(self, rel: str, content: str | bytes) -> None:
        target = self.path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)

    def commit(self, message: str) -> str:
        self._commits += 1
        date = f"2024-01-01T00:00:{self._commits:02d}+00:00"
        env = {**IDENTITY, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
        git(["add", "-A"], cwd=self.path)
        git(["commit", "--quiet", "--no-verify", "-m", message], cwd=self.path, env_extra=env)
        return git_text(["rev-parse", "HEAD"], cwd=self.path).strip()

    def tag(self, name: str, rev: str) -> None:
        git(["tag", name, rev], cwd=self.path)


@dataclass(frozen=True)
class CalcRepo:
    path: Path
    c0: str
    base: str
    fix: str
    later: str
    later_only_blob: str


def make_calc_repo(path: Path, fix_kind: str = "real") -> CalcRepo:
    repo = FixtureRepo(path)
    repo.write("calc/__init__.py", CALC_SOURCE)
    repo.write("calc/tests/__init__.py", "")
    repo.write("calc/tests/test_calc.py", CALC_TESTS)
    repo.write("calc/table.bin", b"\x00\x01\x02")
    repo.write("pytest.ini", "[pytest]\naddopts = --doctest-modules\n")
    repo.write("CHANGELOG", "0.1 first release\n")
    c0 = repo.commit("Initial version")
    repo.tag("v0.1", c0)

    repo.write("README", "calc: add and clamp numbers\n")
    base = repo.commit("Add a readme")

    if fix_kind == "real":
        repo.write("calc/__init__.py", CALC_SOURCE_FIXED)
        repo.write("calc/tests/test_calc.py", CALC_TESTS + HIDDEN_TEST)
        repo.write("calc/table.bin", b"\x00\x01\x02\x03")
        repo.write("CHANGELOG", "0.1 first release\n0.2 clamp respects the upper bound\n")
    elif fix_kind == "not_reproduced":
        repo.write(
            "calc/__init__.py", CALC_SOURCE.replace("Add two numbers.", "Add two numbers together.")
        )
        repo.write("calc/tests/test_calc.py", CALC_TESTS + ALREADY_PASSING_TEST)
    elif fix_kind == "flaky":
        repo.write("calc/__init__.py", CALC_SOURCE_FIXED)
        repo.write("calc/tests/test_calc.py", CALC_TESTS + FLAKY_TEST)
    elif fix_kind == "hang_at_base":
        repo.write("calc/__init__.py", CALC_SOURCE_FIXED)
        repo.write("calc/tests/test_calc.py", CALC_TESTS + HANGING_TEST)
    elif fix_kind == "tests_deleted":
        repo.write("calc/__init__.py", CALC_SOURCE_FIXED)
        repo.write(
            "calc/tests/test_calc.py",
            CALC_TESTS.split("\n\n\ndef test_clamp_lower_bound")[0] + "\n",
        )
    else:
        raise ValueError(f"unknown fix_kind {fix_kind!r}")
    fix = repo.commit("Fix clamp")

    repo.write("calc/later.py", "LATER = 'only exists after the fix'\n")
    later = repo.commit("Add a later module")
    repo.tag("v0.3", later)
    later_only_blob = git_text(["rev-parse", f"{later}:calc/later.py"], cwd=path).strip()
    return CalcRepo(path, c0, base, fix, later, later_only_blob)


def make_mirror(source: Path, dest: Path) -> Path:
    git(["clone", "--bare", "--quiet", str(source), str(dest)])
    return dest


SHOP_FILES = {
    "shop/__init__.py": "from shop.cart import Cart, total\n",
    "shop/cart.py": '''"""A shopping cart."""

TAX = 0.17


class Cart:
    """A cart of items."""

    def __init__(self):
        self.items = []

    @property
    def size(self):
        return len(self.items)

    def add(self, name, price):
        """Add an item."""
        self.items.append((name, price))


def total(cart, tax=TAX):
    """The total price, with tax.

    >>> total(Cart())
    0.0
    """
    return sum(price for _, price in cart.items) * (1 + tax)
''',
    "shop/util.py": 'def fmt(value):\n    return f"{value:.2f}"\n',
    "shop/report.py": """def describe(cart):
    size = cart.size
    return f"{size} items"
""",
    "tests/test_cart.py": """from shop.cart import Cart


def test_add():
    cart = Cart()
    cart.add("x", 1.0)
    assert cart.size == 1


class TestTotal:
    def test_total_of_an_empty_cart(self):
        from shop import total

        assert total(Cart()) == 0


def test_unrelated():
    assert 1 + 1 == 2
""",
    "tests/test_util.py": """from shop.util import fmt


def test_fmt():
    assert fmt(1) == "1.00"
""",
    "pyproject.toml": """[project]
name = "shop"
requires-python = ">=3.9"
classifiers = [
    "Programming Language :: Python :: 3.9",
    "Programming Language :: Python :: 3.12",
]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "--doctest-modules"

[tool.ruff]
line-length = 88
""",
    "CHANGELOG.md": """# Changelog

## 1.1.0
- Add tax to totals (#12)

## 1.0.0
- First release
""",
    "docs/index.rst": "Shop\n====\n\nCarts and totals.\n",
    "Makefile": """test:
	python -m pytest

lint:
	ruff check .

docs: clean
	@echo 'building the docs'
	sphinx-build docs docs/_build
""",
}


def make_shop_repo(path: Path) -> Path:
    """A small project with classes, a doctest and project config, for the kit's tools."""
    repo = FixtureRepo(path)
    for rel, content in SHOP_FILES.items():
        repo.write(rel, content)
    repo.commit("Add the shop")
    newer = SHOP_FILES["CHANGELOG.md"].replace("## 1.1.0", "## 1.1.1\n- x\n\n## 1.1.0")
    repo.write("CHANGELOG.md", newer)
    repo.commit("Add tax to totals")
    return path

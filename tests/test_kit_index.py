import json
import os

import pytest

from gitfixture import make_shop_repo
from repopilot.index.chunks import Chunk
from repopilot.index.code import python_chunks
from repopilot.index.docs import config_chunks, doc_chunks
from repopilot.index.files import classify, inside, select_files
from repopilot.index.history import commit_chunks
from repopilot.index.store import build_index, load_index, save_index
from repopilot_eval.gitenv import git

SOURCE = '''"""Module docstring."""

import os

CONSTANT = 1


@decorator
def top(a, b=2):
    """Top-level function."""
    def inner():
        return a
    return inner()


class Shape:
    """A shape."""

    sides = 0

    def __init__(self, n):
        self.n = n

    @property
    def area(self):
        return 0


async def fetch():
    return 1
'''


def spans(chunks: list[Chunk]) -> list[tuple[str, int, int]]:
    return [(c.symbol, c.start, c.end) for c in chunks]


def test_python_chunks_have_exact_line_ranges_including_decorators():
    chunks = python_chunks("pkg/shapes.py", SOURCE, kind="code")

    assert spans(chunks) == [
        ("<module>", 1, 5),
        ("top", 8, 13),  # the nested function stays inside its parent
        ("Shape", 16, 19),  # the class header, up to its first method
        ("Shape.__init__", 21, 22),
        ("Shape.area", 24, 26),
        ("fetch", 29, 30),
    ]
    top = chunks[1]
    assert (top.kind, top.path, top.doc) == ("code", "pkg/shapes.py", "Top-level function.")
    assert top.citation == "pkg/shapes.py:8-13"
    assert "def top(a, b=2):" in top.text and "pkg/shapes.py" in top.text


def test_a_file_that_does_not_parse_falls_back_to_line_windows():
    source = "def broken(:\n" + "x = 1\n" * 130

    chunks = python_chunks("pkg/broken.py", source, kind="code", window=60)

    assert [(c.start, c.end) for c in chunks] == [(1, 60), (61, 120), (121, 131)]


def test_rst_and_markdown_split_by_heading():
    rst = (
        "=====\nTitle\n=====\n\nIntro text.\n\n"
        "Section A\n---------\n\nAlpha text.\n\n"
        "Section B\n---------\n\nBeta text.\n"
    )
    md = "Preamble.\n\n# One\n\nFirst.\n\n## Two\n\nSecond.\n"

    assert spans(doc_chunks("docs/a.rst", rst)) == [
        ("Title", 1, 5),
        ("Section A", 7, 10),
        ("Section B", 12, 15),
    ]
    assert spans(doc_chunks("README.md", md)) == [("", 1, 1), ("One", 3, 5), ("Two", 7, 9)]


def test_config_files_split_by_section_or_make_target():
    toml = '[project]\nname = "x"\n\n[tool.ruff]\nline-length = 100\n'
    makefile = "test:\n\tpytest\n\nlint:\n\truff check\n"

    assert spans(config_chunks("pyproject.toml", toml)) == [
        ("[project]", 1, 2),
        ("[tool.ruff]", 4, 5),
    ]
    assert spans(config_chunks("Makefile", makefile)) == [("test:", 1, 2), ("lint:", 4, 5)]
    assert spans(config_chunks("pytest.ini", "[pytest]\naddopts = -q\n")) == [("[pytest]", 1, 2)]


def test_classify_picks_a_kind_or_skips_the_file():
    assert classify("pkg/core.py") == "code"
    assert classify("pkg/tests/test_core.py") == "test"
    assert classify("tests/conftest.py") == "test"
    assert classify("docs/source/intro.rst") == "doc"
    assert classify("CHANGELOG.rst") == "doc"
    assert classify("pyproject.toml") == "config"
    assert classify("Makefile") == "config"
    assert classify("requirements-dev.txt") == "config"
    assert classify(".github/workflows/ci.yml") == "config"
    assert classify("pkg/data/registry.xml") is None
    assert classify("pkg/data/oui.txt") is None


def test_select_files_skips_large_and_binary_files(calc):
    files = dict(select_files(calc.path, max_bytes=256 * 1024))

    assert files["calc/__init__.py"] == "code"
    assert files["calc/tests/test_calc.py"] == "test"
    assert files["pytest.ini"] == "config"
    assert "calc/table.bin" not in files  # binary


def test_select_files_can_include_new_files_that_git_doesnt_ignore(tmp_path):
    repo = make_shop_repo(tmp_path / "shop")
    (repo / "shop" / "new.py").write_text("x = 1\n")
    (repo / ".gitignore").write_text("ignored.py\n")
    (repo / "ignored.py").write_text("y = 2\n")

    tracked = dict(select_files(repo))
    live = dict(select_files(repo, untracked=True))

    assert "shop/new.py" not in tracked and live["shop/new.py"] == "code"
    assert "ignored.py" not in live


def test_inside_confines_paths_to_the_repository(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text("x = 1\n")

    assert inside(repo, "pkg/a.py") == (repo / "pkg" / "a.py").resolve()
    assert inside(repo, "../repo/pkg/a.py") is not None  # resolves back inside
    assert inside(repo, "../secret.py") is None
    assert inside(repo, str(tmp_path / "secret.py")) is None  # absolute, outside


def test_select_files_never_follows_a_link_out_of_the_repository(tmp_path):
    repo = make_shop_repo(tmp_path / "shop")
    outside = tmp_path / "secret.py"
    outside.write_text("TOKEN = 'outside the repository'\n")
    try:
        os.symlink(outside, repo / "shop" / "escape.py")
    except OSError as exc:  # Windows without Developer Mode can't create symlinks
        pytest.skip(f"symlinks unavailable: {exc}")

    assert "shop/escape.py" not in dict(select_files(repo, untracked=True))


def test_history_contains_only_commits_reachable_from_head(calc, tmp_path):
    # A full clone has every commit; checked out at the base, the index must still stop there.
    clone = tmp_path / "clone"
    git(["clone", "--quiet", str(calc.path), str(clone)])
    git(["checkout", "--quiet", "--detach", calc.base], cwd=clone)

    chunks = commit_chunks(clone)

    assert [c.symbol for c in chunks] == [calc.base, calc.c0]
    assert chunks[0].kind == "commit" and chunks[0].citation == f"commit {calc.base[:10]}"
    assert "Add a readme" in chunks[0].text and "README" in chunks[0].text
    assert "tshulman5" not in json.dumps([c.text for c in chunks])  # no author emails


def test_an_index_round_trips_through_its_files(calc, tmp_path):
    clone = tmp_path / "clone"
    git(["clone", "--quiet", str(calc.path), str(clone)])

    index = build_index(clone)
    save_index(index, tmp_path / "index")
    loaded = load_index(tmp_path / "index")

    assert loaded.head == index.head == calc.later
    assert loaded.chunks == index.chunks
    kinds = {c.kind for c in loaded.chunks}
    assert kinds == {"code", "test", "doc", "config", "commit"}  # README, CHANGELOG are docs
    assert loaded.counts()["commit"] == 4

import pytest

from gitfixture import IDENTITY
from repopilot_eval.checkout import make_isolated_checkout
from repopilot_eval.fixsplit import split_fix
from repopilot_eval.gitenv import git
from repopilot_eval.patching import (
    PatchError,
    apply_patch,
    capture_diff,
    discard_changes_under,
    new_file_patch,
    patch_paths,
    patches_cleanly,
    reset_to_base,
)


@pytest.fixture
def checkout(calc, mirror, tmp_path):
    return make_isolated_checkout(mirror, calc.base, tmp_path / "co")


def test_apply_patch_rejects_a_patch_that_does_not_apply(checkout):
    original = (checkout / "calc" / "__init__.py").read_bytes()
    bad = (
        b"diff --git a/calc/__init__.py b/calc/__init__.py\n"
        b"--- a/calc/__init__.py\n+++ b/calc/__init__.py\n"
        b"@@ -1 +1 @@\n-no such line\n+replacement\n"
    )

    with pytest.raises(PatchError):
        apply_patch(checkout, bad)
    assert (checkout / "calc" / "__init__.py").read_bytes() == original


def test_apply_patch_with_an_empty_patch_changes_nothing(checkout):
    apply_patch(checkout, b"")
    assert git(["status", "--porcelain"], cwd=checkout) == b""


def test_new_file_patch_creates_the_file_exactly(checkout):
    content = b"import pytest\n\n\ndef helper():\n    return 1\n"
    patch = new_file_patch("pkg/conftest.py", content)

    assert patches_cleanly(checkout, patch)
    apply_patch(checkout, patch)
    assert (checkout / "pkg" / "conftest.py").read_bytes() == content
    assert not patches_cleanly(checkout, patch)  # the file now exists


def test_patch_paths_lists_every_file_a_patch_touches(calc, mirror, spec):
    split = split_fix(mirror, calc.fix, spec)
    assert patch_paths(split.gold_patch) == ["calc/__init__.py", "calc/table.bin"]
    assert patch_paths(b"") == []


def test_reset_to_base_restores_modified_files_and_removes_new_ones(calc, checkout):
    tests = checkout / "calc" / "tests" / "test_calc.py"
    original = tests.read_bytes()
    tests.write_bytes(original + b"\ndef test_rigged():\n    assert True\n")
    (checkout / "calc" / "tests" / "test_new.py").write_text(
        "def test_x():\n    pass\n", encoding="utf-8"
    )

    changed = reset_to_base(
        checkout,
        calc.base,
        ["calc/tests/test_calc.py", "calc/tests/test_new.py", "calc/tests/never_existed.py"],
    )

    assert changed == ["calc/tests/test_calc.py", "calc/tests/test_new.py"]
    assert tests.read_bytes() == original
    assert not (checkout / "calc" / "tests" / "test_new.py").exists()


def test_discard_changes_under_restores_tracked_and_removes_untracked_files(calc, checkout):
    tests = checkout / "calc" / "tests" / "test_calc.py"
    original = tests.read_bytes()
    tests.write_bytes(b"# gutted by the agent\n")
    (checkout / "calc" / "tests" / "test_agent.py").write_text("X = 1\n", encoding="utf-8")
    (checkout / "calc" / "tests" / "sub").mkdir()
    (checkout / "calc" / "tests" / "sub" / "helper.py").write_text("Y = 2\n", encoding="utf-8")
    (checkout / "calc" / "__init__.py").write_text("SOURCE EDIT\n", encoding="utf-8")

    changed = discard_changes_under(checkout, calc.base, ["calc/tests/"])

    assert changed == [
        "calc/tests/sub/helper.py",
        "calc/tests/test_agent.py",
        "calc/tests/test_calc.py",
    ]
    assert tests.read_bytes() == original
    assert not (checkout / "calc" / "tests" / "test_agent.py").exists()
    assert not (checkout / "calc" / "tests" / "sub").exists()
    assert (checkout / "calc" / "__init__.py").read_text(encoding="utf-8") == "SOURCE EDIT\n"


def test_discard_changes_under_does_nothing_without_prefixes(checkout):
    (checkout / "calc" / "tests" / "test_agent.py").write_text("X = 1\n", encoding="utf-8")
    assert discard_changes_under(checkout, "HEAD", []) == []
    assert (checkout / "calc" / "tests" / "test_agent.py").exists()


def test_capture_diff_includes_new_and_committed_changes_and_keeps_the_index(
    calc, mirror, checkout, tmp_path
):
    (checkout / "calc" / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    git(["commit", "--quiet", "-am", "agent commit"], cwd=checkout, env_extra=IDENTITY)
    (checkout / "calc" / "extra.py").write_text("EXTRA = 2\n", encoding="utf-8")
    index_before = (checkout / ".git" / "index").read_bytes()

    patch = capture_diff(checkout, calc.base)

    assert patch_paths(patch) == ["calc/__init__.py", "calc/extra.py"]
    assert (checkout / ".git" / "index").read_bytes() == index_before
    fresh = make_isolated_checkout(mirror, calc.base, tmp_path / "fresh")
    apply_patch(fresh, patch)
    assert (fresh / "calc" / "extra.py").read_text(encoding="utf-8") == "EXTRA = 2\n"
    assert (fresh / "calc" / "__init__.py").read_text(encoding="utf-8") == "VALUE = 1\n"


def test_capture_diff_can_leave_out_the_root_coverage_file_only(calc, checkout):
    (checkout / ".coverage").write_bytes(b"SQLite format 3\x00")  # what pytest-cov leaves behind
    (checkout / "calc" / ".coverage").write_text("not the root one\n", encoding="utf-8")
    (checkout / "calc" / "fix.py").write_text("FIX = 1\n", encoding="utf-8")
    (checkout / ".gitignore").write_text("*.log\n", encoding="utf-8")
    (checkout / "run.log").write_text("ignored\n", encoding="utf-8")

    everything = patch_paths(capture_diff(checkout, calc.base))
    patch = capture_diff(checkout, calc.base, exclude=(".coverage",))

    assert ".coverage" in everything and "run.log" not in everything
    assert patch_paths(patch) == [".gitignore", "calc/.coverage", "calc/fix.py"]

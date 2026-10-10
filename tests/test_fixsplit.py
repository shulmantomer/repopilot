import pytest

from gitfixture import make_calc_repo
from repopilot_eval.checkout import make_isolated_checkout
from repopilot_eval.fixsplit import classify, split_fix
from repopilot_eval.gitenv import git
from repopilot_eval.patching import apply_patch


def test_classify_uses_the_repo_spec(spec):
    assert classify("calc/tests/test_calc.py", spec) == "test"
    assert classify("calc/__init__.py", spec) == "source"
    assert classify("calc/table.bin", spec) == "source"
    assert classify("CHANGELOG", spec) == "ignored"
    assert classify("docs/index.rst", spec) == "ignored"


def test_split_separates_hidden_tests_gold_and_ignored_files(calc, mirror, spec):
    split = split_fix(mirror, calc.fix, spec)

    assert split.base_sha == calc.base and split.fix_sha == calc.fix
    assert split.test_files == ["calc/tests/test_calc.py"]
    assert split.source_files == ["calc/__init__.py", "calc/table.bin"]
    assert split.ignored_files == ["CHANGELOG"]
    assert not split.deletes_only_tests
    assert split.test_patch.startswith(
        b"diff --git a/calc/tests/test_calc.py b/calc/tests/test_calc.py"
    )
    assert b"GIT binary patch" in split.gold_patch


def test_patches_round_trip_to_the_fix_tree(calc, mirror, spec, tmp_path):
    split = split_fix(mirror, calc.fix, spec)
    checkout = make_isolated_checkout(mirror, calc.base, tmp_path / "co")

    apply_patch(checkout, split.test_patch)
    apply_patch(checkout, split.gold_patch)

    for path in split.test_files + split.source_files:
        assert (checkout / path).read_bytes() == git(["show", f"{calc.fix}:{path}"], cwd=mirror)
    assert (checkout / "CHANGELOG").read_bytes() == git(
        ["show", f"{calc.base}:CHANGELOG"], cwd=mirror
    )


def test_split_flags_a_fix_that_only_deletes_tests(tmp_path, spec):
    repo = make_calc_repo(tmp_path / "calc", fix_kind="tests_deleted")
    assert split_fix(repo.path, repo.fix, spec).deletes_only_tests


def test_split_rejects_a_commit_without_exactly_one_parent(calc, mirror, spec):
    with pytest.raises(ValueError, match="parent"):
        split_fix(mirror, calc.c0, spec)

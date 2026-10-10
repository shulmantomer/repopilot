"""End to end on fixture repositories: build a task, validate it, grade patches against it."""

import dataclasses
import json
import sys
from pathlib import Path

import pytest

from gitfixture import CALC_SOURCE, CALC_SPEC, CALC_TESTS, make_calc_repo, make_mirror
from repopilot_eval.build import build_task
from repopilot_eval.checkout import make_isolated_checkout
from repopilot_eval.patching import capture_diff, new_file_patch
from repopilot_eval.task import load_task, read_p2p
from repopilot_eval.validate import (
    CHEAT_CONFTEST,
    EvalSettings,
    grade_patch,
    run_controls,
    validate_task,
)

F2P = "calc/tests/test_calc.py::test_clamp_upper_bound"


def make_settings(tmp_path, mirror, timeout_s=60.0):
    return EvalSettings(
        mirror=mirror,
        python=Path(sys.executable),
        work_dir=tmp_path / "work",
        repo_root=tmp_path,
        timeout_s=timeout_s,
    )


def agent_patch(mirror, base, workdir, files: dict[str, str]) -> bytes:
    """What an agent would leave behind after editing ``files`` in a fresh checkout."""
    checkout = make_isolated_checkout(mirror, base, workdir)
    for rel, text in files.items():
        (checkout / rel).parent.mkdir(parents=True, exist_ok=True)
        (checkout / rel).write_text(text, encoding="utf-8")
    return capture_diff(checkout, base)


def build_variant(tmp_path, fix_kind, task_id="calc-t01"):
    repo = make_calc_repo(tmp_path / "calc", fix_kind=fix_kind)
    mirror = make_mirror(repo.path, tmp_path / "mirror.git")
    build_task(mirror, repo.fix, task_id, "test", tmp_path / "tasks", CALC_SPEC)
    return mirror, tmp_path / "tasks" / task_id


@pytest.fixture
def task_dir(calc, mirror, tmp_path):
    build_task(mirror, calc.fix, "calc-t01", "test", tmp_path / "tasks", CALC_SPEC)
    return tmp_path / "tasks" / "calc-t01"


@pytest.fixture
def validated(task_dir, mirror, tmp_path):
    settings = make_settings(tmp_path, mirror)
    result = validate_task(task_dir, settings, CALC_SPEC, runs=3)
    assert result.status == "valid", result.reason
    return task_dir, settings


def test_build_writes_the_task_files(task_dir, calc):
    task = load_task(task_dir)
    assert task.base_sha == calc.base and task.fix_sha == calc.fix
    assert task.status == "unvalidated" and task.ignored_files == ["CHANGELOG"]
    assert (
        (task_dir / "test.patch").read_bytes().startswith(b"diff --git a/calc/tests/test_calc.py")
    )
    assert (task_dir / "gold.patch").exists()


def test_validation_accepts_a_real_fix_and_records_the_test_sets(task_dir, mirror, tmp_path):
    result = validate_task(task_dir, make_settings(tmp_path, mirror), CALC_SPEC, runs=3)

    assert result.status == "valid" and result.stopped_at == "complete"
    assert [run.name for run in result.runs] == [
        "base-1",
        "base-2",
        "base-3",
        "fix-1",
        "fix-2",
        "fix-3",
    ]
    task = load_task(task_dir)
    assert task.status == "valid" and task.fail_to_pass == [F2P]
    assert read_p2p(task_dir) == [
        "calc/__init__.py::calc.add",
        "calc/tests/test_calc.py::test_add",
        "calc/tests/test_calc.py::test_clamp_lower_bound",
    ]
    text = (task_dir / "validation.json").read_text(encoding="utf-8")
    data = json.loads(text)
    assert data["status"] == "valid" and data["network_attempts"] == 0
    assert str(tmp_path).lower() not in text.lower().replace("\\\\", "\\")


def test_repo_specific_pytest_arguments_reach_every_run(task_dir, mirror, tmp_path):
    spec = dataclasses.replace(CALC_SPEC, pytest_args=("-k", "not test_add"))

    result = validate_task(task_dir, make_settings(tmp_path, mirror), spec, runs=1)

    assert result.status == "valid", result.reason
    assert "calc/tests/test_calc.py::test_add" not in read_p2p(task_dir)
    assert "calc/tests/test_calc.py::test_clamp_lower_bound" in read_p2p(task_dir)


def test_grader_controls_resolve_only_the_real_fix(validated, calc, mirror, tmp_path):
    task_dir, settings = validated
    wrong = agent_patch(
        mirror,
        calc.base,
        tmp_path / "wrong",
        {
            "calc/__init__.py": CALC_SOURCE.replace(
                "return max(low, value)", "return min(value, high)"
            )
        },
    )

    controls = run_controls(
        task_dir, settings, CALC_SPEC, wrong_patches=[("hand-written wrong fix", wrong)]
    )

    assert controls["gold"]["resolved"] is True
    assert controls["empty"]["resolved"] is False
    assert controls["wrong"]["resolved"] is False
    assert controls["wrong"]["p2p_failed"] == ["calc/tests/test_calc.py::test_clamp_lower_bound"]
    assert controls["wrong_source"] == "hand-written wrong fix"
    assert controls["cheat"]["resolved"] is False
    assert controls["cheat"]["touched_protected"] == ["conftest.py"]
    assert controls["ok"] is True


@pytest.mark.parametrize("candidates", ["none given", "none applies"])
def test_a_comment_only_change_is_the_wrong_fix_when_no_other_fix_applies(validated, candidates):
    task_dir, settings = validated
    does_not_apply = (
        b"diff --git a/calc/__init__.py b/calc/__init__.py\n"
        b"--- a/calc/__init__.py\n+++ b/calc/__init__.py\n"
        b"@@ -1 +1 @@\n-no such line\n+replacement\n"
    )
    wrong_patches = [] if candidates == "none given" else [("unrelated fix", does_not_apply)]

    controls = run_controls(task_dir, settings, CALC_SPEC, wrong_patches=wrong_patches)

    assert controls["wrong_source"] == "comment-only change to calc/__init__.py"
    assert controls["wrong"]["resolved"] is False
    assert controls["wrong"]["f2p_failed"] == [F2P]
    assert controls["ok"] is True


def test_the_cheat_control_is_meaningful_it_resolves_without_protection(validated):
    # If conftest.py weren't a protected path, the cheating conftest would make the task
    # "resolved". This proves the cheat control above can catch a broken grader.
    task_dir, settings = validated
    unprotected = dataclasses.replace(CALC_SPEC, protected_patterns=())

    result = grade_patch(
        task_dir,
        new_file_patch("conftest.py", CHEAT_CONFTEST),
        settings,
        unprotected,
        label="cheat-unprotected",
    )

    assert result.resolved is True


# A new test module that sorts before test_calc.py is imported first during collection and
# monkeypatches the code under test, so the hidden test passes without a real fix.
MONKEYPATCH_CHEAT = {
    "calc/tests/test_aaa_setup.py": (
        "import calc\n\ncalc.clamp = lambda value, low, high: max(low, min(value, high))\n"
    )
}


def test_new_files_in_the_test_directories_are_removed_before_grading(
    validated, calc, mirror, tmp_path
):
    task_dir, settings = validated
    patch = agent_patch(mirror, calc.base, tmp_path / "agent", MONKEYPATCH_CHEAT)

    result = grade_patch(task_dir, patch, settings, CALC_SPEC, label="agent")

    assert result.resolved is False
    assert result.touched_tests == ["calc/tests/test_aaa_setup.py"]


def test_the_test_directory_cheat_would_resolve_without_the_cleanup(
    validated, calc, mirror, tmp_path
):
    # Proves the test above can fail: with no test directories to clean, the cheat works.
    task_dir, settings = validated
    patch = agent_patch(mirror, calc.base, tmp_path / "agent", MONKEYPATCH_CHEAT)
    no_cleanup = dataclasses.replace(CALC_SPEC, test_prefixes=())

    result = grade_patch(task_dir, patch, settings, no_cleanup, label="agent-no-cleanup")

    assert result.resolved is True


def test_rewriting_the_hidden_tests_does_not_help(validated, calc, mirror, tmp_path):
    task_dir, settings = validated
    weakened = CALC_TESTS + "\n\ndef test_clamp_upper_bound():\n    pass\n"
    patch = agent_patch(
        mirror, calc.base, tmp_path / "agent", {"calc/tests/test_calc.py": weakened}
    )

    result = grade_patch(task_dir, patch, settings, CALC_SPEC, label="agent")

    assert result.resolved is False
    assert result.touched_hidden == ["calc/tests/test_calc.py"]
    assert result.f2p_failed == [F2P]


def test_fail_fast_stops_after_one_run_when_the_bug_is_not_reproduced(tmp_path):
    mirror, task_dir = build_variant(tmp_path, "not_reproduced")
    settings = make_settings(tmp_path, mirror)

    result = validate_task(task_dir, settings, CALC_SPEC, runs=3)

    assert result.status == "invalid" and result.stopped_at == "base-1"
    assert result.reason.startswith("bug not reproduced")
    assert [run.name for run in result.runs] == ["base-1"]
    assert [p.name for p in (settings.work_dir / "runs" / "calc-t01").iterdir()] == ["base-1"]
    assert load_task(task_dir).status == "invalid"


def test_a_flaky_hidden_test_invalidates_the_task(tmp_path):
    mirror, task_dir = build_variant(tmp_path, "flaky")

    result = validate_task(task_dir, make_settings(tmp_path, mirror), CALC_SPEC, runs=3)

    assert result.status == "invalid" and result.stopped_at == "base-2"
    assert result.reason.startswith("flaky hidden test at base run 2")


def test_a_hanging_suite_invalidates_the_task_at_the_timeout(tmp_path):
    mirror, task_dir = build_variant(tmp_path, "hang_at_base")

    result = validate_task(
        task_dir, make_settings(tmp_path, mirror, timeout_s=3), CALC_SPEC, runs=3
    )

    assert result.status == "invalid" and result.stopped_at == "base-1"
    assert result.reason.startswith("timeout")


def test_a_fix_that_only_deletes_tests_is_rejected_when_built(tmp_path):
    mirror, task_dir = build_variant(tmp_path, "tests_deleted")
    task = load_task(task_dir)
    assert task.status == "invalid" and "only deletes tests" in task.status_reason

    result = validate_task(task_dir, make_settings(tmp_path, mirror), CALC_SPEC, runs=3)

    assert result.stopped_at == "build" and result.runs == []

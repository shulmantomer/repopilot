import shutil
import sys
from pathlib import Path

import pytest

from repopilot_eval.build import build_task
from repopilot_eval.freeze import freeze_problems, verify_manifest, write_manifest
from repopilot_eval.repro import check_repro
from repopilot_eval.review import (
    ReviewError,
    acknowledge,
    lint_task,
    record_review,
    write_review_sheet,
)
from repopilot_eval.task import load_task, save_task
from repopilot_eval.validate import EvalSettings, validate_task

CLEAN_ISSUE = """# clamp ignores the upper bound

`clamp(value, low, high)` never caps a value at `high`.

## Reproduce
```python
from calc import clamp
print(clamp(70, 5, 20))
```

## Expected behaviour
It returns the upper bound, `20`.
"""


@pytest.fixture
def ready(calc, mirror, spec, tmp_path):
    """A validated fixture task with a clean issue whose reproduction has been checked."""
    tasks = tmp_path / "tasks"
    build_task(mirror, calc.fix, "calc-t01", "test", tasks, spec)
    settings = EvalSettings(mirror, Path(sys.executable), tmp_path / "work", tmp_path, 60.0)
    task_dir = tasks / "calc-t01"
    validate_task(task_dir, settings, spec, runs=1)
    (task_dir / "issue.md").write_text(CLEAN_ISSUE, encoding="utf-8")
    check_repro(task_dir, settings, spec)
    entries = [{"id": "calc-t01", "split": "test", "note": "fixture"}]
    return tasks, task_dir, entries, settings


def test_check_repro_links_the_issue_to_the_task(ready):
    _, task_dir, _, _ = ready
    assert load_task(task_dir).issue_file == "issue.md"


def test_a_clean_issue_has_no_blocking_findings(ready, mirror, spec):
    _, task_dir, _, _ = ready
    assert [f for f in lint_task(task_dir, mirror, spec) if f.severity != "info"] == []


def test_freeze_needs_specification_and_review_for_test_tasks(ready, mirror, spec):
    tasks, task_dir, entries, _ = ready

    problems = freeze_problems(tasks, entries, mirror, spec)
    assert problems == [
        "calc-t01: not marked as specified",
        "calc-t01: not reviewed by Tomer",
    ]

    record_review(task_dir, mirror, spec, reviewer="Tomer Shulman", on="2026-10-10", specified=True)
    assert freeze_problems(tasks, entries, mirror, spec) == []


def test_record_review_refuses_a_task_with_blocking_findings(ready, mirror, spec, calc):
    _, task_dir, _, _ = ready
    text = CLEAN_ISSUE + f"\nIntroduced in {calc.fix[:9]}.\n"
    (task_dir / "issue.md").write_text(text, encoding="utf-8")

    with pytest.raises(ReviewError, match="commit-sha"):
        record_review(
            task_dir, mirror, spec, reviewer="Tomer Shulman", on="2026-10-10", specified=True
        )


def test_record_review_refuses_an_out_of_date_reproduction(ready, mirror, spec):
    _, task_dir, _, _ = ready
    edited = CLEAN_ISSUE.replace("clamp(70, 5, 20)", "clamp(90, 5, 20)")
    (task_dir / "issue.md").write_text(edited, encoding="utf-8")

    with pytest.raises(ReviewError, match="check-repro"):
        record_review(
            task_dir, mirror, spec, reviewer="Tomer Shulman", on="2026-10-10", specified=True
        )


def test_acknowledge_accepts_only_current_warnings(ready, mirror, spec):
    _, task_dir, _, _ = ready
    with pytest.raises(ReviewError, match="not a current warning"):
        acknowledge(task_dir, mirror, spec, "solution-identifier:NOPE", "because")

    (task_dir / "issue.md").write_text(CLEAN_ISSUE + "\nSee calc/__init__.py.\n", encoding="utf-8")
    acknowledge(task_dir, mirror, spec, "file-reference:calc/__init__.py", "names the module")

    assert load_task(task_dir).acknowledged == [
        {"finding": "file-reference:calc/__init__.py", "reason": "names the module"}
    ]


def test_freeze_reports_stale_acknowledgements(ready, mirror, spec):
    tasks, task_dir, entries, _ = ready
    (task_dir / "issue.md").write_text(CLEAN_ISSUE + "\nSee calc/__init__.py.\n", encoding="utf-8")
    acknowledge(task_dir, mirror, spec, "file-reference:calc/__init__.py", "names the module")
    (task_dir / "issue.md").write_text(CLEAN_ISSUE, encoding="utf-8")

    assert "calc-t01: stale acknowledgement file-reference:calc/__init__.py" in freeze_problems(
        tasks, entries, mirror, spec
    )


def test_review_sheet_shows_issue_repro_hidden_tests_and_findings(ready, mirror, spec):
    tasks, _, entries, _ = ready

    sheet = write_review_sheet(tasks, entries, mirror, spec).read_text(encoding="utf-8")

    assert "## calc-t01" in sheet
    assert "clamp ignores the upper bound" in sheet
    assert "calc/tests/test_calc.py::test_clamp_upper_bound" in sheet
    assert "assert clamp(50, 0, 10) == 10" in sheet  # the hidden test's added line
    assert "Leak check" in sheet and "Reproduction" in sheet


def test_review_sheet_requires_review_only_for_test_tasks(ready, mirror, spec):
    tasks, task_dir, entries, _ = ready
    sheet = write_review_sheet(tasks, entries, mirror, spec).read_text(encoding="utf-8")
    assert "**waiting for Tomer's review**" in sheet

    shutil.copytree(task_dir, tasks / "calc-d01")
    task = load_task(tasks / "calc-d01")
    task.id, task.split = "calc-d01", "dev"
    save_task(task, tasks / "calc-d01")
    dev_entries = [{"id": "calc-d01", "split": "dev", "note": "fixture"}]
    sheet = write_review_sheet(tasks, dev_entries, mirror, spec).read_text(encoding="utf-8")

    assert "## calc-d01 · dev" in sheet
    assert "waiting for Tomer's review" not in sheet
    assert "dev task, review optional" in sheet


def test_manifest_detects_changed_missing_and_unlisted_files(tmp_path):
    root = tmp_path
    (root / "eval" / "tasks" / "a").mkdir(parents=True)
    (root / "eval" / "tasks" / "a" / "task.yaml").write_text("id: a\n", encoding="utf-8")
    (root / "eval" / "tasks" / "a" / "gold.patch").write_bytes(b"line\r\n")
    (root / "eval" / "candidates.yaml").write_text("tasks: []\n", encoding="utf-8")
    tasks = root / "eval" / "tasks"
    extra = [root / "eval" / "candidates.yaml"]

    digest = write_manifest(root, tasks, extra)
    assert len(digest) == 64
    assert verify_manifest(root, tasks) == []
    lines = (tasks / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines()
    assert [line.split("  ")[1] for line in lines] == [
        "eval/candidates.yaml",
        "eval/tasks/a/gold.patch",
        "eval/tasks/a/task.yaml",
    ]

    (tasks / "a" / "task.yaml").write_text("id: b\n", encoding="utf-8")
    (tasks / "a" / "gold.patch").unlink()
    (tasks / "a" / "new.txt").write_text("x\n", encoding="utf-8")

    assert verify_manifest(root, tasks) == [
        "changed: eval/tasks/a/task.yaml",
        "missing: eval/tasks/a/gold.patch",
        "not in the manifest: eval/tasks/a/new.txt",
    ]

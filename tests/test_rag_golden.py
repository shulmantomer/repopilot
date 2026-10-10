from pathlib import Path

import pytest
import yaml

from repopilot_eval.build import build_task
from repopilot_eval.leaklint import load_material
from repopilot_eval.rag import (
    Golden,
    GoldenError,
    GoldenQuestion,
    GoldenTarget,
    check_golden,
    golden_review_sheet,
    load_golden,
)

# calc/__init__.py at the fixture's `later` commit: add is lines 4-10, clamp is lines 13-14, and
# line 14 is the one the fix commit changed.
ADD = GoldenTarget(path="calc/__init__.py", lines=(4, 10), symbol="add")
CLAMP = GoldenTarget(path="calc/__init__.py", lines=(13, 14), symbol="clamp")


def write_golden(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "golden.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def golden_data(commit: str, **question) -> dict:
    entry = {
        "id": "g01",
        "category": "code",
        "question": "Which function adds two numbers?",
        "targets": [{"path": "calc/__init__.py", "lines": [4, 10], "symbol": "add"}],
    }
    entry.update(question)
    return {"version": 1, "repo": "calc", "commit": commit, "questions": [entry]}


def one_question(commit: str, *targets: GoldenTarget, text: str = "Which function adds?") -> Golden:
    return Golden("calc", commit, (GoldenQuestion("g01", "code", text, tuple(targets)),))


def test_load_golden_reads_questions_and_targets(calc, tmp_path):
    data = golden_data(calc.later)
    data["questions"][0]["targets"].append({"commit": calc.c0})

    golden = load_golden(write_golden(tmp_path, data))

    assert golden.commit == calc.later
    question = golden.questions[0]
    assert (question.id, question.category) == ("g01", "code")
    assert question.targets == (ADD, GoldenTarget(commit=calc.c0))


@pytest.mark.parametrize(
    "change, message",
    [
        ({"category": "poetry"}, "category"),
        ({"question": " "}, "question"),
        ({"targets": []}, "target"),
        ({"targets": [{"path": "calc/__init__.py"}]}, "lines"),
        ({"targets": [{"path": "calc/__init__.py", "lines": [9, 4]}]}, "lines"),
        ({"targets": [{"path": "a.py", "lines": [1, 2], "commit": "abc"}]}, "either"),
        # An unquoted comma in a YAML flow mapping silently turns the rest into a stray key.
        ({"targets": [{"path": "a.py", "lines": [1, 2], "symbol": "A", "B": None}]}, "unknown"),
    ],
)
def test_load_golden_rejects_malformed_entries(calc, tmp_path, change, message):
    with pytest.raises(GoldenError, match=message):
        load_golden(write_golden(tmp_path, golden_data(calc.later, **change)))


def test_load_golden_rejects_duplicate_ids(calc, tmp_path):
    data = golden_data(calc.later)
    data["questions"].append(dict(data["questions"][0]))

    with pytest.raises(GoldenError, match="duplicate"):
        load_golden(write_golden(tmp_path, data))


def test_a_valid_target_has_no_findings(mirror, calc):
    assert check_golden(one_question(calc.later, ADD), mirror, {"calc-t01": calc.fix}) == []


def test_missing_paths_bad_ranges_and_misplaced_symbols_are_errors(mirror, calc):
    golden = one_question(
        calc.later,
        GoldenTarget(path="calc/nope.py", lines=(1, 2)),
        GoldenTarget(path="calc/__init__.py", lines=(40, 50)),
        GoldenTarget(path="calc/__init__.py", lines=(4, 10), symbol="clamp"),
    )

    messages = [f.message for f in check_golden(golden, mirror, {}) if f.severity == "error"]

    assert len(messages) == 3
    assert "does not exist" in messages[0]
    assert "past the end" in messages[1]
    assert "clamp is not defined" in messages[2]


def test_commit_targets_must_be_ancestors_and_never_a_test_task_fix(mirror, calc):
    not_ancestor = check_golden(
        one_question(calc.base, GoldenTarget(commit=calc.later)), mirror, {}
    )
    the_fix = check_golden(
        one_question(calc.later, GoldenTarget(commit=calc.fix)), mirror, {"calc-t01": calc.fix}
    )

    assert [(f.severity, "not an ancestor" in f.message) for f in not_ancestor] == [("error", True)]
    assert [(f.severity, "calc-t01" in f.message) for f in the_fix] == [("error", True)]


def test_a_test_tasks_base_commit_is_never_a_target_either(mirror, calc):
    # Tomer's rule from the golden-set review: no overlap with test-task base commits.
    golden = one_question(calc.later, GoldenTarget(commit=calc.base))

    findings = check_golden(golden, mirror, {}, test_bases={"calc-t01": calc.base[:10]})

    assert [(f.severity, "base of test task calc-t01" in f.message) for f in findings] == [
        ("error", True)
    ]


def test_lines_a_test_task_fix_changed_are_flagged(mirror, calc):
    findings = check_golden(one_question(calc.later, CLAMP), mirror, {"calc-t01": calc.fix[:10]})

    assert [f.severity for f in findings] == ["warning"]
    assert "line 14" in findings[0].message and "calc-t01" in findings[0].message


def test_question_texts_go_through_the_leak_lint_for_every_test_task(mirror, calc, spec, tmp_path):
    task = build_task(mirror, calc.fix, "calc-t01", "test", tmp_path / "tasks", spec)
    material = load_material(task, tmp_path / "tasks" / "calc-t01", mirror, spec)
    golden = one_question(calc.later, ADD, text="Why does clamp return max(low, min(value, high))?")

    findings = check_golden(golden, mirror, {}, materials={"calc-t01": material})

    assert any(f.severity == "error" and "fix-code" in f.message for f in findings)


def test_the_review_sheet_shows_each_target_and_its_findings(mirror, calc):
    golden = one_question(calc.later, ADD, CLAMP, GoldenTarget(commit=calc.c0))
    findings = check_golden(golden, mirror, {"calc-t01": calc.fix})

    sheet = golden_review_sheet(golden, findings, mirror)

    assert "## g01" in sheet and "Which function adds?" in sheet
    assert "def add(a, b):" in sheet and "Initial version" in sheet
    assert "**warning**" in sheet and "calc-t01" in sheet

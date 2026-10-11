"""Run sets: the order draw, the manifest, and resuming after an interruption."""

import json

import pytest

from repopilot_eval.runset import (
    RunSet,
    RunSetError,
    create_runset,
    draw_order,
    load_runset,
    mark,
    next_runs,
    round_order,
    save_runset,
)

TEST_TASKS = [f"netaddr-t{n:02d}" for n in range(2, 11)]
PROTOCOL_V1_FIRSTS = [  # PROTOCOL.md section 6, drawn with seed 20261010
    "kit",
    "vanilla",
    "vanilla",
    "kit",
    "kit",
    "vanilla",
    "kit",
    "vanilla",
    "vanilla",
]


def test_the_draw_reproduces_the_pre_registered_test_order():
    order = draw_order(TEST_TASKS, 20261010)

    assert [first for _, first, _ in order] == PROTOCOL_V1_FIRSTS
    assert all({first, second} == {"kit", "vanilla"} for _, first, second in order)


def test_each_arm_goes_first_in_half_the_tasks_rounded():
    firsts = [first for _, first, _ in draw_order(["d1", "d2", "d3", "d4"], 7)]

    assert sorted(firsts) == ["kit", "kit", "vanilla", "vanilla"]


def make(tmp_path, **overrides) -> RunSet:
    fields = {
        "name": "pilot",
        "split": "dev",
        "model": "claude-haiku-5-5",
        "tasks": ["d1", "d2"],
        "seed": 3,
        "claude_code_version": "2.1.283 (Claude Code)",
        "kit_commit": "a" * 40,
    }
    return create_runset(tmp_path / "pilot" / "run-set.json", **{**fields, **overrides})


def test_a_run_set_is_created_once_and_round_trips(tmp_path):
    runset = make(tmp_path)

    loaded = load_runset(tmp_path / "pilot" / "run-set.json")

    assert loaded == runset and len(loaded.runs) == 4
    assert all(run["status"] == "pending" for run in loaded.runs.values())
    with pytest.raises(RunSetError, match="exists"):
        make(tmp_path)


def test_runs_go_in_order_and_resume_where_they_stopped(tmp_path):
    runset = make(tmp_path)
    order = [(task, arm) for task, first, second in runset.order for arm in (first, second)]

    assert next_runs(runset) == order
    mark(runset, *order[0], status="done", end_state="completed", resolved=True)
    mark(runset, *order[1], status="infra", end_state="infra", resolved=False)
    save_runset(tmp_path / "pilot" / "run-set.json", runset)

    resumed = load_runset(tmp_path / "pilot" / "run-set.json")
    assert next_runs(resumed) == order[2:]  # an infrastructure error waits for --rerun
    assert resumed.runs[f"{order[0][0]}/{order[0][1]}"]["attempts"] == 1


def test_an_infrastructure_error_gets_exactly_one_rerun(tmp_path):
    runset = make(tmp_path)
    task, arm = runset.order[0][0], runset.order[0][1]
    mark(runset, task, arm, status="infra", end_state="infra", resolved=False)

    assert next_runs(runset, rerun=(task, arm)) == [(task, arm)]
    mark(runset, task, arm, status="infra", end_state="infra", resolved=False)
    with pytest.raises(RunSetError, match="already been rerun"):
        next_runs(runset, rerun=(task, arm))


def test_only_an_infrastructure_error_can_be_rerun(tmp_path):
    runset = make(tmp_path)
    task, arm = runset.order[0][0], runset.order[0][1]
    mark(runset, task, arm, status="done", end_state="max_turns", resolved=False)

    with pytest.raises(RunSetError, match="not an infrastructure error"):
        next_runs(runset, rerun=(task, arm))


def test_round_two_reverses_round_ones_arm_order_and_round_three_repeats_it():
    one = draw_order(TEST_TASKS, 20261010)
    two, three = round_order(TEST_TASKS, 20261010, 2), round_order(TEST_TASKS, 20261010, 3)

    assert round_order(TEST_TASKS, 20261010, 1) == one
    assert two == [(task, second, first) for task, first, second in one]
    assert three == one
    # Across the two new rounds, each arm goes first once in every task.
    assert all({a[1], b[1]} == {"kit", "vanilla"} for a, b in zip(two, three, strict=True))


def test_a_run_set_records_its_round_and_old_manifests_load_as_round_one(tmp_path):
    runset = make(tmp_path, tasks=TEST_TASKS, seed=20261010, round_number=2)
    path = tmp_path / "pilot" / "run-set.json"

    assert runset.round == 2 and load_runset(path).round == 2
    assert [first for _, first, _ in runset.order] == [
        "vanilla" if first == "kit" else "kit" for first in PROTOCOL_V1_FIRSTS
    ]
    old = json.loads(path.read_text(encoding="utf-8"))
    del old["round"]  # a manifest written before rounds existed
    path.write_text(json.dumps(old), encoding="utf-8")
    assert load_runset(path).round == 1

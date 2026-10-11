"""The follow-up's analysis (eval/PROTOCOL-rounds.md, section 4): its test, and its summary."""

import json
from pathlib import Path

import pytest

from repopilot_eval import analysis, rounds
from repopilot_eval.runset import create_runset

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_the_sign_flip_test_is_exact():
    assert rounds.sign_flip_p([1] * 9) == 2 / 512  # every task points the same way
    assert rounds.sign_flip_p([3] + [0] * 8) == 1.0  # one task alone can't reach significance
    assert rounds.sign_flip_p([0] * 9) == 1.0
    assert rounds.sign_flip_p([]) == 1.0
    assert rounds.sign_flip_p([1, 1]) == 0.5
    # -0.1 - 0.2 + 0.3 + 0.6 ties with the observed 0.6 only in exact arithmetic: 10 of 16.
    assert rounds.sign_flip_p([0.1, 0.2, -0.3, 0.6]) == 0.625


def test_holm_steps_down_stays_monotone_and_caps_at_one():
    assert rounds.holm({"a": 0.01, "b": 0.04, "c": 0.03}) == pytest.approx(
        {"a": 0.03, "b": 0.06, "c": 0.06}
    )
    assert rounds.holm({"a": 0.5, "b": 0.6}) == {"a": 1.0, "b": 1.0}
    assert rounds.holm({}) == {}


TASKS = ["netaddr-a", "netaddr-b"]
# (task, arm) -> per round: (resolved, turns)
PLAN = {
    ("netaddr-a", "kit"): [(True, 10), (True, 12), (True, 14)],
    ("netaddr-a", "vanilla"): [(True, 5), (False, 6), (True, 7)],
    ("netaddr-b", "kit"): [(True, 8), (True, 8), (True, 9)],
    ("netaddr-b", "vanilla"): [(True, 8), (True, 9), (True, 9)],
}


def write_round(root: Path, number: int) -> Path:
    name = "test-haiku" if number == 1 else f"test-haiku-r{number}"
    rel = Path("eval") / "runs" / name
    create_runset(
        root / rel / "run-set.json",
        name=name,
        split="test",
        model="claude-haiku-5-5",
        tasks=TASKS,
        seed=20261010,
        claude_code_version="2.1.283 (Claude Code)",
        kit_commit="a" * 40,
        round_number=number,
    )
    for (task, arm), per_round in PLAN.items():
        resolved, turns = per_round[number - 1]
        attempt = root / rel / task / arm / "attempt-1"
        attempt.mkdir(parents=True)
        # Round 2's unresolved vanilla run passed the grader and failed the audit.
        audit_failure = (task, arm, number) == ("netaddr-a", "vanilla", 2)
        run = {
            "resolved": resolved,
            "grade_resolved": resolved or audit_failure,
            "audit_ok": not audit_failure,
        }
        (attempt / "run.json").write_text(json.dumps(run), encoding="utf-8")
        kit = {"mcp_calls": {"find_symbol": 1}, "skills": {"repopilot:fix-issue": 1}}
        metrics = {
            "end_state": "completed",
            "turns": turns,
            "api_requests": turns + 1,
            "tokens": {"input": 1000 * turns, "output": 10},
            "cost_usd": turns / 1000,
            "claude_code_estimate_usd": turns / 100,
            "wall_time_s": 2.0 * turns,
            "files_read_before_first_edit": 2,
            "first_edit_in_fix_files": arm == "kit" or task == "netaddr-b",
            "tool_calls": {"Read": 2, "Edit": 1},
            "kit": kit if arm == "kit" else {},
        }
        (attempt / "metrics.json").write_text(json.dumps(metrics), encoding="utf-8")
    return rel


@pytest.fixture
def three_rounds(tmp_path) -> tuple[Path, dict]:
    return tmp_path, {n: write_round(tmp_path, n) for n in (1, 2, 3)}


def test_h1_counts_each_task_out_of_its_rounds(three_rounds):
    root, dirs = three_rounds
    h1 = rounds.rounds_summary(root, dirs)["h1"]

    assert h1["per_task"] == {
        "netaddr-a": {"kit": 3, "vanilla": 2},
        "netaddr-b": {"kit": 3, "vanilla": 3},
    }
    assert h1["totals"] == {"kit": 6, "vanilla": 5} and h1["out_of"] == 6
    assert h1["differences"] == {"netaddr-a": 1, "netaddr-b": 0}
    assert h1["kit_higher"] == 1 and h1["p"] == 1.0


def test_h2_compares_per_task_medians_and_adjusts_the_five_tests(three_rounds):
    root, dirs = three_rounds
    summary = rounds.rounds_summary(root, dirs)
    turns = summary["h2"]["turns"]

    assert turns["medians"]["netaddr-a"] == {"kit": 12, "vanilla": 6}
    assert turns["differences"] == {"netaddr-a": 6, "netaddr-b": -1}
    assert turns["median_difference"] == 2.5
    assert (turns["kit_higher"], turns["kit_lower"], turns["tasks"]) == (1, 1, 2)
    assert turns["p"] == 1.0 and turns["p_holm"] == 1.0  # |6 ± 1| >= 5 in all 4 assignments
    tested = {name for name, metric in summary["h2"].items() if "p_holm" in metric}
    assert tested == {*rounds.H2_METRICS, rounds.FIRST_EDIT}
    assert "p" not in summary["h2"]["wall_time_s"]  # descriptive only
    assert summary["h2"][rounds.FIRST_EDIT]["per_task"]["netaddr-a"] == {"kit": 3, "vanilla": 0}


def test_cost_and_tokens_are_also_compared_where_both_arms_resolved(three_rounds):
    root, dirs = three_rounds
    both = rounds.rounds_summary(root, dirs)["both_resolved"]["cost_usd"]

    # netaddr-a: rounds 1 and 3 only, so medians 0.012 and 0.006.
    assert both["differences"] == {"netaddr-a": 0.006, "netaddr-b": -0.001}


def test_variation_shows_what_single_runs_would_have_said(three_rounds):
    root, dirs = three_rounds
    variation = rounds.rounds_summary(root, dirs)["variation"]

    assert variation["outcomes_varied"] == ["netaddr-a/vanilla"]
    assert variation["resolved_per_round"] == {
        "1": {"kit": 2, "vanilla": 2},
        "2": {"kit": 2, "vanilla": 1},
        "3": {"kit": 2, "vanilla": 2},
    }
    # (14 - 10) / 12 and (9 - 8) / 8, then their median.
    assert variation["relative_range"]["turns"]["kit"] == pytest.approx(0.229167)
    assert variation["single_runs"]["turns"] == {"kit_higher": 3, "kit_lower": 1, "pairs": 6}


def test_the_new_rounds_are_also_reported_alone(three_rounds):
    root, dirs = three_rounds
    summary = rounds.rounds_summary(root, dirs)

    alone = summary["new_rounds_only"]
    assert alone["rounds"] == [2, 3] and alone["h1"]["totals"] == {"kit": 4, "vanilla": 3}
    assert summary["runs"] == 12 and summary["runs_per_arm"] == 3
    assert summary["totals"]["cost_usd"]["new_rounds"] == pytest.approx(
        (12 + 14 + 6 + 7 + 8 + 9 + 9 + 9) / 1000
    )
    assert summary["kit_usage"]["runs"] == 6 and summary["kit_usage"]["runs_using_the_kit"] == 6


def test_post_hoc_the_grader_alone_shows_what_the_audit_changed(three_rounds):
    root, dirs = three_rounds
    summary = rounds.rounds_summary(root, dirs)

    assert summary["audit_failures"] == [{"task": "netaddr-a", "arm": "vanilla", "round": 2}]
    assert summary["h1"]["totals"] == {"kit": 6, "vanilla": 5}  # the pre-registered rule
    grader = summary["post_hoc"]["grader_only"]
    assert grader["totals"] == {"kit": 6, "vanilla": 6} and grader["p"] == 1.0
    assert summary["audits"] == {"runs": 12, "clean": 11}


def test_a_round_with_a_missing_run_is_refused(three_rounds):
    root, dirs = three_rounds
    for path in (root / dirs[3] / "netaddr-b" / "vanilla").rglob("*"):
        if path.is_file():
            path.unlink()
    (root / dirs[3] / "netaddr-b" / "vanilla" / "attempt-1").rmdir()

    with pytest.raises(ValueError, match="round 3 .* missing netaddr-b/vanilla"):
        rounds.rounds_summary(root, dirs)


def test_the_rounds_are_found_from_the_follow_up(three_rounds):
    root, dirs = three_rounds
    assert rounds.round_dirs(root) == {1: dirs[1]}  # no follow-up there: round 1 only

    follow = root / "eval" / "PROTOCOL-rounds.md"
    follow.write_text(
        "- **Status: in force from 2026-10-11.**\n"
        "- **The new rounds:** round 2 as `test-haiku-r2`, then round 3 as `test-haiku-r3`.\n",
        encoding="utf-8",
    )
    assert rounds.round_dirs(root) == dirs


def test_round_one_alone_restates_the_test_run_set():
    summary = rounds.rounds_summary(REPO_ROOT, {1: Path("eval/runs/test-haiku")})
    test = analysis.bugfix_summary(REPO_ROOT, Path("eval/runs/test-haiku"))

    assert summary["h1"]["totals"] == test["resolved"]
    assert summary["medians"] == test["medians"]
    assert summary["kit_usage"] == test["kit_usage"] and summary["tool_calls"] == test["tool_calls"]
    assert summary["totals"]["cost_usd"]["all"] == test["totals"]["cost_usd"]["all"]
    assert summary["h2"]["turns"]["kit_higher"] == test["kit_higher"]["turns"]
    assert summary["new_rounds_only"] is None

"""The run-set report (PROTOCOL section 8): per-task rows, counts, pairs, medians, kit usage."""

import json

import pytest

from repopilot_eval.report import build_report, latest_attempts, paired, render_report
from repopilot_eval.runset import create_runset, mark, save_runset


def write_run(out, task, arm, attempt, *, resolved, end_state="completed", cost=0.01, kit=None):
    saved = out / task / arm / f"attempt-{attempt}"
    saved.mkdir(parents=True)
    metrics = {
        "end_state": end_state,
        "turns": 10,
        "api_requests": 12,
        "tokens": {
            "input": 100,
            "output": 2000,
            "cache_read": 50_000,
            "cache_write_5m": 0,
            "cache_write_1h": 8000,
        },
        "cost_usd": cost,
        "inexact_output_requests": 0,
        "wall_time_s": 120.0,
        "files_read_before_first_edit": 3,
        "first_edit_in_fix_files": True,
        "tool_calls": {"Read": 4},
        "kit": kit
        or {"mcp_calls": {}, "skills": {}, "reviewer_calls": 0, "session_context": False},
    }
    record = {"resolved": resolved, "audit_ok": True, "grade_resolved": resolved}
    for name, data in (("metrics.json", metrics), ("run.json", record)):
        (saved / name).write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def runset_dir(tmp_path):
    path = tmp_path / "pilot" / "run-set.json"
    runset = create_runset(
        path,
        name="pilot",
        split="dev",
        model="claude-haiku-5-5",
        tasks=["d1", "d2"],
        seed=5,
        claude_code_version="2.1.283 (Claude Code)",
        kit_commit="c" * 40,
    )
    kit_usage = {"mcp_calls": {"search": 3}, "skills": {"repopilot:fix-issue": 1}}
    write_run(path.parent, "d1", "kit", 1, resolved=True, cost=0.02, kit=kit_usage)
    write_run(path.parent, "d1", "vanilla", 1, resolved=False, end_state="max_turns")
    write_run(path.parent, "d2", "kit", 1, resolved=False, end_state="infra")
    write_run(path.parent, "d2", "kit", 2, resolved=True, cost=0.03)  # the rerun
    write_run(path.parent, "d2", "vanilla", 1, resolved=True)
    for task, arm in (("d1", "kit"), ("d1", "vanilla"), ("d2", "vanilla")):
        mark(runset, task, arm, status="done")
    mark(runset, "d2", "kit", status="infra")
    mark(runset, "d2", "kit", status="done")
    save_runset(path, runset)
    return path.parent


def test_the_latest_attempt_of_each_run_counts(runset_dir):
    attempts = latest_attempts(runset_dir)

    assert {key: run["attempt"] for key, run in attempts.items()} == {
        ("d1", "kit"): 1,
        ("d1", "vanilla"): 1,
        ("d2", "kit"): 2,
        ("d2", "vanilla"): 1,
    }


def test_the_paired_breakdown_counts_who_resolved_what():
    outcomes = {("a", "kit"): True, ("a", "vanilla"): True, ("b", "kit"): True}
    outcomes |= {("b", "vanilla"): False, ("c", "kit"): False, ("c", "vanilla"): False}

    assert paired(outcomes, ["a", "b", "c"]) == {
        "both": ["a"],
        "kit_only": ["b"],
        "vanilla_only": [],
        "neither": ["c"],
    }


def test_the_report_has_counts_pairs_medians_and_kit_usage(runset_dir):
    report = build_report(runset_dir)

    assert report["resolved"] == {"kit": 2, "vanilla": 1}
    assert report["paired"]["kit_only"] == ["d1"] and report["paired"]["both"] == ["d2"]
    assert report["medians"]["kit"]["cost_usd"] == pytest.approx(0.025)
    assert report["differences"]["cost_usd"]["median"] == pytest.approx(0.015)  # kit minus vanilla
    assert report["both_resolved"]["differences"]["cost_usd"]["per_task"] == {"d2": 0.02}
    text = render_report(report)
    assert "DEV" in text and "claude-haiku-5-5" in text
    assert "| d1 | kit | yes | completed |" in text
    assert "| d1 | vanilla | no | max_turns |" in text
    assert "search 3" in text and "repopilot:fix-issue 1" in text


def test_a_run_set_with_pending_runs_says_so(runset_dir, tmp_path):
    (runset_dir / "d2" / "vanilla").rename(tmp_path / "moved")

    report = build_report(runset_dir)

    assert report["missing"] == [["d2", "vanilla"]]
    assert "Missing runs: d2/vanilla" in render_report(report)

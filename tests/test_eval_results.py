"""Every saved run's metrics recompute from its saved files (PROTOCOL section 6, step 8)."""

import gzip
import json
import os
from pathlib import Path

import pytest

from repopilot_eval.metrics import run_metrics
from repopilot_eval.task import load_task

REPO_ROOT = Path(__file__).resolve().parents[1]
RUNS = sorted((REPO_ROOT / "eval" / "runs").glob("*/*/*/attempt-*"))


def _restore(value, root: str):
    """Put a stand-in repository root where sanitizing wrote <repo>."""
    if isinstance(value, str):
        return value.replace("<repo>", root)
    if isinstance(value, list):
        return [_restore(item, root) for item in value]
    if isinstance(value, dict):
        return {_restore(key, root): _restore(item, root) for key, item in value.items()}
    return value


def _task_dir(task: str) -> Path:
    """netaddr's tasks are in eval/tasks; eval v2's (``astroid-t04``) in eval/tasks-astroid."""
    rung = REPO_ROOT / "eval" / f"tasks-{task.split('-')[0]}"
    return rung / task if "-" in task and rung.is_dir() else REPO_ROOT / "eval" / "tasks" / task


def _lines(saved: Path, root: Path) -> list[str]:
    text = gzip.decompress((saved / "transcript.jsonl.gz").read_bytes()).decode("utf-8")
    lines = []
    for line in text.splitlines():
        try:
            lines.append(json.dumps(_restore(json.loads(line), str(root))))
        except json.JSONDecodeError:
            lines.append(line)
    return lines


@pytest.mark.skipif(not RUNS, reason="no saved runs yet")
@pytest.mark.skipif(
    os.name != "nt", reason="the runs were recorded on Windows; their paths resolve only there"
)
@pytest.mark.parametrize("saved", RUNS, ids=lambda path: "/".join(path.parts[-4:]))
def test_saved_metrics_recompute_from_the_saved_transcript(saved, tmp_path):
    runset, task, arm, attempt = saved.parts[-4:]
    root = tmp_path / "repo"
    run = json.loads((saved / "run.json").read_text(encoding="utf-8"))
    stderr = saved / "stderr.txt"

    recomputed = run_metrics(
        _lines(saved, root),
        ws=root / ".work" / "eval" / runset / task / arm / attempt / "ws",
        source_files=load_task(_task_dir(task)).source_files,
        timed_out=run["timed_out"],
        exit_code=run["exit_code"],
        duration_s=run["duration_s"],
        stderr=stderr.read_text(encoding="utf-8") if stderr.exists() else "",
    )

    assert recomputed == json.loads((saved / "metrics.json").read_text(encoding="utf-8"))


@pytest.mark.skipif(not RUNS, reason="no saved runs yet")
@pytest.mark.parametrize("saved", RUNS, ids=lambda path: "/".join(path.parts[-4:]))
def test_the_per_request_token_sums_equal_claude_codes_own_totals(saved):
    # The cross-check that exposed the stream-json output undercount (ADR-017): the runner's
    # per-request sums must equal the session's own totals. Subagents' output is inexact.
    metrics = json.loads((saved / "metrics.json").read_text(encoding="utf-8"))
    if metrics["subagent_requests"] or not metrics["claude_code_tokens"]:
        pytest.skip("subagent output is inexact, or the session reported no totals")
    tokens = metrics["tokens"]
    (claude_code,) = metrics["claude_code_tokens"].values()

    assert (tokens["input"], tokens["output"], tokens["cache_read"]) == (
        claude_code["input"],
        claude_code["output"],
        claude_code["cache_read"],
    )
    assert tokens["cache_write_5m"] + tokens["cache_write_1h"] == claude_code["cache_write"]

"""Every saved run's metrics recompute from its saved files (PROTOCOL section 6, step 8)."""

import gzip
import json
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
@pytest.mark.parametrize("saved", RUNS, ids=lambda path: "/".join(path.parts[-4:]))
def test_saved_metrics_recompute_from_the_saved_transcript(saved, tmp_path):
    runset, task, arm, attempt = saved.parts[-4:]
    root = tmp_path / "repo"
    run = json.loads((saved / "run.json").read_text(encoding="utf-8"))
    stderr = saved / "stderr.txt"

    recomputed = run_metrics(
        _lines(saved, root),
        ws=root / ".work" / "eval" / runset / task / arm / attempt / "ws",
        source_files=load_task(REPO_ROOT / "eval" / "tasks" / task).source_files,
        timed_out=run["timed_out"],
        exit_code=run["exit_code"],
        duration_s=run["duration_s"],
        stderr=stderr.read_text(encoding="utf-8") if stderr.exists() else "",
    )

    assert recomputed == json.loads((saved / "metrics.json").read_text(encoding="utf-8"))

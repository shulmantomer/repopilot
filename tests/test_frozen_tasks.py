"""Once a task set is frozen, none of its files may change without a new freeze.

netaddr's set is `eval/tasks` (tasks-v1); each eval v2 rung has its own `eval/tasks-<repo>`.
"""

from pathlib import Path

import pytest

from repopilot_eval.freeze import MANIFEST_FILE, verify_manifest

REPO_ROOT = Path(__file__).resolve().parents[1]
TASK_SETS = sorted(p for p in (REPO_ROOT / "eval").glob("tasks*") if p.is_dir())


@pytest.mark.parametrize("tasks", TASK_SETS, ids=[p.name for p in TASK_SETS])
def test_frozen_task_files_match_their_manifest(tasks):
    if not (tasks / MANIFEST_FILE).exists():
        pytest.skip(f"{tasks.name} is not frozen yet")
    assert verify_manifest(REPO_ROOT, tasks) == []

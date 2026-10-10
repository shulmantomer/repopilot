"""Once the task set is frozen (tasks-v1), none of its files may change without a new freeze."""

from pathlib import Path

import pytest

from repopilot_eval.freeze import MANIFEST_FILE, verify_manifest

REPO_ROOT = Path(__file__).resolve().parents[1]
TASKS = REPO_ROOT / "eval" / "tasks"


def test_frozen_task_files_match_their_manifest():
    if not (TASKS / MANIFEST_FILE).exists():
        pytest.skip("the task set is not frozen yet")
    assert verify_manifest(REPO_ROOT, TASKS) == []

"""Build a task directory from a real fix commit in the mirror."""

from __future__ import annotations

from pathlib import Path

from repopilot_eval.fixsplit import RepoSpec, split_fix
from repopilot_eval.gitenv import git_text
from repopilot_eval.task import (
    GOLD_PATCH,
    P2P_FILE,
    TASK_FILE,
    TEST_PATCH,
    VALIDATION_FILE,
    Task,
    save_task,
)


def build_task(
    mirror: Path,
    fix_sha: str,
    task_id: str,
    split: str,
    tasks_root: Path,
    spec: RepoSpec,
    *,
    source_issue: int | None = None,
    overwrite: bool = False,
) -> Task:
    """Write task.yaml, test.patch and gold.patch for ``fix_sha`` under ``tasks_root/task_id``.

    The task starts as "unvalidated", or "invalid" when the fix can't make a task at all (it
    changes no tests, changes no source, or only deletes tests).
    """
    task_dir = tasks_root / task_id
    if (task_dir / TASK_FILE).exists() and not overwrite:
        raise FileExistsError(f"{task_dir} already exists; pass overwrite=True to rebuild it")

    split_result = split_fix(mirror, fix_sha, spec)
    subject = git_text(["log", "-1", "--format=%s", split_result.fix_sha], cwd=mirror).strip()
    task = Task(
        id=task_id,
        split=split,
        repo=spec.name,
        repo_url=spec.url,
        base_sha=split_result.base_sha,
        fix_sha=split_result.fix_sha,
        fix_subject=subject,
        source_issue=source_issue,
        test_files=split_result.test_files,
        source_files=split_result.source_files,
        ignored_files=split_result.ignored_files,
    )
    problems = []
    if not split_result.test_files:
        problems.append("the fix changes no test files")
    if not split_result.source_files:
        problems.append("the fix changes no source files")
    if split_result.deletes_only_tests:
        problems.append("the fix only deletes tests")
    if problems:
        task.status = "invalid"
        task.status_reason = "; ".join(problems)

    task_dir.mkdir(parents=True, exist_ok=True)
    for stale in (P2P_FILE, VALIDATION_FILE):
        (task_dir / stale).unlink(missing_ok=True)
    (task_dir / TEST_PATCH).write_bytes(split_result.test_patch)
    (task_dir / GOLD_PATCH).write_bytes(split_result.gold_patch)
    save_task(task, task_dir)
    return task

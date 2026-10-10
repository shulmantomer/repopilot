"""Freeze the task set: check every precondition, then write a SHA-256 manifest that a test
re-checks on every run, so a frozen task can't change without anyone noticing."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from pathlib import Path

from repopilot_eval.fixsplit import RepoSpec
from repopilot_eval.leaklint import blocking
from repopilot_eval.review import issue_path, lint_task, repro_problem
from repopilot_eval.task import load_task

MANIFEST_FILE = "MANIFEST.sha256"


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _task_files(tasks_dir: Path) -> list[Path]:
    return sorted(p for p in tasks_dir.rglob("*") if p.is_file() and p.name != MANIFEST_FILE)


def freeze_problems(
    tasks_dir: Path, entries: list[dict], mirror: Path, spec: RepoSpec
) -> list[str]:
    """Everything that stops the freeze; an empty list means the task set can be frozen."""
    problems = []
    for entry in entries:
        task_dir = tasks_dir / entry["id"]
        task = load_task(task_dir)
        if task.status != "valid":
            continue  # excluded tasks keep their recorded reason
        if task.issue_file is None or not issue_path(task_dir, task).exists():
            problems.append(f"{task.id}: no issue text")
            continue
        findings = lint_task(task_dir, mirror, spec)
        acknowledged = {item["finding"] for item in task.acknowledged}
        problems += [f"{task.id}: {f.severity} {f.key}" for f in blocking(findings, acknowledged)]
        current = {f.key for f in findings if f.severity == "warning"}
        problems += [
            f"{task.id}: stale acknowledgement {key}" for key in sorted(acknowledged - current)
        ]
        problem = repro_problem(task_dir, task)
        if problem:
            problems.append(f"{task.id}: {problem}")
        if task.split == "test":
            if task.specified is None:
                problems.append(f"{task.id}: not marked as specified")
            if not task.reviewed_by:
                problems.append(f"{task.id}: not reviewed by Tomer")
    return problems


def write_manifest(root: Path, tasks_dir: Path, extra_files: Sequence[Path]) -> str:
    """Write ``MANIFEST.sha256`` (``sha256  path`` per file) and return the manifest's own hash."""
    entries = {path.relative_to(root).as_posix(): _digest(path) for path in _task_files(tasks_dir)}
    entries |= {
        Path(path).relative_to(root).as_posix(): _digest(Path(path)) for path in extra_files
    }
    text = "".join(f"{digest}  {relative}\n" for relative, digest in sorted(entries.items()))
    (tasks_dir / MANIFEST_FILE).write_bytes(text.encode("utf-8"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def verify_manifest(root: Path, tasks_dir: Path) -> list[str]:
    """Differences between the files and the manifest: changed, missing, then unlisted."""
    listed = {}
    for line in (tasks_dir / MANIFEST_FILE).read_text(encoding="utf-8").splitlines():
        digest, relative = line.split("  ", 1)
        listed[relative] = digest
    changed, missing = [], []
    for relative, digest in sorted(listed.items()):
        path = root / relative
        if not path.exists():
            missing.append(f"missing: {relative}")
        elif _digest(path) != digest:
            changed.append(f"changed: {relative}")
    unlisted = [
        f"not in the manifest: {path.relative_to(root).as_posix()}"
        for path in _task_files(tasks_dir)
        if path.relative_to(root).as_posix() not in listed
    ]
    return changed + missing + unlisted

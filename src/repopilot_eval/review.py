"""Reviewing issue texts: lint a task, acknowledge warnings, record Tomer's review, and write
the review sheet (``eval/tasks/REVIEW.md``) he reads before the freeze."""

from __future__ import annotations

import json
from pathlib import Path

from repopilot_eval.fixsplit import RepoSpec
from repopilot_eval.leaklint import Finding, blocking, lint_issue, load_material
from repopilot_eval.repro import REPRO_FILE, ReproError, extract_repro
from repopilot_eval.task import ISSUE_FILE, TEST_PATCH, Task, load_task, save_task

REVIEW_FILE = "REVIEW.md"


class ReviewError(ValueError):
    """A review step can't be completed in the task's current state."""


def issue_path(task_dir: Path, task: Task) -> Path:
    return task_dir / (task.issue_file or ISSUE_FILE)


def lint_task(task_dir: Path, mirror: Path, spec: RepoSpec) -> list[Finding]:
    task = load_task(task_dir)
    path = issue_path(task_dir, task)
    if not path.exists():
        raise ReviewError(f"{task.id}: no issue text ({path.name})")
    material = load_material(task, task_dir, mirror, spec)
    return lint_issue(path.read_text(encoding="utf-8"), material)


def repro_problem(task_dir: Path, task: Task) -> str | None:
    """Why the recorded reproduction can't be trusted, or None."""
    path = task_dir / REPRO_FILE
    if not path.exists():
        return "no reproduction yet: run check-repro"
    data = json.loads(path.read_text(encoding="utf-8"))
    try:
        code = extract_repro(issue_path(task_dir, task).read_text(encoding="utf-8"))
    except ReproError as exc:
        return str(exc)
    if data.get("code") != code:
        return "the reproduction is out of date: run check-repro"
    if not data.get("differs"):
        return "the reproduction shows no difference between the base and the fix"
    return None


def acknowledge(task_dir: Path, mirror: Path, spec: RepoSpec, key: str, reason: str) -> None:
    """Accept a current warning with a reason, so it no longer blocks the freeze."""
    task = load_task(task_dir)
    warnings = {f.key for f in lint_task(task_dir, mirror, spec) if f.severity == "warning"}
    if key not in warnings:
        raise ReviewError(f"{key} is not a current warning for {task.id}")
    task.acknowledged = [item for item in task.acknowledged if item["finding"] != key]
    task.acknowledged.append({"finding": key, "reason": reason})
    save_task(task, task_dir)


def record_review(
    task_dir: Path, mirror: Path, spec: RepoSpec, *, reviewer: str, on: str, specified: bool
) -> None:
    """Record Tomer's sign-off, but only for a task that is clean and reproduced."""
    task = load_task(task_dir)
    if task.status != "valid":
        raise ReviewError(f"{task.id} is {task.status}; only valid tasks are reviewed")
    acknowledged = {item["finding"] for item in task.acknowledged}
    blockers = blocking(lint_task(task_dir, mirror, spec), acknowledged)
    if blockers:
        raise ReviewError(f"{task.id}: fix these first: {', '.join(f.key for f in blockers)}")
    problem = repro_problem(task_dir, task)
    if problem:
        raise ReviewError(f"{task.id}: {problem}")
    task.specified, task.reviewed_by, task.reviewed_on = specified, reviewer, on
    save_task(task, task_dir)


def _quote(text: str) -> str:
    return "\n".join(f"> {line}" if line else ">" for line in text.rstrip("\n").split("\n"))


def _added_lines(patch: str) -> str:
    lines = patch.replace("\r\n", "\n").split("\n")
    return "\n".join(
        line[1:] for line in lines if line.startswith("+") and not line.startswith("+++")
    )


def _section(task_dir: Path, entry: dict, mirror: Path, spec: RepoSpec) -> list[str]:
    task = load_task(task_dir)
    head = f"## {task.id} · {task.split} · fix `{task.fix_sha[:10]}`"
    if task.status != "valid":
        return [head, "", f"**Excluded:** {task.status_reason}", ""]
    if task.reviewed_by:
        review = (
            f"specified: {'yes' if task.specified else 'no'} · reviewed by {task.reviewed_by} on "
            f"{task.reviewed_on}"
        )
    elif task.split == "test":
        review = "**waiting for Tomer's review**"
    else:  # dev tasks are gated by the lint and the reproduction; comments are welcome
        review = "dev task, review optional"
    lines = [head, "", f"*{entry.get('note', '')}* · {review}", ""]

    path = issue_path(task_dir, task)
    lines += ["### Issue text (what the agent reads)", ""]
    lines += [_quote(path.read_text(encoding="utf-8")) if path.exists() else "*missing*", ""]

    lines += ["### Reproduction (run by check-repro)", ""]
    repro_path = task_dir / REPRO_FILE
    if repro_path.exists():
        data = json.loads(repro_path.read_text(encoding="utf-8"))
        for phase, label in (("base", "At the base commit"), ("fix", "With the real fix")):
            run = data[phase]
            lines += [
                f"{label} ({run['status']}, exit {run['exit_code']}):",
                "```text",
                run["output"],
                "```",
            ]
        lines += [f"Outputs differ: **{'yes' if data['differs'] else 'NO'}**", ""]
    else:
        lines += ["*not run yet*", ""]

    lines += ["### What the hidden tests check", "", "FAIL_TO_PASS:"]
    lines += [f"- `{test}`" for test in task.fail_to_pass]
    test_patch = (task_dir / TEST_PATCH).read_bytes().decode("utf-8", errors="replace")
    lines += [
        "",
        "Lines the hidden test patch adds:",
        "```python",
        _added_lines(test_patch),
        "```",
        "",
    ]

    lines += ["### Leak check", ""]
    try:
        findings = lint_task(task_dir, mirror, spec)
    except ReviewError as exc:
        return [*lines, f"*{exc}*", ""]
    acknowledged = {item["finding"]: item["reason"] for item in task.acknowledged}
    if not findings:
        lines.append("No findings.")
    for finding in findings:
        if finding.severity == "warning":
            reason = acknowledged.get(finding.key)
            status = f"acknowledged: {reason}" if reason else "**not acknowledged**"
            lines.append(f"- **warning** `{finding.key}` ({finding.detail}): {status}")
        else:
            lines.append(f"- **{finding.severity}** `{finding.key}` ({finding.detail})")
    return [*lines, ""]


def write_review_sheet(tasks_dir: Path, entries: list[dict], mirror: Path, spec: RepoSpec) -> Path:
    lines = [
        "# Issue review sheet",
        "",
        "Generated by `python -m repopilot_eval review`. For each task: the issue text the agent",
        "will read, the reproduction as actually run at the base and with the real fix, what the",
        "hidden tests check, and the leak check's findings. Test tasks need Tomer's sign-off",
        "before the freeze; dev tasks are here for optional comments.",
        "",
    ]
    for entry in entries:
        lines += _section(tasks_dir / entry["id"], entry, mirror, spec)
    path = tasks_dir / REVIEW_FILE
    path.write_bytes(("\n".join(lines).rstrip("\n") + "\n").encode("utf-8"))
    return path

"""Task files: one directory per task with task.yaml, the patches and the validation results."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

SCHEMA_VERSION = 1
TASK_FILE = "task.yaml"
TEST_PATCH = "test.patch"
GOLD_PATCH = "gold.patch"
P2P_FILE = "p2p.txt"
VALIDATION_FILE = "validation.json"

ISSUE_FILE = "issue.md"

TASK_ID = re.compile(r"^[a-z0-9]+-(?P<kind>[td])\d{2}$")
SHA = re.compile(r"^[0-9a-f]{40}$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PLAIN_FILE_NAME = re.compile(r"^[\w.-]+$")
SPLIT_FOR_KIND = {"t": "test", "d": "dev"}
STATUSES = ("unvalidated", "valid", "invalid")


class TaskError(ValueError):
    """A task file is malformed or inconsistent."""


@dataclass
class Task:
    id: str
    split: str
    repo: str
    repo_url: str
    base_sha: str
    fix_sha: str
    fix_subject: str
    source_issue: int | None
    test_files: list[str]
    source_files: list[str]
    ignored_files: list[str]
    status: str = "unvalidated"
    status_reason: str | None = None
    fail_to_pass: list[str] = field(default_factory=list)
    pass_to_pass_count: int = 0
    # The issue text agents read, and its review (Block 3).
    issue_file: str | None = None
    specified: bool | None = None
    acknowledged: list[dict[str, str]] = field(default_factory=list)  # {finding, reason}
    reviewed_by: str | None = None
    reviewed_on: str | None = None  # YYYY-MM-DD

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "id": self.id,
            "split": self.split,
            "repo": {"name": self.repo, "url": self.repo_url},
            "commits": {
                "base": self.base_sha,
                "fix": self.fix_sha,
                "fix_subject": self.fix_subject,
            },
            "source_issue": self.source_issue,
            "files": {
                "test": list(self.test_files),
                "source": list(self.source_files),
                "ignored": list(self.ignored_files),
            },
            "validation": {"status": self.status, "reason": self.status_reason},
            "fail_to_pass": list(self.fail_to_pass),
            "pass_to_pass": {"file": P2P_FILE, "count": self.pass_to_pass_count},
            "issue": {
                "file": self.issue_file,
                "specified": self.specified,
                "acknowledged": [dict(item) for item in self.acknowledged],
                "reviewed_by": self.reviewed_by,
                "reviewed_on": self.reviewed_on,
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Task:
        try:
            task = cls(
                id=data["id"],
                split=data["split"],
                repo=data["repo"]["name"],
                repo_url=data["repo"]["url"],
                base_sha=data["commits"]["base"],
                fix_sha=data["commits"]["fix"],
                fix_subject=data["commits"]["fix_subject"],
                source_issue=data["source_issue"],
                test_files=data["files"]["test"],
                source_files=data["files"]["source"],
                ignored_files=data["files"]["ignored"],
                status=data["validation"]["status"],
                status_reason=data["validation"]["reason"],
                fail_to_pass=data["fail_to_pass"],
                pass_to_pass_count=data["pass_to_pass"]["count"],
                issue_file=data["issue"]["file"],
                specified=data["issue"]["specified"],
                acknowledged=data["issue"]["acknowledged"],
                reviewed_by=data["issue"]["reviewed_by"],
                reviewed_on=data["issue"]["reviewed_on"],
            )
        except (KeyError, TypeError) as exc:
            raise TaskError(f"task file is missing a field: {exc}") from exc
        if data.get("schema_version") != SCHEMA_VERSION:
            raise TaskError(f"unsupported schema_version {data.get('schema_version')!r}")
        check_task(task)
        return task


def _is_str_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def check_task(task: Task) -> None:
    """Raise TaskError describing every problem with ``task``."""
    errors = []
    match = TASK_ID.match(task.id) if isinstance(task.id, str) else None
    if not match:
        errors.append(f"id {task.id!r} must look like 'netaddr-t01' (opaque, no commit SHA)")
    if task.split not in SPLIT_FOR_KIND.values():
        errors.append(f"split {task.split!r} must be 'test' or 'dev'")
    elif match and SPLIT_FOR_KIND[match["kind"]] != task.split:
        errors.append(f"id {task.id!r} does not match split {task.split!r}")
    for name, sha in (("base", task.base_sha), ("fix", task.fix_sha)):
        if not (isinstance(sha, str) and SHA.match(sha)):
            errors.append(f"{name} commit {sha!r} must be a full 40-character SHA")
    if task.source_issue is not None and not isinstance(task.source_issue, int):
        errors.append(f"source_issue {task.source_issue!r} must be an integer or null")
    for name in ("test_files", "source_files", "ignored_files", "fail_to_pass"):
        if not _is_str_list(getattr(task, name)):
            errors.append(f"{name} must be a list of strings")
    if task.status not in STATUSES:
        errors.append(f"status {task.status!r} must be one of {', '.join(STATUSES)}")
    if task.status == "valid" and not task.fail_to_pass:
        errors.append("a valid task needs a non-empty fail_to_pass list")
    if task.status == "invalid" and not task.status_reason:
        errors.append("an invalid task needs a reason")
    if not isinstance(task.pass_to_pass_count, int) or task.pass_to_pass_count < 0:
        errors.append("pass_to_pass count must be a non-negative integer")
    if task.specified is not None and not isinstance(task.specified, bool):
        errors.append("specified must be true, false or null")
    if task.issue_file is not None and not (
        isinstance(task.issue_file, str) and PLAIN_FILE_NAME.match(task.issue_file)
    ):
        errors.append(
            f"issue file {task.issue_file!r} must be a plain file name in the task folder"
        )
    if not isinstance(task.acknowledged, list) or not all(
        isinstance(item, dict)
        and set(item) == {"finding", "reason"}
        and all(isinstance(item[key], str) and item[key].strip() for key in item)
        for item in task.acknowledged
    ):
        errors.append("each acknowledged finding needs exactly a non-empty 'finding' and 'reason'")
    if (task.reviewed_by is None) != (task.reviewed_on is None):
        errors.append("reviewed_by and reviewed_on must be set together")
    if task.reviewed_on is not None and not (
        isinstance(task.reviewed_on, str) and DATE.match(task.reviewed_on)
    ):
        errors.append(f"reviewed_on {task.reviewed_on!r} must be a YYYY-MM-DD date")
    if errors:
        raise TaskError("; ".join(errors))


def save_task(task: Task, task_dir: Path) -> None:
    check_task(task)
    task_dir.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(task.to_dict(), sort_keys=False, allow_unicode=True, width=100)
    (task_dir / TASK_FILE).write_bytes(text.encode("utf-8"))


def load_task(task_dir: Path) -> Task:
    data = yaml.safe_load((task_dir / TASK_FILE).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TaskError(f"{task_dir / TASK_FILE} is not a mapping")
    return Task.from_dict(data)


def write_p2p(task_dir: Path, test_ids: list[str]) -> None:
    (task_dir / P2P_FILE).write_bytes(
        "".join(f"{test_id}\n" for test_id in sorted(test_ids)).encode("utf-8")
    )


def read_p2p(task_dir: Path) -> list[str]:
    path = task_dir / P2P_FILE
    if not path.exists():
        return []
    return [line for line in path.read_text(encoding="utf-8").splitlines() if line]

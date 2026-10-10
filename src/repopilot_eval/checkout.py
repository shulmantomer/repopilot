"""Isolated task checkouts: a clone that contains the base commit and its ancestors only.

A ``git worktree`` or a plain local clone would share every object in the mirror, so the
fix commit (and everything after it) would be one ``git log --all`` away from the agent.
Here the base is pinned to a temporary branch in the mirror and cloned with ``--no-local``,
which goes through the pack protocol and copies only objects reachable from that branch.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from repopilot_eval.gitenv import git, git_text


class IsolationError(RuntimeError):
    """A checkout does not look the way an isolated task checkout must."""


def make_isolated_checkout(
    mirror: Path, base_sha: str, dest: Path, *, branch: str = "master"
) -> Path:
    """Clone ``base_sha`` from ``mirror`` into ``dest`` with no later history, tags or remote."""
    if dest.exists():
        raise FileExistsError(dest)
    base = git_text(["rev-parse", "--verify", f"{base_sha}^{{commit}}"], cwd=mirror).strip()

    temp_branch = f"rp-tmp-{uuid.uuid4().hex[:12]}"
    git(["update-ref", f"refs/heads/{temp_branch}", base], cwd=mirror)
    try:
        git(
            [
                "clone",
                "--quiet",
                "--no-local",
                "--single-branch",
                "--no-tags",
                "--branch",
                temp_branch,
                "-c",
                "core.autocrlf=false",
                str(mirror),
                str(dest),
            ]
        )
    finally:
        git(["update-ref", "-d", f"refs/heads/{temp_branch}"], cwd=mirror)

    git(["branch", "--move", branch], cwd=dest)
    git(["remote", "remove", "origin"], cwd=dest)
    git(["reflog", "expire", "--expire=now", "--all"], cwd=dest)
    verify_isolated(dest, mirror, base)
    return dest


def verify_isolated(checkout: Path, mirror: Path, base_sha: str) -> None:
    """Raise IsolationError unless ``checkout`` holds exactly the history up to ``base_sha``."""
    head = git_text(["rev-parse", "HEAD"], cwd=checkout).strip()
    if head != base_sha:
        raise IsolationError(f"HEAD is {head}, expected {base_sha}")
    if git_text(["remote"], cwd=checkout).strip():
        raise IsolationError("checkout still has a remote")
    if git_text(["tag"], cwd=checkout).strip():
        raise IsolationError("checkout has tags")
    in_checkout = int(git_text(["rev-list", "--all", "--count"], cwd=checkout))
    expected = int(git_text(["rev-list", "--count", base_sha], cwd=mirror))
    if in_checkout != expected:
        raise IsolationError(
            f"checkout has {in_checkout} commits, the base has {expected} ancestors"
        )

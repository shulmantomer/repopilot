"""Apply, inspect, reset and capture patches inside a task checkout."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Sequence
from pathlib import Path

from repopilot_eval.fixsplit import DIFF_OPTIONS
from repopilot_eval.gitenv import GitError, git, git_ok


class PatchError(RuntimeError):
    """A patch does not apply to the checkout."""


def apply_patch(checkout: Path, patch: bytes) -> None:
    """Apply ``patch`` to the working tree, or raise PatchError and leave the tree untouched."""
    if not patch.strip():
        return
    try:
        git(["apply", "--check", "--whitespace=nowarn", "-"], cwd=checkout, input=patch)
    except GitError as exc:
        raise PatchError(exc.stderr.strip()) from exc
    git(["apply", "--whitespace=nowarn", "-"], cwd=checkout, input=patch)


def new_file_patch(path: str, content: bytes) -> bytes:
    """A patch that creates ``path`` with ``content`` (text that ends with a newline)."""
    if not content.endswith(b"\n"):
        raise ValueError("content must end with a newline")
    lines = content.split(b"\n")[:-1]
    header = (
        f"diff --git a/{path} b/{path}\nnew file mode 100644\n--- /dev/null\n+++ b/{path}\n"
        f"@@ -0,0 +1,{len(lines)} @@\n"
    )
    return header.encode("utf-8") + b"".join(b"+" + line + b"\n" for line in lines)


def patches_cleanly(checkout: Path, patch: bytes) -> bool:
    return bool(patch.strip()) and git_ok(
        ["apply", "--check", "--whitespace=nowarn", "-"], cwd=checkout, input=patch
    )


def patch_paths(patch: bytes) -> list[str]:
    """Paths a patch touches, as git itself parses them."""
    if not patch.strip():
        return []
    out = git(["apply", "--numstat", "-z", "-"], input=patch).decode("utf-8")
    paths = set()
    for record in out.split("\0"):
        if record.strip():
            paths.add(record.split("\t", 2)[2])
    return sorted(paths)


def reset_to_base(checkout: Path, base_sha: str, paths: list[str]) -> list[str]:
    """Put ``paths`` back to their state at ``base_sha``; return the paths that changed.

    A file that exists at the base is restored; a file that doesn't is deleted.
    """
    changed = []
    for path in paths:
        target = checkout / path
        if git_ok(["cat-file", "-e", f"{base_sha}:{path}"], cwd=checkout):
            original = git(["show", f"{base_sha}:{path}"], cwd=checkout)
            if not target.is_file() or target.read_bytes() != original:
                git(["checkout", base_sha, "--", path], cwd=checkout)
                changed.append(path)
        elif os.path.lexists(target):
            target.unlink()
            git(["rm", "--cached", "--quiet", "--ignore-unmatch", "--", path], cwd=checkout)
            changed.append(path)
    return changed


def discard_changes_under(checkout: Path, base_sha: str, prefixes: Sequence[str]) -> list[str]:
    """Return every path under ``prefixes`` to ``base_sha``; list the paths that had changed.

    Tracked files are restored (``git checkout``) and untracked files are deleted
    (``git clean -ffdx``), so nothing an agent added or edited there survives.
    """
    folders = [prefix.rstrip("/") for prefix in prefixes]
    if not folders:
        return []
    status = git(
        ["status", "--porcelain=v1", "-z", "--untracked-files=all", "--", *folders], cwd=checkout
    ).decode("utf-8")
    changed = sorted({entry[3:] for entry in status.split("\0") if entry})
    tracked = [f for f in folders if git_ok(["cat-file", "-e", f"{base_sha}:{f}"], cwd=checkout)]
    if tracked:
        git(["checkout", base_sha, "--", *tracked], cwd=checkout)
    git(["clean", "-ffdxq", "--", *folders], cwd=checkout)
    return changed


def capture_diff(checkout: Path, base_sha: str, exclude: Sequence[str] = ()) -> bytes:
    """Everything that differs from ``base_sha``: commits, edits and new files.

    Uses a temporary index, so the checkout's own index and staging area stay as they were.
    ``exclude`` names paths from the top of the checkout to leave out, such as ``.coverage``.
    """
    pathspec = (
        ["--", ".", *(f":(top,exclude,literal){path}" for path in exclude)] if exclude else []
    )
    with tempfile.TemporaryDirectory() as tmp:
        index = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        git(["read-tree", base_sha], cwd=checkout, env_extra=index)
        git(["add", "--all"], cwd=checkout, env_extra=index)
        return git(
            ["diff", "--cached", *DIFF_OPTIONS, base_sha, *pathspec], cwd=checkout, env_extra=index
        )

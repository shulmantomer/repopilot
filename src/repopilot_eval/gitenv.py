"""Run git hermetically, so the machine's git configuration can't change eval results.

The development laptop sets ``core.autocrlf=true`` in both its system and global git config.
That would turn the LF files of a task checkout into CRLF and break byte-exact patches. Every
git command here therefore runs with the system config switched off, the global config pointed
at the null device, and any inherited ``GIT_*`` variable (``GIT_DIR``, ``GIT_INDEX_FILE``, ...)
removed.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path


class GitError(RuntimeError):
    """A git command exited with a non-zero status."""

    def __init__(self, command: Sequence[str], returncode: int, stderr: str) -> None:
        super().__init__(f"git {' '.join(command)} failed ({returncode}): {stderr.strip()}")
        self.command = list(command)
        self.returncode = returncode
        self.stderr = stderr


def hermetic_env(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return the current environment minus every GIT_* variable, plus hermetic settings."""
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(
        {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "LC_ALL": "C",
            "LANG": "C",
        }
    )
    env.update(extra or {})
    return env


def run_git(
    args: Sequence[str],
    *,
    cwd: Path | None = None,
    input: bytes | None = None,
    env_extra: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Run git hermetically and return the completed process without checking its status."""
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        input=input,
        capture_output=True,
        env=hermetic_env(env_extra),
        check=False,
    )


def git(
    args: Sequence[str],
    *,
    cwd: Path | None = None,
    input: bytes | None = None,
    env_extra: Mapping[str, str] | None = None,
) -> bytes:
    """Run git hermetically and return its stdout; raise GitError on failure."""
    proc = run_git(args, cwd=cwd, input=input, env_extra=env_extra)
    if proc.returncode != 0:
        raise GitError(args, proc.returncode, proc.stderr.decode("utf-8", errors="replace"))
    return proc.stdout


def git_text(args: Sequence[str], **kwargs) -> str:
    return git(args, **kwargs).decode("utf-8")


def git_ok(args: Sequence[str], **kwargs) -> bool:
    """Return whether a git command succeeds (for checks such as ``cat-file -e``)."""
    return run_git(args, **kwargs).returncode == 0


def force_rmtree(path: Path) -> None:
    """Delete a directory tree, including read-only files (git objects are read-only on Windows)."""

    def clear_read_only(func, target, _exc):
        os.chmod(target, stat.S_IWRITE)
        func(target)

    if os.path.lexists(path):
        shutil.rmtree(path, onexc=clear_read_only)

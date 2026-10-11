"""Paths as an agent writes them, resolved against its checkout (for metrics and the audit)."""

from __future__ import annotations

import os
import re
from pathlib import Path

_GIT_BASH_DRIVE = re.compile(r"^/([a-zA-Z])(/.*)?$")


def to_path(raw: str) -> Path:
    """A path from a tool call; on Windows, Git Bash's ``/c/...`` becomes ``C:/...``."""
    text = str(raw).strip().strip("\"'")
    match = _GIT_BASH_DRIVE.match(text) if os.name == "nt" else None
    if match:
        text = f"{match.group(1)}:{match.group(2) or '/'}"
    return Path(os.path.expanduser(text))


def resolve_in(ws: Path, raw: str) -> Path:
    path = to_path(raw)
    return (path if path.is_absolute() else ws / path).resolve()


def is_inside(ws: Path, path: Path) -> bool:
    root = os.path.normcase(str(ws.resolve())).rstrip("\\/")
    target = os.path.normcase(str(path))
    return target == root or target.startswith(root + os.sep)


def relative_in(ws: Path, raw: str) -> str | None:
    """The path from the checkout's top, with forward slashes; None if it's outside."""
    path = resolve_in(ws, raw)
    if not is_inside(ws, path):
        return None
    return os.path.relpath(str(path), str(ws.resolve())).replace("\\", "/")

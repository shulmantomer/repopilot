"""History: one chunk per commit reachable from HEAD (never --all, so no later commits leak).

A chunk holds the subject, body, date and changed paths. Author names and emails stay out.
"""

from __future__ import annotations

from pathlib import Path

from repopilot.gitutil import git
from repopilot.index.chunks import Chunk

_RECORD = "\x1e"
_FIELD = "\x1f"
MAX_FILES = 30


def commit_chunks(root: Path, max_files: int = MAX_FILES) -> list[Chunk]:
    log = git(
        root,
        "log",
        "--no-color",
        "--date=short",
        f"--format={_RECORD}%H{_FIELD}%ad{_FIELD}%s{_FIELD}%b{_FIELD}",
        "--name-only",
        "HEAD",
    )
    chunks = []
    for record in log.split(_RECORD)[1:]:
        sha, date, subject, body, rest = record.split(_FIELD, 4)
        files = [line.strip() for line in rest.splitlines() if line.strip()]
        shown = files[:max_files] + (
            [f"... and {len(files) - max_files} more"] if len(files) > max_files else []
        )
        parts = [subject.strip(), body.strip(), f"date: {date}", "files: " + " ".join(shown)]
        text = f"# commit {sha}\n" + "\n".join(part for part in parts if part)
        chunks.append(
            Chunk(
                id=f"commit:{sha}",
                kind="commit",
                path="",
                start=0,
                end=0,
                symbol=sha,
                text=text,
                doc=subject.strip(),
            )
        )
    return chunks

"""Remove machine-specific paths from anything we commit (logs, validation results).

The repository is public and developed on a shared laptop, so absolute paths under the user
profile, the system temp folder or the checkout location must not end up in committed files.
"""

from __future__ import annotations

import ntpath
import re
import tempfile
from pathlib import Path
from typing import Any


def path_variants(path: str) -> list[str]:
    """Spellings under which a path can appear in text.

    A Windows path such as ``C:\\Users\\name`` appears as-is, with forward slashes, and in the
    Git Bash form ``/c/Users/name``. Trivial paths such as ``/`` are dropped so they can't match
    everything.
    """
    variants = {path, path.replace("\\", "/")}
    drive, rest = ntpath.splitdrive(path)
    if len(drive) == 2 and drive[1] == ":":
        variants.add("/" + drive[0].lower() + rest.replace("\\", "/"))
    return sorted(v for v in variants if len(v.strip("/\\")) > 3)


def make_replacements(
    *,
    repo_root: str | Path | None = None,
    home: str | Path | None = None,
    temp: str | Path | None = None,
) -> list[tuple[str, str]]:
    """(needle, label) pairs, longest needle first so the most specific path wins."""
    pairs = []
    for path, label in ((temp, "<tmp>"), (repo_root, "<repo>"), (home, "~")):
        if path:
            pairs.extend((variant, label) for variant in path_variants(str(path)))
    return sorted(pairs, key=lambda pair: len(pair[0]), reverse=True)


def default_replacements(repo_root: Path) -> list[tuple[str, str]]:
    return make_replacements(repo_root=repo_root, home=Path.home(), temp=tempfile.gettempdir())


def sanitize_text(text: str, replacements: list[tuple[str, str]]) -> str:
    for needle, label in replacements:
        text = re.sub(
            re.escape(needle), lambda _match, label=label: label, text, flags=re.IGNORECASE
        )
    return text


def sanitize_obj(value: Any, replacements: list[tuple[str, str]]) -> Any:
    """Sanitize every string inside a JSON-like structure, dictionary keys included."""
    if isinstance(value, str):
        return sanitize_text(value, replacements)
    if isinstance(value, dict):
        return {
            sanitize_obj(k, replacements): sanitize_obj(v, replacements) for k, v in value.items()
        }
    if isinstance(value, list):
        return [sanitize_obj(item, replacements) for item in value]
    return value

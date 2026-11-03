"""Which tracked files the index reads, and as what kind."""

from __future__ import annotations

from pathlib import Path

from repopilot.gitutil import git

MAX_BYTES = 256 * 1024
DATA_DIRS = ("test-data", "testdata")  # folders that hold data-driven test files
_DOC_EXTENSIONS = (".rst", ".md", ".markdown")
_DOC_STEMS = {"readme", "changelog", "changes", "history", "contributing", "news"}
_CONFIG_NAMES = {
    "pyproject.toml",
    "setup.cfg",
    "tox.ini",
    "pytest.ini",
    "makefile",
    "gnumakefile",
    "manifest.in",
    "noxfile.py",
    ".pre-commit-config.yaml",
}


def classify(path: str) -> str | None:
    """The chunk kind for a repository path, or None to skip the file."""
    path = path.replace("\\", "/")
    parts = path.split("/")
    name = parts[-1].lower()
    if name in _CONFIG_NAMES:
        return "config"
    if name.endswith(".py"):
        in_tests = any(part in ("tests", "test", "testing") for part in parts[:-1])
        if (
            in_tests
            or name.startswith("test_")
            or name.endswith("_test.py")
            or name == "conftest.py"
        ):
            return "test"
        return "code"
    if name.endswith(_DOC_EXTENSIONS):
        return "doc"
    stem, _, extension = name.partition(".")
    if stem in _DOC_STEMS and extension in ("", "txt"):
        return "doc"
    if name.startswith("requirements") and name.endswith((".txt", ".in")):
        return "config"
    if name.endswith((".yml", ".yaml")) and (path.startswith(".github/") or len(parts) == 1):
        return "config"
    if name.endswith(".test") and any(part in DATA_DIRS for part in parts[:-1]):
        return "test"  # data-driven test cases (repopilot.cases)
    return None


def inside(root: Path, rel: str) -> Path | None:
    """The file at ``rel`` under ``root``, or None if it resolves outside (via ".." or a link)."""
    base = Path(root).resolve()
    file = (base / rel).resolve()
    return file if file.is_relative_to(base) else None


def select_files(
    root: Path, max_bytes: int = MAX_BYTES, untracked: bool = False
) -> list[tuple[str, str]]:
    """(path, kind) for every tracked file worth indexing, sorted by path.

    With ``untracked``, new files that git doesn't ignore count too.
    """
    selected = []
    for path in listed_paths(root, untracked):
        kind = classify(path)
        if kind is not None and readable(root, path, max_bytes):
            selected.append((path, kind))
    return selected


def listed_paths(root: Path, untracked: bool = False) -> list[str]:
    """The repository's tracked paths (and, with ``untracked``, new unignored ones), sorted."""
    args = ["ls-files", "-z"] + (
        ["--cached", "--others", "--exclude-standard"] if untracked else []
    )
    return sorted({p for p in git(root, *args).split("\0") if p})


def readable(root: Path, path: str, max_bytes: int = MAX_BYTES) -> bool:
    """Whether ``path`` is a regular text file inside ``root`` and no bigger than ``max_bytes``."""
    file = inside(root, path)
    if file is None or not file.is_file() or file.stat().st_size > max_bytes:
        return False
    with file.open("rb") as handle:
        return b"\0" not in handle.read(8192)  # binary otherwise

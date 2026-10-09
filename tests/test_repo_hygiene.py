"""Repository hygiene checks.

Nothing from the local user profile may leak into files we publish, and every commit must
carry Tomer's identity. The project is developed on a shared laptop and will commit eval logs
that contain absolute paths, so these checks run both locally and in CI.
"""

from __future__ import annotations

import ntpath
import shutil
import subprocess
from collections.abc import Iterable
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_IDENTITY = "Tomer Shulman <tshulman5@gmail.com>"


def home_path_variants(home: str) -> list[str]:
    """Return the spellings under which a home directory can appear in a text file.

    A Windows home such as ``C:\\Users\\name`` appears as-is, with forward slashes, and in
    the Git Bash form ``/c/Users/name``. Trivial homes such as ``/`` are dropped so they
    can't match every file.
    """
    variants = {home, home.replace("\\", "/")}
    drive, rest = ntpath.splitdrive(home)
    if len(drive) == 2 and drive[1] == ":":
        variants.add("/" + drive[0].lower() + rest.replace("\\", "/"))
    return sorted(v for v in variants if len(v.strip("/\\")) > 3)


def find_leaks(paths: Iterable[Path], needles: Iterable[str]) -> list[tuple[Path, str]]:
    """Return a (file, needle) pair for each needle found in a text file, ignoring case."""
    lowered = [needle.lower() for needle in needles]
    leaks = []
    for path in paths:
        data = path.read_bytes()
        if b"\0" in data:  # binary file
            continue
        text = data.decode("utf-8", errors="replace").lower()
        leaks.extend((path, needle) for needle in lowered if needle in text)
    return leaks


def _git(*args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(REPO_ROOT), *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout


def _in_git_checkout() -> bool:
    if shutil.which("git") is None:
        return False
    try:
        _git("rev-parse", "--git-dir")
    except subprocess.CalledProcessError:
        return False
    return True


requires_git = pytest.mark.skipif(not _in_git_checkout(), reason="needs a git checkout")


def publishable_files() -> list[Path]:
    """Tracked files plus untracked, non-ignored files: everything a commit could publish."""
    out = _git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
    files = {REPO_ROOT / name for name in out.split("\0") if name}
    return sorted(path for path in files if path.is_file())


def test_home_path_variants_cover_windows_spellings():
    assert home_path_variants(r"C:\Users\someone") == [
        "/c/Users/someone",
        "C:/Users/someone",
        r"C:\Users\someone",
    ]


def test_home_path_variants_skip_trivial_homes():
    assert home_path_variants("/") == []
    assert home_path_variants("/home/runner") == ["/home/runner"]


def test_find_leaks_reports_only_text_files_containing_a_needle(tmp_path):
    leaky = tmp_path / "log.txt"
    leaky.write_text("trace: C:/USERS/SOMEONE/AppData/x.py line 3\n", encoding="utf-8")
    clean = tmp_path / "notes.md"
    clean.write_text("all paths are relative: src/repopilot\n", encoding="utf-8")
    binary = tmp_path / "blob.bin"
    binary.write_bytes(b"\0C:/Users/someone")

    needles = home_path_variants(r"C:\Users\someone")

    assert find_leaks([leaky, clean, binary], needles) == [(leaky, "c:/users/someone")]


@requires_git
def test_no_home_directory_paths_in_publishable_files():
    leaks = find_leaks(publishable_files(), home_path_variants(str(Path.home())))
    assert not leaks, "home-directory paths found; sanitize before committing:\n" + "\n".join(
        f"  {path.relative_to(REPO_ROOT).as_posix()}: {needle}" for path, needle in leaks
    )


@requires_git
def test_every_commit_uses_tomers_identity():
    if not _git("rev-list", "--all", "--max-count=1").strip():
        pytest.skip("no commits yet")
    identities = _git("log", "--all", "--no-merges", "--format=%an <%ae>%n%cn <%ce>").splitlines()
    unexpected = sorted(set(identities) - {EXPECTED_IDENTITY})
    assert not unexpected, f"commits authored or committed by someone else: {unexpected}"

"""A repository's conventions, read from its files with citations: what get_conventions returns.

Everything is deterministic. Config sections and lines are quoted as they are, never inferred.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path, PurePosixPath

from repopilot.index.files import inside, select_files

PYTEST_SECTIONS = (  # in the order pytest looks for its configuration
    ("pytest.ini", "[pytest]"),
    ("pyproject.toml", "[tool.pytest.ini_options]"),
    ("tox.ini", "[pytest]"),
    ("setup.cfg", "[tool:pytest]"),
)
STYLE_SECTIONS = (
    (
        "pyproject.toml",
        (
            "[tool.ruff]",
            "[tool.ruff.lint]",
            "[tool.ruff.format]",
            "[tool.black]",
            "[tool.isort]",
            "[tool.flake8]",
            "[tool.mypy]",
            "[tool.pylint]",
        ),
    ),
    ("setup.cfg", ("[flake8]", "[isort]", "[mypy]", "[pycodestyle]", "[pylint]")),
    ("tox.ini", ("[flake8]", "[isort]", "[pycodestyle]")),
    (".flake8", ("[flake8]",)),
    ("mypy.ini", ("[mypy]",)),
)
MAX_SECTION_LINES = 8
CHANGELOG_LINES = 12
_CHANGELOG = re.compile(r"(changelog|changes|history|news)(\.(rst|md|markdown|txt))?$", re.I)
_MAKE_TARGET = re.compile(r"^([A-Za-z0-9][\w.-]*)\s*:(?!=)")
_MAKE_WORDS = ("test", "check", "lint", "doc", "cov", "tox", "style", "format", "type")
_TEST_DIRS = ("tests", "test", "testing")


def _read(root: Path, rel: str) -> list[str] | None:
    """The lines of a file in the repository; None if it's missing, too big or outside."""
    file = inside(root, rel)
    try:
        if file is not None and file.is_file() and file.stat().st_size <= 1_000_000:
            return file.read_bytes().decode("utf-8", errors="replace").splitlines()
    except OSError:
        pass
    return None


def section(root: Path, path: str, header: str) -> tuple[int, int, list[str]] | None:
    """(first line, last line, lines) of an INI or TOML section, its header included."""
    lines = _read(root, path)
    if lines is None:
        return None
    for number, line in enumerate(lines, 1):
        if line.strip() != header:
            continue
        end = number
        for other in range(number + 1, len(lines) + 1):
            stripped = lines[other - 1].strip()
            if stripped.startswith("["):
                break
            if stripped:
                end = other
        return number, end, lines[number - 1 : end]
    return None


def pytest_config(root: Path) -> tuple[str, int, int, list[str]] | None:
    for path, header in PYTEST_SECTIONS:
        found = section(root, path, header)
        if found:
            return (path, *found)
    return None


def doctest_modules(root: Path) -> bool:
    """Whether the project's pytest configuration runs doctests in modules."""
    config = pytest_config(root)
    return config is not None and any("--doctest-modules" in line for line in config[3])


def _quote(path: str, found: tuple[int, int, list[str]], label: str = "") -> list[str]:
    start, end, lines = found
    out = [f"- {path}:{start}-{end}" + (f"  {label}" if label else "")]
    out += [f"    {line}" for line in lines[:MAX_SECTION_LINES]]
    if len(lines) > MAX_SECTION_LINES:
        out.append(f"    ... ({len(lines) - MAX_SECTION_LINES} more lines)")
    return out


def _python(root: Path) -> list[str]:
    out = []
    for path in ("pyproject.toml", "setup.cfg", "setup.py"):
        lines = _read(root, path) or []
        for number, line in enumerate(lines, 1):
            if re.match(r"\s*(requires-python|python_requires)\s*=", line):
                out.append(f"- {path}:{number}  {line.strip()}")
        versions = []
        for number, line in enumerate(lines, 1):
            match = re.search(r"Programming Language :: Python :: (\d+\.\d+)\b", line)
            if match:
                versions.append((number, match.group(1)))
        if versions:
            listed = ", ".join(dict.fromkeys(version for _, version in versions))
            out.append(f"- {path}:{versions[0][0]}-{versions[-1][0]}  classifiers: Python {listed}")
    pinned = _read(root, ".python-version")
    if pinned:
        out.append(f"- .python-version:1  {pinned[0].strip()}")
    for number, line in enumerate(_read(root, "tox.ini") or [], 1):
        if re.match(r"\s*envlist\s*=", line):
            out.append(f"- tox.ini:{number}  {line.strip()}")
    workflows = root / ".github" / "workflows"
    for workflow in sorted(workflows.glob("*.y*ml")) if workflows.is_dir() else []:
        rel = workflow.relative_to(root).as_posix()
        for number, line in enumerate(_read(root, rel) or [], 1):
            if "python-version" in line:
                out.append(f"- {rel}:{number}  {line.strip()}")
                break
    return out


def _test_dir(path: str) -> str:
    parts = PurePosixPath(path).parts[:-1]
    for index in range(len(parts) - 1, -1, -1):
        if parts[index] in _TEST_DIRS:
            return "/".join(parts[: index + 1]) + "/"
    return "/".join(parts) + "/" if parts else "./"


def _make_targets(root: Path) -> list[str]:
    for name in ("Makefile", "makefile", "GNUmakefile"):
        lines = _read(root, name)
        if lines is not None:
            break
    else:
        return []
    out = []
    for number, line in enumerate(lines, 1):
        match = _MAKE_TARGET.match(line)
        if not match or not any(word in match.group(1).lower() for word in _MAKE_WORDS):
            continue
        recipe, end = [], number
        while end < len(lines) and lines[end].startswith("\t"):
            recipe.append(lines[end].strip().lstrip("@-"))
            end += 1
        commands = [command for command in recipe if not command.startswith("echo")]
        shown = "; ".join(commands[:4]) + ("; ..." if len(commands) > 4 else "")
        needs = line.split(":", 1)[1].strip()
        label = match.group(1) + (f" (after {needs})" if needs else "")
        cite = f"{number}" if end == number else f"{number}-{end}"
        out.append(f"- {name}:{cite}  {label}: {shown or '(no commands)'}"[:240])
    return out


def _tests(root: Path, files: list[tuple[str, str]]) -> list[str]:
    out = []
    config = pytest_config(root)
    if config:
        path, *found = config
        out += _quote(path, tuple(found), "pytest configuration")
        if doctest_modules(root):
            out.append("  pytest also runs the doctests in modules (--doctest-modules).")
    tests = [path for path, kind in files if kind == "test" and path.endswith(".py")]
    names = [PurePosixPath(path).name for path in tests]
    test_files = [
        p
        for p, n in zip(tests, names, strict=True)
        if n.startswith("test") or n.endswith("_test.py")
    ]
    if test_files or config:
        out.append("- Run the whole suite: python -m pytest")
    for directory, count in sorted(Counter(_test_dir(path) for path in test_files).items()):
        out.append(f"- {directory}: {count} test files")
    if test_files:
        prefixed = sum(1 for name in names if name.startswith("test_"))
        suffixed = sum(1 for name in names if name.endswith("_test.py"))
        out.append(f"- Test file names: test_*.py ({prefixed}), *_test.py ({suffixed})")
    conftests = [path for path in tests if path.endswith("conftest.py")]
    if conftests:
        out.append(f"- conftest.py: {', '.join(conftests)}")
    out += _make_targets(root)
    return out


def _style(root: Path) -> list[str]:
    out = []
    for path, headers in STYLE_SECTIONS:
        for header in headers:
            found = section(root, path, header)
            if found:
                out += _quote(path, found)
    hooks = []
    for line in _read(root, ".pre-commit-config.yaml") or []:
        match = re.search(r"-\s*id:\s*([\w.-]+)", line)
        if match:
            hooks.append(match.group(1))
    if hooks:
        out.append(f"- .pre-commit-config.yaml hooks: {', '.join(hooks)}")
    if (root / ".editorconfig").is_file():
        out.append("- .editorconfig")
    return out


def _changelog(root: Path, files: list[tuple[str, str]]) -> list[str]:
    candidates = [
        path
        for path, _ in files
        if _CHANGELOG.match(PurePosixPath(path).name) and path.count("/") <= 1
    ]
    if not candidates:
        return []
    path = min(candidates, key=lambda p: (p.count("/"), p))  # the root's first
    lines = _read(root, path) or []
    shown, end = [], 0
    for number, line in enumerate(lines, 1):
        if line.strip():
            shown.append(line.rstrip()[:160])
            end = number
            if len(shown) == CHANGELOG_LINES:
                break
    if not shown:
        return [f"- {path} (empty)"]
    return [f"- {path}:1-{end}  the top of the file:"] + [f"    {line}" for line in shown]


def _docs(root: Path, files: list[tuple[str, str]]) -> list[str]:
    docs = [path for path, kind in files if kind == "doc" and path.split("/")[0] in ("docs", "doc")]
    if not docs:
        return []
    top = docs[0].split("/")[0]
    kinds = Counter(PurePosixPath(path).suffix or "(none)" for path in docs)
    listed = ", ".join(f"{suffix} {count}" for suffix, count in sorted(kinds.items()))
    line = f"- {top}/: {len(docs)} file{'' if len(docs) == 1 else 's'} ({listed})"
    for conf in (f"{top}/conf.py", f"{top}/source/conf.py"):
        if (root / conf).is_file():
            line += f"; Sphinx, configured in {conf}"
            break
    return [line]


def conventions(root: Path) -> str:
    files = select_files(root, untracked=True)
    parts = [
        ("Python", _python(root)),
        ("Tests", _tests(root, files)),
        ("Style", _style(root)),
        ("Changelog", _changelog(root, files)),
        ("Docs", _docs(root, files)),
    ]
    out = ["Conventions of this repository, read from its files (path:line citations):"]
    for title, lines in parts:
        if lines:
            out += ["", title, *lines]
    if len(out) == 1:
        out.append("No configuration files were found.")
    return "\n".join(out)

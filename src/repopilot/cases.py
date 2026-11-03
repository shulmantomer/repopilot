"""mypy-style data-driven tests: ``[case name]`` sections in ``*.test`` files.

pytest collects them through suite classes (``DataSuite`` subclasses in mypy) whose ``files``
attribute names the data files. A case's pytest node id is
``<suite module>::<SuiteClass>::<data file name>::<case name>``. The suite of each data file is
read statically from the forms ``files`` takes: a list of names, a module-level variable holding
one, ``find_test_files(pattern=..., exclude=[...])``, or a sum of those. A data file whose suite
can't be read this way is still listed, without a command.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath

from repopilot.index.chunks import Chunk, sections, trim_end
from repopilot.index.files import DATA_DIRS, classify, listed_paths, readable
from repopilot.symbols import Key, listing, text_of

HEADER = re.compile(r"^\[case ([^\]]+)\][ \t]*$")
SUITE_MARKER = "DataSuite"  # a test module that defines suites mentions it

_cases: dict[Path, tuple[Key, list[Case]]] = {}
_modules: dict[Path, tuple[Key, ast.Module | None]] = {}


@dataclass(frozen=True)
class Case:
    name: str
    start: int  # the [case ...] line
    end: int  # the last non-blank line before the next case


def parse_cases(text: str) -> list[Case]:
    lines = text.splitlines()
    starts = [(n, m.group(1)) for n, line in enumerate(lines, 1) if (m := HEADER.match(line))]
    found = []
    for number, (start, name) in enumerate(starts):
        stop = starts[number + 1][0] - 1 if number + 1 < len(starts) else len(lines)
        found.append(Case(name, start, trim_end(lines, start, stop)))
    return found


def case_chunks(path: str, text: str) -> list[Chunk]:
    """One test chunk per case; text before the first case is a chunk of its own."""
    starts = [(case.start, case.name) for case in parse_cases(text)]
    return sections("test", path, text.splitlines(), starts) if starts else []


def data_files(root: Path) -> list[tuple[str, Key]]:
    """(path, stat key) of the data-driven test files: ``*.test`` under a test-data folder."""
    found = []
    for path in listed_paths(root, untracked=True):
        if not path.endswith(".test") or classify(path) != "test":
            continue
        file = root / path
        try:
            stat = file.stat()
        except OSError:
            continue
        if readable(root, path):
            found.append((path, (stat.st_mtime_ns, stat.st_size)))
    return found


def cases_of(root: Path, path: str, key: Key) -> list[Case]:
    file = root / path
    cached = _cases.get(file)
    if cached is None or cached[0] != key:
        cached = (key, parse_cases(text_of(file, key)))
        _cases[file] = cached
    return cached[1]


def _module(root: Path, path: str, key: Key) -> ast.Module | None:
    file = root / path
    cached = _modules.get(file)
    if cached is None or cached[0] != key:
        try:
            tree = ast.parse(text_of(file, key))
        except (SyntaxError, ValueError):
            tree = None
        cached = (key, tree)
        _modules[file] = cached
    return cached[1]


def _home(module: str, folders: list[str]) -> list[str]:
    """The data folders a suite module reads: those inside its package, else top-level ones."""
    top = PurePosixPath(module).parts[0]
    inside = [f for f in folders if PurePosixPath(f).parts[0] == top]
    if inside:
        return inside
    return [f for f in folders if PurePosixPath(f).parts[0] in DATA_DIRS]


def _strings(node: ast.AST | None) -> list[str] | None:
    if isinstance(node, (ast.List, ast.Tuple)) and all(
        isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.elts
    ):
        return [e.value for e in node.elts]
    return None


def _resolve(node: ast.AST, variables: dict[str, ast.AST], names: list[str]) -> list[str]:
    """The data file names a ``files`` expression stands for; [] for what can't be read."""
    literal = _strings(node)
    if literal is not None:
        return literal
    if isinstance(node, ast.Name) and node.id in variables:
        return _resolve(variables.pop(node.id), variables, names)  # pop: no cycles
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _resolve(node.left, variables, names) + _resolve(node.right, variables, names)
    if isinstance(node, ast.Call):
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name.endswith("find_test_files"):
            keywords = {k.arg: k.value for k in node.keywords}
            pattern = keywords.get("pattern", node.args[0] if node.args else None)
            if isinstance(pattern, ast.Constant) and isinstance(pattern.value, str):
                exclude = set(_strings(keywords.get("exclude")) or ())
                return [n for n in names if fnmatch(n, pattern.value) and n not in exclude]
    return []


def suites(root: Path, files: list[tuple[str, Key]]) -> dict[str, tuple[str, str]]:
    """Each data file's (suite module, suite class); the first suite in path order wins."""
    by_folder: dict[str, dict[str, str]] = {}
    for path, _ in files:
        pure = PurePosixPath(path)
        by_folder.setdefault(str(pure.parent), {})[pure.name] = path
    found: dict[str, tuple[str, str]] = {}
    for module, kind, key in listing(root):
        if kind != "test" or SUITE_MARKER not in text_of(root / module, key):
            continue
        tree = _module(root, module, key)
        if tree is None:
            continue
        variables = {
            node.targets[0].id: node.value
            for node in tree.body
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
        }
        homes = _home(module, sorted(by_folder))
        names = sorted({name for folder in homes for name in by_folder[folder]})
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            for statement in node.body:
                if (
                    isinstance(statement, ast.Assign)
                    and len(statement.targets) == 1
                    and isinstance(statement.targets[0], ast.Name)
                    and statement.targets[0].id == "files"
                ):
                    for name in _resolve(statement.value, dict(variables), names):
                        folder = next((f for f in homes if name in by_folder[f]), None)
                        if folder is not None:
                            found.setdefault(by_folder[folder][name], (module, node.name))
    return found


@dataclass(frozen=True)
class FoundCase:
    path: str
    case: Case
    node: str | None  # the pytest node id, when the data file's suite is known

    @property
    def where(self) -> str:
        return f"{self.path}:{self.case.start}-{self.case.end}"


def node_id(suite: tuple[str, str] | None, path: str, case: Case) -> str | None:
    if suite is None:
        return None
    return f"{suite[0]}::{suite[1]}::{PurePosixPath(path).name}::{case.name}"


def matching_cases(root: Path, name: str) -> list[FoundCase]:
    """Cases whose name contains ``name``, or whose body uses it as a whole word."""
    files = data_files(root)
    if not files:
        return []
    word = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])")
    found_suites: dict[str, tuple[str, str]] | None = None
    found = []
    for path, key in files:
        text = text_of(root / path, key)
        if name not in text:
            continue
        lines = text.splitlines()
        for case in cases_of(root, path, key):
            body = "\n".join(lines[case.start : case.end])
            if name in case.name or word.search(body):
                if found_suites is None:
                    found_suites = suites(root, files)
                node = node_id(found_suites.get(path), path, case)
                found.append(FoundCase(path, case, node))
    return found


def case_counts(root: Path) -> tuple[int, int]:
    """(cases, files with at least one case) in the repository's data-driven test files."""
    counts = [len(cases_of(root, path, key)) for path, key in data_files(root)]
    return sum(counts), sum(1 for count in counts if count)

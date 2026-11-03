"""Which tests exercise a file or a symbol, read from the working tree.

A test is related to a file when it uses a name the file defines at module level: tests
usually import from a package, not from the module itself. It is related to a symbol when it
uses that name. Matching is by name, so the list is a strong hint, not a proof.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from repopilot.cases import (
    FoundCase,
    case_counts,
    cases_of,
    data_files,
    matching_cases,
    node_id,
    suites,
)
from repopilot.conventions import doctest_modules
from repopilot.index.files import inside
from repopilot.mcp_server import ToolError
from repopilot.symbols import facts_for, find_definitions, listing, text_of

MAX_LISTED = 30
MAX_IDS_IN_COMMAND = 20
SUITE = "python -m pytest"


def _repo_path(root: Path, target: str) -> str:
    rel = target.replace("\\", "/")
    pure = PurePosixPath(rel)
    if pure.is_absolute() or ".." in pure.parts or ":" in rel:
        raise ToolError(f"{target} is outside the repository: give a path relative to its root")
    file = inside(root, pure.as_posix())
    if file is None or not file.is_file():
        raise ToolError(f"{pure.as_posix()} isn't a file in the repository")
    return pure.as_posix()


def _is_path(target: str) -> bool:
    return "/" in target or "\\" in target or target.endswith(".py")


@dataclass
class Related:
    title: str
    empty: str  # what to say when no test is related
    found: list[tuple[int, str, list[str]]] = field(default_factory=list)  # score, id, names
    doctests: list[str] = field(default_factory=list)  # modules whose doctests are related
    files: list[str] = field(default_factory=list)  # whole test files to run instead of ids
    note: str = ""
    cases: list[FoundCase] = field(default_factory=list)  # data-driven cases (repopilot.cases)
    cases_title: str = ""
    cases_note: str = ""  # where the data-driven cases are, when none is listed


def pytest_args(related: Related, doctests_on: bool) -> list[str]:
    """What to pass to pytest to run the related tests, best first."""
    args = related.files or [test_id for _, test_id, _ in related.found[:MAX_IDS_IN_COMMAND]]
    return args + (related.doctests if doctests_on else [])


def related_tests(root: Path, target: str) -> str:
    return _render(find_related(root, target), doctest_modules(root))


def find_related(root: Path, target: str) -> Related:
    target = target.strip()
    if not target:
        raise ToolError("target must be a file path or a symbol name")
    files = listing(root)
    keys = {path: key for path, kind, key in files if kind == "test"}
    tests = list(keys)
    found: list[tuple[int, str, list[str]]] = []  # (score, test id, names used)
    doctests: list[str] = []
    cases_found: list[FoundCase] = []
    cases_title = cases_note = ""

    note = ""
    if _is_path(target):
        path = _repo_path(root, target)
        data = dict(data_files(root))
        if path in data:
            return _cases_in(root, path, data)
        facts = facts_for(root, path, "test" if path in tests else "code")
        if not facts.parses:
            raise ToolError(f"{path} doesn't parse as Python")
        if path in tests:
            ids = [(1, f"{path}::{test}", []) for test, _ in facts.tests]
            return Related(f"The tests in {path}:", f"No tests in {path}.", ids, files=[path])
        defs = facts.definitions
        top = {
            d.qualname for d in defs if "." not in d.qualname and not d.qualname.startswith("__")
        }
        members = {d.qualname.rsplit(".", 1)[1] for d in defs if "." in d.qualname}
        members = {name for name in members if not name.startswith("__")} - top
        if facts.module_doctest or any(d.has_doctest for d in defs):
            doctests.append(path)
        for test_path in tests:
            for test, used_list in facts_for(root, test_path, "test", keys[test_path]).tests:
                used = set(used_list)
                if used & top:
                    names = sorted(used & top) + sorted(used & members)
                    test_id = f"{test_path}::{test}"
                    found.append((2 * len(used & top) + len(used & members), test_id, names))
        title = f"Tests that use names defined in {path}:"
        empty = f"No test uses a name defined in {path}, matched by name."
        cases, case_files = case_counts(root)
        if cases:
            cases_note = (
                f"This repository also has {cases} data-driven test cases in {case_files} files "
                "(`[case name]` sections in *.test files). Data-driven cases can't be matched to "
                'a source file: search with kinds ["test"] finds them by behaviour, and '
                "related_tests with a case name gives the command that runs it."
            )
    else:
        leaf = target.split(".")[-1]
        defs = find_definitions(root, target, files)
        doctests = sorted({d.path for d in defs if d.has_doctest})
        for test_path in tests:
            if leaf not in text_of(root / test_path, keys[test_path]):
                continue  # a test that uses the name spells it out
            for test, used in facts_for(root, test_path, "test", keys[test_path]).tests:
                if leaf in used:
                    found.append((1, f"{test_path}::{test}", [leaf]))
        title = f"Tests that use `{leaf}`:"
        empty = f"No test uses `{target}`, matched by name."
        if defs:
            where = ", ".join(f"{d.path}:{d.start}-{d.end}" for d in defs[:3])
            modules = " or ".join(
                f'related_tests("{p}")' for p in sorted({d.path for d in defs})[:3]
            )
            note = f"It's defined at {where}. {modules} lists the tests of its module."
        cases_found = matching_cases(root, leaf)
        cases_title = f"Data-driven test cases that mention `{leaf}`:"

    found.sort(key=lambda item: -item[0])  # stable: file and line order within a score
    return Related(
        title,
        empty,
        found,
        doctests,
        note=note,
        cases=cases_found,
        cases_title=cases_title,
        cases_note=cases_note,
    )


def _cases_in(root: Path, path: str, data: dict) -> Related:
    file_suites = suites(root, list(data.items()))
    found = [
        FoundCase(path, case, node_id(file_suites.get(path), path, case))
        for case in cases_of(root, path, data[path])
    ]
    return Related(
        "",
        "" if found else f"No `[case name]` sections in {path}.",
        cases=found,
        cases_title=f"The data-driven test cases in {path}:",
    )


def _render(related: Related, doctests_on: bool) -> str:
    found = related.found
    if found:
        out = [related.title]
    elif related.empty:
        out = [related.empty] + ([related.note] if related.note else [])
    else:
        out = []
    for _, test_id, names in found[:MAX_LISTED]:
        out.append(f"- {test_id}" + (f"  ({', '.join(names)})" if names else ""))
    if len(found) > MAX_LISTED:
        out.append(f"- ... and {len(found) - MAX_LISTED} more")
    for path in related.doctests:
        if doctests_on:
            out.append(
                f"Doctests: {path} has doctests, which pytest runs here (--doctest-modules)."
            )
        else:
            out.append(f"Doctests: {path} has doctests: {SUITE} --doctest-modules {path}")
    if related.cases:
        out += ([""] if out else []) + [related.cases_title]
        for found_case in related.cases[:MAX_LISTED]:
            if found_case.node:
                out.append(f"- {found_case.node}  ({found_case.where})")
            else:
                out.append(f"- {found_case.where}  {found_case.case.name} (no suite found)")
        if len(related.cases) > MAX_LISTED:
            out.append(f"- ... and {len(related.cases) - MAX_LISTED} more")
    args = pytest_args(related, doctests_on)
    if args:
        out += ["", "Run them:", f"{SUITE} {' '.join(args)}"]
    nodes = [c.node for c in related.cases if c.node][:MAX_IDS_IN_COMMAND]
    if nodes:
        out += ["", "Run the cases:", f"{SUITE} {' '.join(nodes)}"]
    if related.cases_note:
        out += ["", related.cases_note]
    out += ["", f"The whole suite: {SUITE}"]
    return "\n".join(out)

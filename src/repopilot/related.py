"""Which tests exercise a file or a symbol, read from the working tree.

A test is related to a file when it uses a name the file defines at module level: tests
usually import from a package, not from the module itself. It is related to a symbol when it
uses that name. Matching is by name, so the list is a strong hint, not a proof.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from repopilot.conventions import doctest_modules
from repopilot.index.files import inside
from repopilot.mcp_server import ToolError
from repopilot.symbols import definitions, find_definitions, parse, python_files

MAX_LISTED = 30
MAX_IDS_IN_COMMAND = 20
SUITE = "python -m pytest"


def test_functions(path: str, tree: ast.Module) -> Iterator[tuple[str, ast.AST]]:
    """(pytest id, node) for each test function or method pytest collects by default."""
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("test"):
                yield f"{path}::{node.name}", node
        elif isinstance(node, ast.ClassDef) and _is_test_class(node):
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if member.name.startswith("test"):
                        yield f"{path}::{node.name}::{member.name}", member


def _is_test_class(node: ast.ClassDef) -> bool:
    bases = [b.attr if isinstance(b, ast.Attribute) else getattr(b, "id", "") for b in node.bases]
    return node.name.startswith("Test") or any(base.endswith("TestCase") for base in bases)


def used_names(node: ast.AST) -> set[str]:
    names = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            names.add(child.id)
        elif isinstance(child, ast.Attribute):
            names.add(child.attr)
        elif isinstance(child, ast.alias):
            names.add(child.asname or child.name.split(".")[-1])
    return names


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
    files = python_files(root)
    tests = [path for path, kind in files if kind == "test"]
    found: list[tuple[int, str, list[str]]] = []  # (score, test id, names used)
    doctests: list[str] = []

    note = ""
    if _is_path(target):
        path = _repo_path(root, target)
        tree, lines = parse(root / path)
        if tree is None:
            raise ToolError(f"{path} doesn't parse as Python")
        if path in tests:
            ids = [(1, test_id, []) for test_id, _ in test_functions(path, tree)]
            return Related(f"The tests in {path}:", f"No tests in {path}.", ids, files=[path])
        defs = definitions(path, tree, lines)
        top = {
            d.qualname for d in defs if "." not in d.qualname and not d.qualname.startswith("__")
        }
        members = {d.qualname.rsplit(".", 1)[1] for d in defs if "." in d.qualname}
        members = {name for name in members if not name.startswith("__")} - top
        module_doc = ast.get_docstring(tree) or ""
        if ">>>" in module_doc or any(d.has_doctest for d in defs):
            doctests.append(path)
        for test_path in tests:
            test_tree, _ = parse(root / test_path)
            for test_id, node in test_functions(test_path, test_tree) if test_tree else ():
                used = used_names(node)
                if used & top:
                    names = sorted(used & top) + sorted(used & members)
                    found.append((2 * len(used & top) + len(used & members), test_id, names))
        title = f"Tests that use names defined in {path}:"
        empty = f"No test uses a name defined in {path}, matched by name."
    else:
        leaf = target.split(".")[-1]
        defs = find_definitions(root, target)
        doctests = sorted({d.path for d in defs if d.has_doctest})
        for test_path in tests:
            test_tree, _ = parse(root / test_path)
            for test_id, node in test_functions(test_path, test_tree) if test_tree else ():
                if leaf in used_names(node):
                    found.append((1, test_id, [leaf]))
        title = f"Tests that use `{leaf}`:"
        empty = f"No test uses `{target}`, matched by name."
        if defs:
            where = ", ".join(f"{d.path}:{d.start}-{d.end}" for d in defs[:3])
            modules = " or ".join(
                f'related_tests("{p}")' for p in sorted({d.path for d in defs})[:3]
            )
            note = f"It's defined at {where}. {modules} lists the tests of its module."

    found.sort(key=lambda item: -item[0])  # stable: file and line order within a score
    return Related(title, empty, found, doctests, note=note)


def _render(related: Related, doctests_on: bool) -> str:
    found = related.found
    out = [related.title] if found else [related.empty] + ([related.note] if related.note else [])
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
    args = pytest_args(related, doctests_on)
    if args:
        out += ["", "Run them:", f"{SUITE} {' '.join(args)}"]
    out += ["", f"The whole suite: {SUITE}"]
    return "\n".join(out)

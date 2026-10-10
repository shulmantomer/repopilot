"""Python definitions and references for the live tools, read from the working tree.

The live tools parse files when they're called, not from the index, so their answers follow
Claude's edits. Parsed files are cached by modification time and size.
"""

from __future__ import annotations

import ast
import warnings
from dataclasses import dataclass
from pathlib import Path

from repopilot.index.files import select_files

MAX_REFERENCES = 50
_BLOCKS = (ast.If, ast.Try, ast.With)  # module- and class-level blocks that can hold definitions
_cache: dict[Path, tuple[tuple[int, int], ast.Module | None, list[str]]] = {}


def python_files(root: Path) -> list[tuple[str, str]]:
    """(path, kind) of the repository's Python files, tracked or new, for the live tools."""
    return [
        (path, kind)
        for path, kind in select_files(root, untracked=True)
        if kind in ("code", "test") and path.endswith(".py")
    ]


def parse(file: Path) -> tuple[ast.Module | None, list[str]]:
    """The file's syntax tree (None if it doesn't parse) and its lines."""
    stat = file.stat()
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _cache.get(file)
    if cached is not None and cached[0] == key:
        return cached[1], cached[2]
    source = file.read_bytes().decode("utf-8", errors="replace")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # old sources can have invalid escapes
            tree = ast.parse(source)
    except (SyntaxError, ValueError):
        tree = None
    _cache[file] = (key, tree, source.splitlines())
    return tree, source.splitlines()


def first_line(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


@dataclass(frozen=True)
class Definition:
    path: str
    qualname: str
    kind: str  # class, function, method or variable
    start: int  # decorators included
    end: int
    signature: str
    doc: str
    has_doctest: bool


def _signature(node: ast.AST, lines: list[str]) -> str:
    """The def or class line(s), up to the body."""
    last = max(node.lineno, node.body[0].lineno - 1) if node.body else node.lineno
    last = min(last, node.lineno + 5)
    return "\n".join(line.strip() for line in lines[node.lineno - 1 : last])


def _targets(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, (ast.Tuple, ast.List)):
        return [name for element in node.elts for name in _targets(element)]
    return []


def definitions(path: str, tree: ast.Module, lines: list[str]) -> list[Definition]:
    """Classes, functions, methods and module or class variables, with qualified names."""
    found: list[Definition] = []

    def visit(body: list[ast.stmt], prefix: str, in_class: bool) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                qualname = prefix + node.name
                if isinstance(node, ast.ClassDef):
                    kind = "class"
                else:
                    kind = "method" if in_class else "function"
                doc = ast.get_docstring(node) or ""
                start = min([node.lineno] + [d.lineno for d in node.decorator_list])
                found.append(
                    Definition(
                        path,
                        qualname,
                        kind,
                        start,
                        node.end_lineno,
                        _signature(node, lines),
                        first_line(doc),
                        ">>>" in doc,
                    )
                )
                if isinstance(node, ast.ClassDef):
                    visit(node.body, qualname + ".", True)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                text = lines[node.lineno - 1].strip()[:160]
                for target in targets:
                    for name in _targets(target):
                        found.append(
                            Definition(
                                path,
                                prefix + name,
                                "variable",
                                node.lineno,
                                node.end_lineno,
                                text,
                                "",
                                False,
                            )
                        )
            elif isinstance(node, _BLOCKS):
                for block in ("body", "orelse", "finalbody"):
                    visit(getattr(node, block, []), prefix, in_class)
                for handler in getattr(node, "handlers", []):
                    visit(handler.body, prefix, in_class)

    visit(tree.body, "", False)
    return found


def matches(definition: Definition, name: str) -> bool:
    """Whether a definition answers to ``name``: a plain, qualified or module-qualified name."""
    if definition.qualname == name or definition.qualname.endswith("." + name):
        return True
    if "." not in name:
        return False
    module = definition.path.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
    return f"{module}.{definition.qualname}".endswith(name)


@dataclass(frozen=True)
class Reference:
    path: str
    line: int
    text: str


def references(
    path: str, tree: ast.Module, lines: list[str], name: str, attributes_only: bool = False
) -> list[Reference]:
    """Lines that use ``name``: as a name, an attribute, or an import.

    Assignments to a plain name are left out: at module or class level they are definitions.
    With ``attributes_only``, plain names are left out too: a class member is used as
    ``obj.name``, and a bare ``name`` elsewhere is usually an unrelated local variable.
    """
    found: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == name:
            if not attributes_only and not isinstance(node.ctx, ast.Store):
                found.add(node.lineno)
        elif isinstance(node, ast.Attribute) and node.attr == name:
            found.add(node.end_lineno)  # the attribute's own line in a multi-line chain
        elif isinstance(node, ast.alias) and name in (node.asname, node.name.split(".")[-1]):
            found.add(node.lineno)
    return [Reference(path, line, lines[line - 1].strip()[:160]) for line in sorted(found)]


def find_definitions(root: Path, name: str) -> list[Definition]:
    found = []
    for path, _ in python_files(root):
        tree, lines = parse(root / path)
        if tree is not None:
            found += [d for d in definitions(path, tree, lines) if matches(d, name)]
    return found


def find_symbol(root: Path, name: str) -> str:
    name = name.strip()
    leaf = name.split(".")[-1]
    defs = find_definitions(root, name)
    members_only = bool(defs) and all("." in d.qualname for d in defs)
    refs: list[tuple[int, Reference]] = []
    for path, kind in python_files(root):
        tree, lines = parse(root / path)
        if tree is None:
            continue
        order = 0 if kind == "code" else 1  # code before tests
        found = references(path, tree, lines, leaf, attributes_only=members_only)
        refs += [(order, ref) for ref in found]
    refs.sort(key=lambda item: (item[0], item[1].path, item[1].line))

    out = []
    if defs:
        out.append(f"Definitions of `{name}`:")
        for d in defs:
            lines = f"{d.start}" if d.start == d.end else f"{d.start}-{d.end}"
            out.append(f"- {d.path}:{lines}  {d.kind} {d.qualname}")
            out += [f"    {line}" for line in d.signature.splitlines()]
            if d.doc:
                out.append(f"    {d.doc}")
    else:
        out.append(f"No definition of `{name}` found in the repository's Python files.")
    if refs:
        out.append("")
        how = "attribute uses, matched by name" if members_only else "matched by name"
        out.append(f"References to `{leaf}` ({len(refs)}, {how}):")
        out += [f"- {ref.path}:{ref.line}  {ref.text}" for _, ref in refs[:MAX_REFERENCES]]
        if len(refs) > MAX_REFERENCES:
            out.append(f"- ... and {len(refs) - MAX_REFERENCES} more")
    elif defs:
        out.append("")
        out.append(f"No references to `{leaf}` found.")
    return "\n".join(out)

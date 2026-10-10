"""Python files: one chunk per function, method and class header, with exact line ranges.

Ranges include decorators. A nested function stays inside its parent. A class gives a header
chunk (decorators, class line, docstring, attributes up to the first method) plus one chunk per
method. Top-level statements between definitions (imports, constants) form ``<module>``
chunks. A file that doesn't parse falls back to fixed line windows.
"""

from __future__ import annotations

import ast
import warnings

from repopilot.index.chunks import Chunk, make_chunk, trim_end

DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _start(node: ast.AST) -> int:
    return min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])


def _doc(node: ast.AST) -> str:
    text = (
        ast.get_docstring(node, clean=True)
        if isinstance(node, (*DEFS, ast.ClassDef, ast.Module))
        else None
    )
    return text.strip().splitlines()[0] if text and text.strip() else ""


def _windows(path: str, lines: list[str], kind: str, window: int) -> list[Chunk]:
    chunks = []
    for start in range(1, len(lines) + 1, window):
        end = trim_end(lines, start, min(start + window - 1, len(lines)))
        if end >= start:
            chunks.append(make_chunk(kind, path, lines, start, end, ""))
    return chunks


def _class_chunks(path, kind, lines, node: ast.ClassDef, prefix: str) -> list[Chunk]:
    name = prefix + node.name
    start = _start(node)
    members = [n for n in node.body if isinstance(n, (*DEFS, ast.ClassDef))]
    header_end = trim_end(lines, start, (_start(members[0]) - 1) if members else node.end_lineno)
    chunks = [make_chunk(kind, path, lines, start, header_end, name, _doc(node))]
    for member in members:
        if isinstance(member, ast.ClassDef):
            chunks += _class_chunks(path, kind, lines, member, name + ".")
        else:
            symbol = f"{name}.{member.name}"
            chunks.append(
                make_chunk(
                    kind, path, lines, _start(member), member.end_lineno, symbol, _doc(member)
                )
            )
    return chunks


def python_chunks(path: str, source: str, kind: str, window: int = 60) -> list[Chunk]:
    lines = source.splitlines()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # old sources can have invalid escapes
            tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return _windows(path, lines, kind, window)
    chunks: list[Chunk] = []
    run: list[ast.stmt] = []

    def flush() -> None:
        if not run:
            return
        start = 1 if not chunks else run[0].lineno
        end = trim_end(lines, start, run[-1].end_lineno)
        if end >= start:
            doc = _doc(tree) if start == 1 else ""
            chunks.append(make_chunk(kind, path, lines, start, end, "<module>", doc))
        run.clear()

    for node in tree.body:
        if isinstance(node, DEFS):
            flush()
            chunks.append(
                make_chunk(kind, path, lines, _start(node), node.end_lineno, node.name, _doc(node))
            )
        elif isinstance(node, ast.ClassDef):
            flush()
            chunks += _class_chunks(path, kind, lines, node, "")
        else:
            run.append(node)
    flush()
    return chunks

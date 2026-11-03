"""The repo-knowledge tools: their texts for Claude, argument checks, and output.

Every text here reaches Claude, so it stays repo-agnostic and short. The kit lint checks it
against every test task. Claude Code cuts the server instructions and each description at 2,048
characters.
"""

from __future__ import annotations

import gc
import threading
from collections.abc import Callable, Sequence
from pathlib import Path

from repopilot.conventions import conventions
from repopilot.index.chunks import KINDS, Chunk
from repopilot.index.files import inside
from repopilot.mcp_server import ToolError
from repopilot.related import related_tests
from repopilot.search.engine import Hit, SearchEngine
from repopilot.symbols import find_symbol

INSTRUCTIONS = """\
repo-knowledge knows this repository: its code, tests, docs, config files and git history. Use it \
to orient yourself before reading or changing code.

- search: find where a behaviour is implemented, documented, tested or changed. Takes a question \
or identifiers; returns ranked hits with citations (path:start-end, or commit <sha>) and snippets.
- find_symbol: where a function, class, method or constant is defined, and the lines that use it.
- related_tests: the tests that exercise a file or symbol, with a ready pytest command.
- get_conventions: how this project runs its tests, its Python versions, style settings and \
changelog format, with citations.

search reads an index of the last commit. A hit marked "changed since indexing" is in a file \
that has been edited since, so re-read it. The other tools read the files as they are now."""

SEARCH = """\
Search this repository's code, tests, docs, config and commit history by meaning and keywords. \
Use it first to find where a behaviour is implemented, documented, tested or changed, before \
reading files. Returns up to k ranked hits, each with a citation (path:start-end, or \
commit <sha>) and a snippet. Read the cited lines before editing them."""

FIND_SYMBOL = """\
Find where a Python function, class, method or constant is defined, with its signature and \
docstring, and every line that uses the name. Accepts a plain name (load_config), a method \
(Parser.parse) or a module-qualified name (pkg.module.load_config). References are matched by \
name, so other things with the same name can appear."""

RELATED_TESTS = """\
Find the tests that exercise a file or a symbol, best matches first, with a ready-to-run pytest \
command. When the project runs doctests, the command includes the module's doctests. In a \
project with data-driven tests ([case name] sections in *.test files), it also lists the cases \
that mention a name, with the pytest node ids that run them. Use it to run the right tests \
before and after a change. target is a path from the repository root (pkg/module.py), a name \
(function, Class or Class.method), or a case name."""

GET_CONVENTIONS = """\
Summarize how this repository works, quoted from its config files with citations: supported \
Python versions, how to run the tests (framework, configuration, options such as doctests), \
where the tests live, style and lint settings, the changelog's format, and the docs. Use it \
before writing code or tests that should match the project."""

DEFINITIONS = [
    {
        "name": "search",
        "description": SEARCH,
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "What to look for: a question, a behaviour, or identifiers.",
                },
                "kinds": {
                    "type": "array",
                    "items": {"type": "string", "enum": list(KINDS)},
                    "description": "Only return these kinds of hits.",
                },
                "k": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 20,
                    "description": "How many hits to return (default 8).",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "find_symbol",
        "description": FIND_SYMBOL,
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "A name, Class.method, or module-qualified name.",
                }
            },
            "required": ["name"],
        },
    },
    {
        "name": "related_tests",
        "description": RELATED_TESTS,
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {
                    "type": "string",
                    "description": "A file path from the repository root, or a symbol name.",
                }
            },
            "required": ["target"],
        },
    },
    {
        "name": "get_conventions",
        "description": GET_CONVENTIONS,
        "inputSchema": {"type": "object", "properties": {}},
    },
]

DEFAULT_K = 8
MAX_K = 20
SNIPPET_LINES = 8
LINE_WIDTH = 160


def _text(arguments: dict, key: str) -> str:
    value = arguments.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ToolError(f"{key} must be a non-empty string")
    return value.strip()


def _k(arguments: dict) -> int:
    value = arguments.get("k", DEFAULT_K)
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_K:
        raise ToolError(f"k must be a whole number from 1 to {MAX_K}")
    return value


def _kinds(arguments: dict) -> list[str] | None:
    value = arguments.get("kinds")
    if value is None:
        return None
    if not isinstance(value, list) or not value or any(kind not in KINDS for kind in value):
        raise ToolError(f"kinds must be a list drawn from: {', '.join(KINDS)}")
    return value


class Toolbox:
    instructions = INSTRUCTIONS

    def __init__(self, root: Path, load_engine: Callable[[], SearchEngine]) -> None:
        self.root = Path(root).resolve()
        self._load_engine = load_engine
        self._engine: SearchEngine | None = None
        self._lock = threading.Lock()

    def definitions(self) -> list[dict]:
        return DEFINITIONS

    def engine(self) -> SearchEngine:
        """The search engine, loaded on first use. A failed load is retried on the next call."""
        with self._lock:
            if self._engine is None:
                try:
                    self._engine = self._load_engine()
                except Exception as exc:
                    raise ToolError(f"the search index isn't available: {exc}") from exc
                # The engine is millions of long-lived objects; without this, every full
                # garbage collection rescans them, which made the other tools 3-5x slower on
                # a large repository.
                gc.freeze()
            return self._engine

    def preload(self) -> None:
        """Load the engine in the background, so the server answers the handshake at once."""

        def load() -> None:
            try:
                self.engine()
            except ToolError:
                pass  # reported on the first search

        threading.Thread(target=load, daemon=True).start()

    def call(self, name: str, arguments: dict) -> str:
        if name == "search":
            query, k, kinds = _text(arguments, "query"), _k(arguments), _kinds(arguments)
            engine = self.engine()
            return render_hits(query, engine.search(query, k=k, kinds=kinds), self.root)
        if name == "find_symbol":
            return find_symbol(self.root, _text(arguments, "name"))
        if name == "related_tests":
            return related_tests(self.root, _text(arguments, "target"))
        if name == "get_conventions":
            return conventions(self.root)
        raise KeyError(name)


def _current_lines(root: Path, path: str) -> list[str] | None:
    file = inside(root, path)
    try:
        return file.read_bytes().decode("utf-8", errors="replace").splitlines() if file else None
    except OSError:
        return None


def changed_since_indexing(root: Path, chunk: Chunk) -> bool:
    lines = _current_lines(root, chunk.path)
    if lines is None:
        return True
    return "\n".join(lines[chunk.start - 1 : chunk.end]) != chunk.body


def _commit_lines(hit: Hit) -> list[str]:
    chunk = hit.chunk
    lines = chunk.text.splitlines()[1:]
    date = next((line[6:] for line in lines if line.startswith("date: ")), "")
    files = next((line for line in lines if line.startswith("files: ")), "")
    body = [line for line in lines[1:] if not line.startswith(("date: ", "files: "))]
    out = [f"{hit.rank}. commit {chunk.symbol[:10]}  [commit] {date}  {chunk.doc}".rstrip()]
    out += [f"   {line[:LINE_WIDTH]}" for line in body[:3] if line.strip()]
    if files:
        out.append(f"   {files[:LINE_WIDTH]}")
    return out


def render_hits(query: str, hits: Sequence[Hit], root: Path) -> str:
    if not hits:
        return f'No results for "{query}". Try other words, or find_symbol for an exact name.'
    out = [f'{len(hits)} result{"" if len(hits) == 1 else "s"} for "{query}":']
    for hit in hits:
        chunk = hit.chunk
        if chunk.kind == "commit":
            out += _commit_lines(hit)
            continue
        head = f"{hit.rank}. {chunk.citation}  [{chunk.kind}]"
        if chunk.symbol:
            head += f" {chunk.symbol}"
        if changed_since_indexing(root, chunk):
            head += "  (changed since indexing: re-read the file)"
        out.append(head)
        body = chunk.body.splitlines()
        out += [f"   {line[:LINE_WIDTH]}" for line in body[:SNIPPET_LINES]]
        if len(body) > SNIPPET_LINES:
            out.append(f"   ... ({len(body) - SNIPPET_LINES} more lines)")
    return "\n".join(out)

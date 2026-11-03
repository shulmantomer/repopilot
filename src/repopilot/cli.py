"""python -m repopilot: build an index, search it, or serve the repo-knowledge MCP server.

``serve`` speaks MCP over stdin and stdout, so it never prints anything else there. Warnings go
to stderr, which Claude Code keeps in its MCP logs.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path

from repopilot.gitutil import git
from repopilot.index.chunks import KINDS
from repopilot.index.store import Index, build_index, load_index, save_index
from repopilot.mcp_server import Server, serve
from repopilot.search.engine import MODES, SearchConfig, SearchEngine
from repopilot.symbols import save_facts, use_saved_facts
from repopilot.tools import Toolbox, render_hits

DEFAULT_MODE = "bm25"  # ADR-013


def _warn(text: str) -> None:
    print(f"repo-knowledge: {text}", file=sys.stderr)


def _load(root: Path, index_dir: Path | None) -> Index:
    if index_dir is not None:
        index = load_index(index_dir)
        head = git(root, "rev-parse", "HEAD").strip()
        if index.head != head:
            _warn(f"the index is of {index.head[:12]}, but HEAD is {head[:12]}")
        return index
    return build_index(root)


def engine_loader(
    root: Path, index_dir: Path | None, mode: str, model_cache: Path | None
) -> Callable[[], SearchEngine]:
    """Loads the index and, for a dense mode, the query embedder; falls back to BM25 offline."""

    def load() -> SearchEngine:
        index = _load(root, index_dir)
        if mode == "bm25":
            return SearchEngine(index, SearchConfig(mode=mode))
        if index.vectors is None or index.model is None:
            _warn(f"the index has no vectors, so {mode} falls back to bm25")
            return SearchEngine(index, SearchConfig(mode="bm25"))
        try:
            from repopilot.search.dense import FastEmbedEmbedder

            embedder = FastEmbedEmbedder(index.model, model_cache, local_files_only=True)
        except Exception as exc:  # no fastembed, or the model isn't in the cache
            _warn(f"dense retrieval is unavailable ({exc}), so {mode} falls back to bm25")
            return SearchEngine(index, SearchConfig(mode="bm25"))
        return SearchEngine(index, SearchConfig(mode=mode), embedder)

    return load


def _logger(path: str | None) -> Callable[[dict], None] | None:
    if not path:
        return None

    def log(entry: dict) -> None:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")

    return log


def cmd_index(args) -> int:
    root = repository(args.root)
    started = time.monotonic()
    index = build_index(root)
    if args.dense:
        from repopilot.search.dense import add_vectors, load_embedder

        index = add_vectors(index, load_embedder(cache_dir=args.model_cache))
    save_index(index, args.out)
    files = save_facts(root, args.out)
    counts = ", ".join(f"{count} {kind}" for kind, count in sorted(index.counts().items()))
    seconds = time.monotonic() - started
    print(
        f"indexed {index.head[:12]}: {len(index.chunks)} chunks ({counts}) and the symbols of "
        f"{files} Python files in {seconds:.1f} s"
    )
    print(f"saved to {args.out}")
    return 0


def repository(root: Path | None) -> Path:
    """The repository's top level: from --root, else CLAUDE_PROJECT_DIR, else the current folder."""
    start = root or Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".")
    return Path(git(start.resolve(), "rev-parse", "--show-toplevel").strip()).resolve()


def cmd_search(args) -> int:
    root = repository(args.root)
    engine = engine_loader(root, args.index, args.mode, args.model_cache)()
    hits = engine.search(args.query, k=args.k, kinds=args.kinds)
    print(render_hits(args.query, hits, root))
    return 0


def cmd_serve(args) -> int:
    try:
        root = repository(args.root)
        git(root, "rev-parse", "HEAD")
    except Exception as exc:
        _warn(f"no git repository with a commit to serve: {exc}")
        return 2
    if args.index is not None:
        use_saved_facts(args.index)
    toolbox = Toolbox(root, engine_loader(root, args.index, args.mode, args.model_cache))
    toolbox.preload()
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    serve(
        Server(toolbox, _logger(args.log or os.environ.get("REPOPILOT_MCP_LOG"))),
        sys.stdin,
        sys.stdout,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m repopilot", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def common(sub: argparse.ArgumentParser) -> None:
        sub.add_argument(
            "--root", type=Path, help="the repository (default: CLAUDE_PROJECT_DIR, else here)"
        )
        sub.add_argument("--model-cache", type=Path, help="fastembed's model folder")

    index = commands.add_parser("index", help="build and save an index of a repository")
    common(index)
    index.add_argument("--out", type=Path, required=True, help="where to save the index")
    index.add_argument("--dense", action="store_true", help="add vectors (the dense extra)")
    index.set_defaults(run=cmd_index)

    search = commands.add_parser("search", help="search a repository from the command line")
    common(search)
    search.add_argument("query")
    search.add_argument("--index", type=Path, help="a saved index; built in memory if left out")
    search.add_argument("--mode", choices=MODES, default=DEFAULT_MODE)
    search.add_argument("-k", type=int, default=8)
    search.add_argument("--kinds", nargs="+", choices=KINDS)
    search.set_defaults(run=cmd_search)

    server = commands.add_parser("serve", help="serve the repo-knowledge MCP server on stdio")
    common(server)
    server.add_argument("--index", type=Path, help="a saved index; built in memory if left out")
    server.add_argument("--mode", choices=MODES, default=DEFAULT_MODE)
    server.add_argument("--log", help="append a JSON line per request (or REPOPILOT_MCP_LOG)")
    server.set_defaults(run=cmd_serve)

    args = parser.parse_args(argv)
    return args.run(args)

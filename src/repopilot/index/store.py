"""Build an index of a repository at its HEAD, and save or load it.

On disk: ``manifest.json``, ``chunks.jsonl`` and, when dense retrieval is set up,
``vectors.bin`` (float32, row-major). Standard library only.
"""

from __future__ import annotations

import json
from array import array
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from repopilot import __version__
from repopilot.gitutil import git
from repopilot.index.chunks import Chunk
from repopilot.index.code import python_chunks
from repopilot.index.docs import config_chunks, doc_chunks
from repopilot.index.files import MAX_BYTES, select_files
from repopilot.index.history import commit_chunks

FORMAT = 1


@dataclass(frozen=True)
class Index:
    head: str
    chunks: tuple[Chunk, ...]
    vectors: tuple[tuple[float, ...], ...] | None = None
    model: str | None = None

    def counts(self) -> dict[str, int]:
        return dict(Counter(chunk.kind for chunk in self.chunks))


def build_index(root: Path, max_bytes: int = MAX_BYTES) -> Index:
    root = Path(root)
    head = git(root, "rev-parse", "HEAD").strip()
    chunks: list[Chunk] = []
    for path, kind in select_files(root, max_bytes):
        text = (root / path).read_bytes().decode("utf-8", errors="replace")
        if kind in ("code", "test"):
            chunks += python_chunks(path, text, kind)
        elif kind == "doc":
            chunks += doc_chunks(path, text)
        else:
            chunks += config_chunks(path, text)
    chunks += commit_chunks(root)
    return Index(head=head, chunks=tuple(chunks))


def save_index(index: Index, directory: Path) -> Path:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    lines = "".join(json.dumps(asdict(chunk), ensure_ascii=False) + "\n" for chunk in index.chunks)
    (directory / "chunks.jsonl").write_bytes(lines.encode("utf-8"))
    dims = len(index.vectors[0]) if index.vectors else 0
    if index.vectors:
        flat = array("f", (value for row in index.vectors for value in row))
        (directory / "vectors.bin").write_bytes(flat.tobytes())
    manifest = {
        "format": FORMAT,
        "kit_version": __version__,
        "head": index.head,
        "counts": index.counts(),
        "model": index.model,
        "dims": dims,
    }
    (directory / "manifest.json").write_bytes(json.dumps(manifest, indent=2).encode("utf-8"))
    return directory


def load_index(directory: Path) -> Index:
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("format") != FORMAT:
        raise ValueError(f"index format {manifest.get('format')} isn't supported")
    raw = (directory / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
    chunks = tuple(Chunk(**json.loads(line)) for line in raw if line)
    vectors = None
    if manifest.get("dims"):
        flat = array("f")
        flat.frombytes((directory / "vectors.bin").read_bytes())
        dims = manifest["dims"]
        vectors = tuple(tuple(flat[i : i + dims]) for i in range(0, len(flat), dims))
    return Index(manifest["head"], chunks, vectors, manifest.get("model"))

"""The unit of retrieval: a span of one file, or one commit."""

from __future__ import annotations

from dataclasses import dataclass

KINDS = ("code", "test", "doc", "config", "commit")


@dataclass(frozen=True)
class Chunk:
    id: str
    kind: str
    path: str  # "" for commits
    start: int  # 1-based, inclusive; 0 for commits
    end: int
    symbol: str  # qualified name, heading, config section, or the commit SHA
    text: str  # what retrieval reads: a "# path symbol" header line, then the content
    doc: str = ""  # a one-line summary: docstring, heading or commit subject

    @property
    def citation(self) -> str:
        if self.kind == "commit":
            return f"commit {self.symbol[:10]}"
        return f"{self.path}:{self.start}-{self.end}"

    @property
    def body(self) -> str:
        """The content without the header line."""
        return self.text.split("\n", 1)[1] if "\n" in self.text else ""


def make_chunk(
    kind: str, path: str, lines: list[str], start: int, end: int, symbol: str, doc: str = ""
) -> Chunk:
    content = "\n".join(lines[start - 1 : end])
    return Chunk(
        id=f"{path}:{start}-{end}",
        kind=kind,
        path=path,
        start=start,
        end=end,
        symbol=symbol,
        text=f"# {path} {symbol}".rstrip() + "\n" + content,
        doc=doc,
    )


def trim_end(lines: list[str], start: int, end: int) -> int:
    """Move ``end`` back over blank lines; the result is below ``start`` if all are blank."""
    while end >= start and not lines[end - 1].strip():
        end -= 1
    return end


def sections(
    kind: str, path: str, lines: list[str], starts: list[tuple[int, str]], doc_of=None
) -> list[Chunk]:
    """Chunks from each (start line, symbol) to the line before the next start.

    Text before the first start becomes a chunk with an empty symbol.
    """
    chunks = []
    bounds = sorted(starts)
    if not bounds or bounds[0][0] > 1:
        bounds.insert(0, (1, ""))
    for number, (start, symbol) in enumerate(bounds):
        stop = bounds[number + 1][0] - 1 if number + 1 < len(bounds) else len(lines)
        end = trim_end(lines, start, stop)
        if end >= start:
            doc = doc_of(symbol) if doc_of else symbol
            chunks.append(make_chunk(kind, path, lines, start, end, symbol, doc))
    return chunks

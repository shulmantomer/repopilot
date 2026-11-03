"""Okapi BM25 (Robertson and Zaragoza, 2009) with Lucene's always-positive IDF.

score(d, q) = sum over query terms t of idf(t) * tf(t, d) * (k1 + 1)
                                       / (tf(t, d) + k1 * (1 - b + b * |d| / avgdl))
idf(t) = ln(1 + (N - df(t) + 0.5) / (df(t) + 0.5))

The postings are flat arrays, so an index can save them at build time and a server can load
them in a fraction of the time it takes to tokenize every chunk again. Scores are computed in
the same order with the same arithmetic either way, so they are identical.
"""

from __future__ import annotations

import json
import math
from array import array
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

_TYPE = "I"  # unsigned 32-bit: document numbers, term frequencies and lengths all fit
_ARRAYS = ("lengths", "offsets", "docs", "tfs")


@dataclass(frozen=True)
class BM25Statistics:
    """Each document's length, and each term's postings: ``docs``/``tfs`` from ``offsets[t]``."""

    terms: tuple[str, ...]
    lengths: array
    offsets: array  # len(terms) + 1 entries
    docs: array
    tfs: array

    def save(self, directory: Path) -> None:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        text = json.dumps(list(self.terms), ensure_ascii=False)
        (directory / "bm25-terms.json").write_bytes(text.encode("utf-8"))
        for name in _ARRAYS:
            (directory / f"bm25-{name}.bin").write_bytes(getattr(self, name).tobytes())

    @classmethod
    def load(cls, directory: Path) -> BM25Statistics:
        directory = Path(directory)
        terms = json.loads((directory / "bm25-terms.json").read_text(encoding="utf-8"))
        arrays = {}
        for name in _ARRAYS:
            values = array(_TYPE)
            values.frombytes((directory / f"bm25-{name}.bin").read_bytes())
            arrays[name] = values
        return cls(tuple(terms), **arrays)

    @classmethod
    def exists(cls, directory: Path) -> bool:
        return (Path(directory) / "bm25-terms.json").exists()


def _flatten(docs: Sequence[Sequence[str]]) -> BM25Statistics:
    if array(_TYPE).itemsize != 4:
        raise RuntimeError(f"array typecode {_TYPE!r} isn't 32-bit on this platform")
    postings: dict[str, list[tuple[int, int]]] = {}
    for index, doc in enumerate(docs):
        for term, tf in Counter(doc).items():
            postings.setdefault(term, []).append((index, tf))
    offsets, flat_docs, flat_tfs = array(_TYPE, [0]), array(_TYPE), array(_TYPE)
    for posts in postings.values():
        flat_docs.extend(doc for doc, _ in posts)
        flat_tfs.extend(tf for _, tf in posts)
        offsets.append(len(flat_docs))
    lengths = array(_TYPE, (len(doc) for doc in docs))
    return BM25Statistics(tuple(postings), lengths, offsets, flat_docs, flat_tfs)


class BM25:
    def __init__(self, docs: Sequence[Sequence[str]], k1: float = 1.2, b: float = 0.75) -> None:
        self._setup(_flatten(docs), k1, b)

    @classmethod
    def from_statistics(cls, stats: BM25Statistics, k1: float = 1.2, b: float = 0.75) -> BM25:
        bm25 = cls.__new__(cls)
        bm25._setup(stats, k1, b)
        return bm25

    def _setup(self, stats: BM25Statistics, k1: float, b: float) -> None:
        self.k1, self.b = k1, b
        self._stats = stats
        self.lengths = stats.lengths
        total = sum(self.lengths)
        self.avgdl = (total / len(self.lengths)) if len(self.lengths) and total else 1.0
        self._term_ids = {term: i for i, term in enumerate(stats.terms)}

    def statistics(self) -> BM25Statistics:
        return self._stats

    def _idf(self, df: int) -> float:
        n = len(self.lengths)
        return math.log(1 + (n - df + 0.5) / (df + 0.5))

    def scores(self, query: Sequence[str]) -> dict[int, float]:
        stats = self._stats
        scores: dict[int, float] = {}
        for term in dict.fromkeys(query):  # each distinct query term once, in order
            term_id = self._term_ids.get(term)
            if term_id is None:
                continue
            start, end = stats.offsets[term_id], stats.offsets[term_id + 1]
            idf = self._idf(end - start)
            for doc, tf in zip(stats.docs[start:end], stats.tfs[start:end], strict=True):
                norm = self.k1 * (1 - self.b + self.b * self.lengths[doc] / self.avgdl)
                scores[doc] = scores.get(doc, 0.0) + idf * tf * (self.k1 + 1) / (tf + norm)
        return scores

    def top(self, query: Sequence[str], k: int) -> list[tuple[int, float]]:
        """The ``k`` best documents with a positive score; ties go to the earlier document."""
        ranked = sorted(self.scores(query).items(), key=lambda item: (-item[1], item[0]))
        return [(doc, score) for doc, score in ranked if score > 0][:k]

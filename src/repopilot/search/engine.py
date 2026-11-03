"""Search an index: BM25, dense cosine similarity, or both fused with RRF (optionally MMR)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from repopilot.index.chunks import Chunk
from repopilot.index.store import Index
from repopilot.search.bm25 import BM25
from repopilot.search.fuse import mmr, per_file_cap, rrf
from repopilot.search.tokenize import tokenize

MODES = ("bm25", "dense", "hybrid", "hybrid-mmr")


@dataclass(frozen=True)
class SearchConfig:
    mode: str = "bm25"
    depth: int = 50  # candidates taken from each ranker
    rrf_k: int = 60
    mmr_lambda: float = 0.7
    per_file: int | None = None


@dataclass(frozen=True)
class Hit:
    rank: int
    score: float
    chunk: Chunk


def _normalize(vector: Sequence[float]) -> tuple[float, ...]:
    norm = math.sqrt(sum(value * value for value in vector))
    return tuple(value / norm for value in vector) if norm else tuple(0.0 for _ in vector)


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def mmr_rerank(
    fused: list[tuple[int, float]],
    vectors: Sequence[Sequence[float]],
    lambda_: float,
    rrf_k: int,
    rankers: int,
) -> list[tuple[int, float]]:
    """Reorder fused results with MMR, keeping their RRF scores.

    MMR weighs relevance against cosine similarity, so RRF scores are divided by their maximum,
    ``rankers / (rrf_k + 1)``, to bring them into [0, 1] as well. Raw, they are at most 2/61 and
    the similarity term would swamp them.
    """
    scores = dict(fused)
    top = rankers / (rrf_k + 1)
    order = mmr(
        [i for i, _ in fused],
        {i: score / top for i, score in fused},
        lambda a, b: _dot(vectors[a], vectors[b]),
        lambda_,
        k=len(fused),
    )
    return [(i, scores[i]) for i in order]


class SearchEngine:
    def __init__(self, index: Index, config: SearchConfig | None = None, embedder=None) -> None:
        self.index = index
        self.config = config or SearchConfig()
        if self.config.mode not in MODES:
            raise ValueError(f"unknown mode {self.config.mode!r}; expected one of {MODES}")
        if self.config.mode != "bm25" and embedder is None:
            raise ValueError(f"mode {self.config.mode!r} needs an embedder")
        self.embedder = embedder
        if index.bm25 is not None:
            self.bm25 = BM25.from_statistics(index.bm25)
        else:
            self.bm25 = BM25([tokenize(chunk.text) for chunk in index.chunks])
        self._vectors: list[tuple[float, ...]] | None = None

    def vectors(self) -> list[tuple[float, ...]]:
        if self._vectors is None:
            raw = self.index.vectors
            if raw is None:
                raw = self.embedder.embed([chunk.text for chunk in self.index.chunks])
            self._vectors = [_normalize(vector) for vector in raw]
        return self._vectors

    def _embed_query(self, query: str) -> tuple[float, ...]:
        embed_query = getattr(self.embedder, "embed_query", None)
        vector = embed_query(query) if embed_query else self.embedder.embed([query])[0]
        return _normalize(vector)

    def _dense(self, query: str) -> list[tuple[int, float]]:
        q = self._embed_query(query)
        scored = [(i, _dot(q, vector)) for i, vector in enumerate(self.vectors())]
        return sorted((s for s in scored if s[1] > 0), key=lambda s: (-s[1], s[0]))

    def search(self, query: str, k: int = 8, kinds: Sequence[str] | None = None) -> list[Hit]:
        chunks = self.index.chunks
        allowed = set(kinds) if kinds else None

        def keep(ranked: list[tuple[int, float]]) -> list[tuple[int, float]]:
            kept = [(i, s) for i, s in ranked if allowed is None or chunks[i].kind in allowed]
            return kept[: self.config.depth]

        mode = self.config.mode
        lexical = keep(self.bm25.top(tokenize(query), k=len(chunks))) if mode != "dense" else []
        dense = keep(self._dense(query)) if mode != "bm25" else []
        if mode == "bm25":
            ranked = lexical
        elif mode == "dense":
            ranked = dense
        else:
            rankings = [[i for i, _ in lexical], [i for i, _ in dense]]
            ranked = rrf(rankings, k=self.config.rrf_k)
            if mode == "hybrid-mmr":
                ranked = mmr_rerank(
                    ranked,
                    self.vectors(),
                    self.config.mmr_lambda,
                    self.config.rrf_k,
                    rankers=len(rankings),
                )
        if self.config.per_file:
            scores = dict(ranked)
            capped = per_file_cap(
                [i for i, _ in ranked], lambda i: chunks[i].path, self.config.per_file
            )
            ranked = [(i, scores[i]) for i in capped]
        return [Hit(rank, score, chunks[i]) for rank, (i, score) in enumerate(ranked[:k], 1)]

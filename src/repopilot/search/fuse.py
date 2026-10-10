"""Combining and diversifying rankings.

* Reciprocal Rank Fusion (Cormack, Clarke and Buettcher, 2009): score(d) = sum over rankings of
  1 / (k + rank(d)), with 1-based ranks and k = 60 by default.
* Maximal Marginal Relevance (Carbonell and Goldstein, 1998): repeatedly pick the candidate
  that maximises lambda * relevance - (1 - lambda) * (its highest similarity to those picked).
* A per-file cap keeps one file from filling the results.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence


def rrf(rankings: Iterable[Sequence[Hashable]], k: int = 60) -> list[tuple[Hashable, float]]:
    scores: dict[Hashable, float] = {}
    order: dict[Hashable, int] = {}
    for ranking in rankings:
        for rank, doc in enumerate(ranking, 1):
            scores[doc] = scores.get(doc, 0.0) + 1 / (k + rank)
            order.setdefault(doc, len(order))
    return sorted(scores.items(), key=lambda item: (-item[1], order[item[0]]))


def mmr(
    candidates: Sequence[Hashable],
    relevance: Mapping[Hashable, float],
    similarity: Callable[[Hashable, Hashable], float],
    lambda_: float,
    k: int,
) -> list[Hashable]:
    picked: list[Hashable] = []
    pool = list(candidates)
    while pool and len(picked) < k:

        def value(doc: Hashable) -> float:
            redundancy = max((similarity(doc, other) for other in picked), default=0.0)
            return lambda_ * relevance[doc] - (1 - lambda_) * redundancy

        best = max(pool, key=lambda doc: (value(doc), -pool.index(doc)))
        picked.append(best)
        pool.remove(best)
    return picked


def per_file_cap(
    ranked: Sequence[Hashable], path_of: Callable[[Hashable], str], cap: int
) -> list[Hashable]:
    kept, seen = [], {}
    for doc in ranked:
        path = path_of(doc)
        if path and seen.get(path, 0) >= cap:
            continue
        seen[path] = seen.get(path, 0) + 1
        kept.append(doc)
    return kept

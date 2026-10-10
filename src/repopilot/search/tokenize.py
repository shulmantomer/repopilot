"""A code-aware tokenizer for BM25.

Each identifier yields its lowercased whole form and its parts: ``iter_hosts`` gives
``iter_hosts``, ``iter`` and ``hosts``; ``IPNetwork`` gives ``ipnetwork``, ``ip`` and
``network``. Each word also yields a light stem (``merged`` and ``merges`` both reach
``merg``), so a question's wording meets the code's. Common English words are dropped.
"""

from __future__ import annotations

import re

_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+")
_CAMEL = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")
STOP_WORDS = frozenset(
    """a an and are as at be by can do does for from has have how i if in into is it its
    me my of on or that the this to was what when where which who why will with you your
    self""".split()
)


def stem(word: str) -> str:
    """Strip one common English inflection, then a final ``e`` (a light Porter-like stem)."""
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            if suffix == "s" and word.endswith("ss"):
                continue
            word = word[: -len(suffix)]
            break
    if word.endswith("e") and len(word) > 3:
        word = word[:-1]
    return word


def _parts(identifier: str) -> list[str]:
    pieces = []
    for piece in identifier.split("_"):
        pieces.extend(_CAMEL.findall(piece))
    return [piece.lower() for piece in pieces]


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for match in _WORD.finditer(text):
        word = match.group(0)
        if word.isdigit():
            tokens.append(word)
            continue
        whole = word.lower().strip("_")
        candidates = [whole] + [p for p in _parts(word) if p != whole]
        for token in candidates:
            if len(token) < 2 or token in STOP_WORDS:
                continue
            tokens.append(token)
            stemmed = stem(token)
            if stemmed != token:
                tokens.append(stemmed)
    return tokens

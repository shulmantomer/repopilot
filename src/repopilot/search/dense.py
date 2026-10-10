"""Dense embeddings for hybrid retrieval, through fastembed (the optional "dense" extra).

The default model is BAAI/bge-small-en-v1.5: 384 dimensions, input truncated at 512 tokens, small
enough for a CPU. fastembed 0.8.1 downloads a quantized ONNX port of it on first use into
``cache_dir``.

fastembed embeds queries exactly like passages for this model, so the query instruction its model
card recommends for short queries against longer passages is added here. Passages never get one.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from repopilot.index.store import Index

DEFAULT_MODEL = "BAAI/bge-small-en-v1.5"

# Passages per batch. fastembed's default, 256 sequences of up to 512 tokens, took 4.6 GB of
# memory on the dev laptop.
BATCH_SIZE = 32

# The query instruction from each model's card; a model that isn't listed gets none.
QUERY_INSTRUCTIONS = {
    "BAAI/bge-small-en-v1.5": "Represent this sentence for searching relevant passages: ",
}


class FastEmbedEmbedder:
    def __init__(
        self,
        model_name: str = DEFAULT_MODEL,
        cache_dir: Path | None = None,
        model=None,
        local_files_only: bool = False,
    ):
        if model is None:
            from fastembed import TextEmbedding  # optional dependency: the "dense" extra

            model = TextEmbedding(
                model_name=model_name,
                cache_dir=str(cache_dir) if cache_dir else None,
                local_files_only=local_files_only,  # True: never download
            )
        self.model = model
        self.model_name = model_name
        self.query_instruction = QUERY_INSTRUCTIONS.get(model_name, "")

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors = self.model.embed(list(texts), batch_size=BATCH_SIZE)
        return [[float(value) for value in vector] for vector in vectors]

    def embed_query(self, text: str) -> list[float]:
        vectors = self.model.query_embed(self.query_instruction + text)
        return [float(value) for value in next(iter(vectors))]


def load_embedder(model_name: str = DEFAULT_MODEL, cache_dir: Path | None = None):
    return FastEmbedEmbedder(model_name, cache_dir)


def add_vectors(index: Index, embedder: FastEmbedEmbedder) -> Index:
    """The index with one document vector per chunk, from ``embedder``."""
    vectors = embedder.embed([chunk.text for chunk in index.chunks])
    return replace(index, vectors=tuple(tuple(v) for v in vectors), model=embedder.model_name)

import os
from pathlib import Path

import pytest

from repopilot.index.chunks import Chunk
from repopilot.index.store import Index, load_index, save_index
from repopilot.search.dense import DEFAULT_MODEL, FastEmbedEmbedder, add_vectors

BGE_INSTRUCTION = "Represent this sentence for searching relevant passages: "


class FakeTextEmbedding:
    """Stands in for fastembed's TextEmbedding: generators of vectors, a separate query path."""

    def __init__(self):
        self.documents = []
        self.queries = []
        self.batch_sizes = []

    def embed(self, documents, batch_size=256):
        self.batch_sizes.append(batch_size)
        for text in documents:
            self.documents.append(text)
            yield [float(len(text)), 1.0]

    def query_embed(self, query):
        self.queries.append(query)
        yield [0.5, 0.25]


INDEX = Index(
    head="0" * 40,
    chunks=(
        Chunk("a:1-1", "code", "a.py", 1, 1, "f", "# a.py f\nabc"),
        Chunk("b:1-1", "doc", "b.md", 1, 1, "B", "# b.md B\nlonger text"),
    ),
)


def test_the_embedder_turns_fastembed_output_into_plain_lists():
    model = FakeTextEmbedding()
    embedder = FastEmbedEmbedder(model=model)

    assert embedder.embed(["ab", "abcd"]) == [[2.0, 1.0], [4.0, 1.0]]
    assert embedder.embed_query("where?") == [0.5, 0.25]
    assert len(model.queries) == 1  # queries go through the model's query path
    assert embedder.model_name == DEFAULT_MODEL


def test_bge_queries_get_the_model_cards_instruction_and_passages_get_none():
    model = FakeTextEmbedding()
    embedder = FastEmbedEmbedder(model=model)

    embedder.embed(["def merge(nets): ..."])
    embedder.embed_query("how are networks merged?")

    assert model.documents == ["def merge(nets): ..."]
    assert model.queries == [BGE_INSTRUCTION + "how are networks merged?"]


def test_the_model_can_be_loaded_from_the_cache_only(monkeypatch):
    fastembed = pytest.importorskip("fastembed")
    seen = {}

    class Recorder:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    monkeypatch.setattr(fastembed, "TextEmbedding", Recorder)

    FastEmbedEmbedder(cache_dir=Path("models"), local_files_only=True)

    assert seen["local_files_only"] is True and seen["cache_dir"] == "models"


def test_passages_are_embedded_in_small_batches_to_bound_memory():
    model = FakeTextEmbedding()

    FastEmbedEmbedder(model=model).embed(["a", "b"])

    # fastembed's default of 256 sequences of up to 512 tokens took 4.6 GB on the dev laptop.
    assert model.batch_sizes == [32]


def test_a_model_without_a_known_instruction_embeds_queries_as_they_are():
    model = FakeTextEmbedding()

    FastEmbedEmbedder("example/other-model", model=model).embed_query("merge networks")

    assert model.queries == ["merge networks"]


def test_vectors_are_added_to_an_index_and_survive_a_round_trip(tmp_path):
    index = add_vectors(INDEX, FastEmbedEmbedder(model=FakeTextEmbedding()))

    loaded = load_index(save_index(index, tmp_path / "index"))

    assert index.model == DEFAULT_MODEL and len(index.vectors) == 2
    assert loaded.model == DEFAULT_MODEL
    assert [list(v) for v in loaded.vectors] == [pytest.approx(list(v)) for v in index.vectors]


@pytest.mark.network
def test_the_real_model_embeds_text(tmp_path):
    pytest.importorskip("fastembed")
    cache = os.environ.get("REPOPILOT_MODEL_CACHE")  # reuse a download if there is one
    embedder = FastEmbedEmbedder(cache_dir=Path(cache) if cache else tmp_path / "models")

    vectors = embedder.embed(["IP address sets", "merge CIDR networks"])

    assert len(vectors) == 2 and len(vectors[0]) == 384

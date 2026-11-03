import dataclasses
import math

import pytest

from repopilot.index.chunks import Chunk
from repopilot.index.store import Index, bm25_statistics, load_index, save_index
from repopilot.search.bm25 import BM25, BM25Statistics
from repopilot.search.engine import SearchConfig, SearchEngine, mmr_rerank
from repopilot.search.fuse import mmr, per_file_cap, rrf
from repopilot.search.tokenize import tokenize


def test_tokenize_splits_identifiers_and_keeps_the_whole_name():
    tokens = tokenize("IPNetwork.iter_hosts() calls cidr_merge in getHTTPResponse 2001")

    assert {"ipnetwork", "ip", "network", "iter_hosts", "iter", "hosts"} <= set(tokens)
    assert {"cidr_merge", "cidr", "merge", "gethttpresponse", "http", "response"} <= set(tokens)
    assert "2001" in tokens
    assert "in" not in tokens  # stop word


def test_tokenize_adds_a_light_stem_so_inflections_meet():
    assert {"merg", "network"} <= set(tokenize("merged networks"))
    assert set(tokenize("merge")) & set(tokenize("merging")) & set(tokenize("merges"))
    assert "address" in tokenize("addresses") and "address" in tokenize("address")


def test_bm25_matches_a_hand_computed_score():
    docs = [["a", "b"], ["a", "a", "c"], ["c"]]
    bm25 = BM25(docs, k1=1.2, b=0.75)

    # idf(a) = ln(1 + (3 - 2 + 0.5) / (2 + 0.5)); doc 1 has tf 2 and length 3, avgdl 2.
    idf = math.log(1 + 1.5 / 2.5)
    norm = 1.2 * (1 - 0.75 + 0.75 * 3 / 2)
    expected = idf * 2 * 2.2 / (2 + norm)
    scores = dict(bm25.top(["a"], k=3))

    assert scores[1] == pytest.approx(expected)
    assert set(scores) == {0, 1}  # doc 2 has no "a"


def test_bm25_breaks_ties_by_document_order():
    bm25 = BM25([["x"], ["x"], ["y"]])

    assert [doc for doc, _ in bm25.top(["x"], k=2)] == [0, 1]


def test_bm25_from_saved_statistics_scores_exactly_like_bm25_from_tokens(tmp_path):
    docs = [tokenize(text) for text in ("merge networks", "IPSet unions", "merged ip sets", "")]
    built = BM25(docs)
    built.statistics().save(tmp_path)

    loaded = BM25.from_statistics(BM25Statistics.load(tmp_path))

    for query in (["merg"], ["ip", "set", "merg", "missing"], [], ["network", "network"]):
        assert loaded.scores(query) == built.scores(query)
        assert loaded.top(query, k=10) == built.top(query, k=10)


def test_an_index_saved_with_bm25_statistics_searches_like_a_tokenized_one(tmp_path):
    with_stats = dataclasses.replace(INDEX, bm25=bm25_statistics(INDEX.chunks))
    save_index(with_stats, tmp_path / "index")
    loaded = load_index(tmp_path / "index")

    assert loaded.bm25 is not None
    for query in ("how are networks merged into cidr blocks?", "sets intersection", "subnet"):
        fresh = SearchEngine(INDEX, SearchConfig(mode="bm25")).search(query, k=4)
        saved = SearchEngine(loaded, SearchConfig(mode="bm25")).search(query, k=4)
        assert saved == fresh


def test_rrf_fuses_rankings_by_reciprocal_rank():
    fused = rrf([[1, 2, 3], [3, 1]], k=60)

    assert [doc for doc, _ in fused] == [1, 3, 2]
    assert fused[0][1] == pytest.approx(1 / 61 + 1 / 62)


def test_mmr_trades_relevance_for_diversity():
    relevance = {0: 1.0, 1: 0.95, 2: 0.6}
    similar = {(0, 1): 0.99, (0, 2): 0.0, (1, 2): 0.0}

    def similarity(a, b):
        return 1.0 if a == b else similar[tuple(sorted((a, b)))]

    assert mmr([0, 1, 2], relevance, similarity, lambda_=0.5, k=2) == [0, 2]
    assert mmr([0, 1, 2], relevance, similarity, lambda_=1.0, k=2) == [0, 1]


def test_per_file_cap_keeps_the_best_hits_of_each_file():
    paths = {0: "a.py", 1: "a.py", 2: "a.py", 3: "b.py"}

    assert per_file_cap([0, 1, 2, 3], paths.get, cap=2) == [0, 1, 3]


def chunk(i: int, kind: str, path: str, text: str, symbol: str = "") -> Chunk:
    return Chunk(id=f"c{i}", kind=kind, path=path, start=1, end=5, symbol=symbol, text=text)


INDEX = Index(
    head="0" * 40,
    chunks=(
        chunk(0, "code", "pkg/merge.py", "def cidr_merge(ip_addrs): merge networks into cidrs"),
        chunk(1, "code", "pkg/sets.py", "class IPSet: union intersection of address sets"),
        chunk(2, "doc", "docs/sets.rst", "IP sets tutorial: unions and intersections"),
        chunk(3, "commit", "", "Add the subnet splitter (#133)", symbol="a" * 40),
    ),
)


def test_bm25_search_ranks_the_matching_chunk_first_and_filters_by_kind():
    engine = SearchEngine(INDEX, SearchConfig(mode="bm25"))

    hits = engine.search("how are networks merged into cidr blocks?", k=3)
    docs = engine.search("sets intersection", k=3, kinds=["doc"])

    assert hits[0].chunk.path == "pkg/merge.py" and hits[0].rank == 1
    assert [h.chunk.kind for h in docs] == ["doc"]


def test_hybrid_mode_needs_an_embedder():
    with pytest.raises(ValueError, match="embedder"):
        SearchEngine(INDEX, SearchConfig(mode="hybrid"))


class FakeEmbedder:
    """Deterministic 'embeddings': one dimension per keyword."""

    words = ("merge", "set", "split", "tutorial")

    def embed(self, texts):
        return [[float(word in text.lower()) for word in self.words] for text in texts]


def test_hybrid_search_fuses_bm25_and_dense_rankings():
    engine = SearchEngine(INDEX, SearchConfig(mode="hybrid"), embedder=FakeEmbedder())

    hits = engine.search("set tutorial", k=2)

    assert {h.chunk.path for h in hits} == {"pkg/sets.py", "docs/sets.rst"}


def test_mmr_weighs_fused_relevance_on_the_scale_of_similarity():
    # 0 and 1 lead both rankers; 2 is 40th in one ranker only. 1 resembles 0, and 2 doesn't.
    fused = [(0, 2 / 61), (1, 2 / 62), (2, 1 / 100)]
    vectors = [(1.0, 0.0), (0.6, 0.8), (0.0, 1.0)]

    reranked = mmr_rerank(fused, vectors, lambda_=0.7, rrf_k=60, rankers=2)

    # Raw RRF scores (at most 2/61) are dwarfed by cosine similarity, which would put the weak
    # candidate 2 second. Scaled to [0, 1], relevance still counts.
    assert [i for i, _ in reranked] == [0, 1, 2]
    assert [score for _, score in reranked] == [2 / 61, 2 / 62, 1 / 100]

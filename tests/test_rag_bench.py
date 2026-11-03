"""The BM25 benchmark: index build, engine build and query times, measured on a fixture repo."""

from gitfixture import make_shop_repo
from repopilot_eval.rag import bm25_benchmark


def test_the_benchmark_times_each_build_and_every_query(tmp_path):
    repo = make_shop_repo(tmp_path / "shop")

    result = bm25_benchmark(repo, ["total of a cart", "format a price"], builds=2, repeats=3)

    assert result["chunks"] > 0 and result["builds"] == 2 and result["queries"] == 6
    for key in ("index_s", "ready_s"):
        assert 0 < result[key]["median"] <= result[key]["max"], key
    # From kit-v1.1 the index carries BM25's statistics, so building the engine can round to 0.
    assert 0 <= result["engine_s"]["median"] <= result["engine_s"]["max"]
    assert result["ready_s"]["median"] >= result["index_s"]["median"]
    assert (
        0 <= result["query_ms"]["median"] <= result["query_ms"]["p95"] <= result["query_ms"]["max"]
    )
    assert result["index_peak_mb"] > 0

import pytest

from repopilot.index.chunks import Chunk
from repopilot.index.store import Index
from repopilot_eval.rag import (
    Golden,
    GoldenQuestion,
    GoldenTarget,
    render_rag_report,
    run_rag_eval,
    score_golden,
    target_hit,
)

SHA = "a" * 40


def code(path: str, start: int, end: int) -> Chunk:
    return Chunk(f"{path}:{start}-{end}", "code", path, start, end, "f", "# x\nbody")


COMMIT = Chunk(f"commit:{SHA}", "commit", "", 0, 0, SHA, "# commit\nsubject")


@pytest.mark.parametrize(
    "chunk, hit",
    [
        (code("pkg/a.py", 10, 20), True),  # covers the target
        (code("pkg/a.py", 18, 40), True),  # overlaps its end
        (code("pkg/a.py", 21, 30), False),  # just after it
        (code("pkg/b.py", 10, 20), False),  # another file
        (COMMIT, False),
    ],
)
def test_a_path_target_is_hit_by_an_overlapping_chunk_of_the_same_file(chunk, hit):
    assert target_hit(chunk, GoldenTarget(path="pkg/a.py", lines=(12, 20))) is hit


def test_a_commit_target_is_hit_only_by_that_commit():
    assert target_hit(COMMIT, GoldenTarget(commit=SHA)) is True
    assert target_hit(COMMIT, GoldenTarget(commit="b" * 40)) is False
    assert target_hit(code("pkg/a.py", 1, 5), GoldenTarget(commit=SHA)) is False


def test_score_golden_reports_recall_at_5_and_mrr_at_10_per_category():
    target = GoldenTarget(path="pkg/a.py", lines=(1, 5))
    golden = Golden(
        "pkg",
        SHA,
        tuple(
            GoldenQuestion(qid, category, f"question {qid}", (target,))
            for qid, category in (("g1", "code"), ("g2", "code"), ("g3", "docs"), ("g4", "docs"))
        ),
    )
    miss, hit = code("pkg/z.py", 1, 5), code("pkg/a.py", 1, 5)
    results = {
        "question g1": [hit],
        "question g2": [miss, miss, hit],
        "question g3": [miss] * 6 + [hit],  # rank 7: counts for MRR@10, not recall@5
        "question g4": [miss] * 10 + [hit],  # rank 11: counts for neither
    }

    report = score_golden(golden, lambda question: results[question])

    assert [q["rank"] for q in report["questions"]] == [1, 3, 7, None]
    assert report["overall"]["recall@5"] == pytest.approx(0.5)
    assert report["overall"]["mrr@10"] == pytest.approx((1 + 1 / 3 + 1 / 7) / 4)
    assert report["by_category"]["code"]["recall@5"] == pytest.approx(1.0)
    assert report["by_category"]["docs"]["recall@5"] == pytest.approx(0.0)
    assert report["questions"][1]["top"] == ["pkg/z.py:1-5", "pkg/z.py:1-5", "pkg/a.py:1-5"]


class TinyEmbedder:
    model_name = "example/model"
    query_instruction = "Find: "

    def embed(self, texts):
        return [[1.0, 0.0] for _ in texts]

    def embed_query(self, text):
        return [1.0, 0.0]


def test_the_eval_report_names_the_dense_model_and_its_query_instruction():
    target = GoldenTarget(path="pkg/a.py", lines=(1, 5))
    golden = Golden("pkg", SHA, (GoldenQuestion("g1", "code", "body", (target,)),))
    index = Index(SHA, (code("pkg/a.py", 1, 5),), vectors=((1.0, 0.0),), model="example/model")

    report = run_rag_eval(golden, index, ["bm25", "dense"], TinyEmbedder())

    assert report["model"] == "example/model"
    assert report["query_instruction"] == "Find: "
    assert [report["modes"][m]["questions"][0]["rank"] for m in ("bm25", "dense")] == [1, 1]
    assert 'Dense model: example/model, query instruction "Find: "' in render_rag_report(report)

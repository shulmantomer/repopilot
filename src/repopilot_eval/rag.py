"""The retrieval golden set (plan: docs/plans/05-phase2-kit.md, ADR-012).

The golden set asks questions about the target repository at one pinned commit. Each question
names the code lines, doc sections or commits that answer it, and the retrieval eval scores a
retriever by whether those targets come back near the top.

``check_golden`` validates the set against the mirror before it is frozen, and keeps it apart
from the bug-fix test tasks, because the kit's retrieval must not be tuned on them:

* a target that is a test task's fix commit is an error;
* target lines that a test task's fix last changed are flagged for review (``git blame``);
* every question goes through the issue leak lint (Block 3) against every test task.
"""

from __future__ import annotations

import math
import re
import statistics
import time
import tracemalloc
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml

from repopilot_eval.gitenv import git_ok, git_text, read_blobs, run_git
from repopilot_eval.leaklint import SolutionMaterial, lint_issue

CATEGORIES = ("code", "tests", "docs", "history", "conventions")
SNIPPET_LINES = 12


class GoldenError(ValueError):
    """The golden set file is malformed."""


@dataclass(frozen=True)
class GoldenTarget:
    path: str | None = None
    lines: tuple[int, int] | None = None
    symbol: str | None = None
    commit: str | None = None


@dataclass(frozen=True)
class GoldenQuestion:
    id: str
    category: str
    question: str
    targets: tuple[GoldenTarget, ...]


@dataclass(frozen=True)
class Golden:
    repo: str
    commit: str
    questions: tuple[GoldenQuestion, ...]


@dataclass(frozen=True)
class GoldenFinding:
    severity: str  # "error" or "warning"
    question: str
    message: str


TARGET_KEYS = frozenset({"path", "lines", "symbol", "commit"})


def _target(raw, where: str) -> GoldenTarget:
    if not isinstance(raw, dict):
        raise GoldenError(f"{where}: a target must be a mapping")
    unknown = sorted(str(key) for key in raw if key not in TARGET_KEYS)
    if unknown:
        # Often an unquoted comma in a YAML flow mapping: {symbol: A, B} has a key "B".
        raise GoldenError(f"{where}: unknown keys {unknown}; quote values that contain commas")
    path, commit = raw.get("path"), raw.get("commit")
    if path and commit:
        raise GoldenError(f"{where}: a target is either a path or a commit")
    if commit:
        return GoldenTarget(commit=str(commit))
    if not path:
        raise GoldenError(f"{where}: a target needs a path or a commit")
    lines = raw.get("lines")
    valid = (
        isinstance(lines, list)
        and len(lines) == 2
        and all(isinstance(n, int) and not isinstance(n, bool) for n in lines)
        and 1 <= lines[0] <= lines[1]
    )
    if not valid:
        raise GoldenError(f"{where}: lines must be [start, end] with 1 <= start <= end")
    symbol = raw.get("symbol")
    return GoldenTarget(path=str(path), lines=(lines[0], lines[1]), symbol=symbol or None)


def load_golden(path: Path) -> Golden:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != 1:
        raise GoldenError("the golden set must be a mapping with version: 1")
    if not data.get("commit") or not isinstance(data.get("questions"), list):
        raise GoldenError("the golden set needs a commit and a list of questions")
    questions, seen = [], set()
    for number, raw in enumerate(data["questions"], 1):
        where = f"question {number}"
        if not isinstance(raw, dict):
            raise GoldenError(f"{where}: must be a mapping")
        qid = str(raw.get("id", ""))
        if not qid or qid in seen:
            raise GoldenError(f"{where}: missing or duplicate id {qid!r}")
        seen.add(qid)
        if raw.get("category") not in CATEGORIES:
            raise GoldenError(f"{qid}: category must be one of {', '.join(CATEGORIES)}")
        text = str(raw.get("question") or "").strip()
        if not text:
            raise GoldenError(f"{qid}: the question text is empty")
        targets = raw.get("targets")
        if not isinstance(targets, list) or not targets:
            raise GoldenError(f"{qid}: at least one target is needed")
        parsed = tuple(_target(t, f"{qid} target {n}") for n, t in enumerate(targets, 1))
        questions.append(GoldenQuestion(qid, raw["category"], text, parsed))
    return Golden(str(data.get("repo", "")), str(data["commit"]), tuple(questions))


def _resolve(mirror: Path, rev: str) -> str | None:
    proc = run_git(["rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"], cwd=mirror)
    return proc.stdout.decode().strip() if proc.returncode == 0 else None


def _defines(lines: list[str], path: str, symbol: str) -> bool:
    """Whether the lines define ``symbol`` (code) or contain it (docs and other files)."""
    if path.endswith(".py"):
        name = re.escape(symbol.split(".")[-1])
        pattern = re.compile(rf"^\s*(?:async\s+def|def|class)\s+{name}\b")
        return any(pattern.match(line) for line in lines)
    return any(symbol in line for line in lines)


def _blame(mirror: Path, commit: str, path: str, start: int, end: int) -> dict[int, str]:
    """Final line number -> the commit that last changed it."""
    porcelain = git_text(
        ["blame", "--porcelain", "-L", f"{start},{end}", commit, "--", path], cwd=mirror
    )
    owners: dict[int, str] = {}
    for line in porcelain.splitlines():
        parts = line.split()
        if len(parts) >= 3 and re.fullmatch(r"[0-9a-f]{40}", parts[0]) and parts[2].isdigit():
            owners[int(parts[2])] = parts[0]
    return owners


def _ranges(numbers: list[int]) -> str:
    runs, start = [], None
    for index, number in enumerate(numbers):
        if start is None:
            start = number
        if index + 1 == len(numbers) or numbers[index + 1] != number + 1:
            runs.append(f"{start}" if start == number else f"{start}-{number}")
            start = None
    return ", ".join(runs)


def _by_sha(mirror: Path, revs: Mapping[str, str]) -> dict[str, str]:
    """Full SHA -> task id, for task ids mapped to (possibly abbreviated) commits."""
    resolved = {}
    for task_id, rev in revs.items():
        sha = _resolve(mirror, rev)
        if sha:
            resolved[sha] = task_id
    return resolved


def check_golden(
    golden: Golden,
    mirror: Path,
    test_fixes: Mapping[str, str],
    materials: Mapping[str, SolutionMaterial] | None = None,
    test_bases: Mapping[str, str] | None = None,
) -> list[GoldenFinding]:
    """Problems in the golden set.

    ``test_fixes`` and ``test_bases`` map each test task to its fix and its base commit. Neither
    may be a target: the bases rule is Tomer's, from the golden-set review (ADR-012).
    """
    findings: list[GoldenFinding] = []
    commit = _resolve(mirror, golden.commit)
    if commit is None:
        return [GoldenFinding("error", "-", f"commit {golden.commit} doesn't exist in the mirror")]
    fixes = _by_sha(mirror, test_fixes)
    bases = _by_sha(mirror, test_bases or {})
    paths = [t.path for q in golden.questions for t in q.targets if t.path]
    blobs = read_blobs(mirror, [f"{commit}:{path}" for path in dict.fromkeys(paths)])

    for question in golden.questions:

        def report(severity: str, message: str, qid: str = question.id) -> None:
            findings.append(GoldenFinding(severity, qid, message))

        for target in question.targets:
            if target.commit:
                sha = _resolve(mirror, target.commit)
                if sha is None:
                    report("error", f"commit {target.commit} doesn't exist")
                elif sha in fixes:
                    report("error", f"commit {sha[:10]} is the fix of test task {fixes[sha]}")
                elif sha in bases:
                    report("error", f"commit {sha[:10]} is the base of test task {bases[sha]}")
                elif not git_ok(["merge-base", "--is-ancestor", sha, commit], cwd=mirror):
                    report("error", f"commit {sha[:10]} is not an ancestor of {commit[:10]}")
                continue
            blob = blobs.get(f"{commit}:{target.path}")
            if blob is None:
                report("error", f"{target.path} does not exist at {commit[:10]}")
                continue
            lines = blob.decode("utf-8", errors="replace").splitlines()
            start, end = target.lines
            where = f"{target.path}:{start}-{end}"
            if end > len(lines):
                report("error", f"{where} runs past the end of the file ({len(lines)} lines)")
                continue
            if target.symbol and not _defines(lines[start - 1 : end], target.path, target.symbol):
                report("error", f"{target.symbol} is not defined in {where}")
            changed: dict[str, list[int]] = {}
            for number, owner in sorted(_blame(mirror, commit, target.path, start, end).items()):
                if owner in fixes:
                    changed.setdefault(fixes[owner], []).append(number)
            for task_id, numbers in sorted(changed.items()):
                label = "line" if len(numbers) == 1 else "lines"
                report(
                    "warning",
                    f"{where}: {label} {_ranges(numbers)} last changed by the fix of test task "
                    f"{task_id}",
                )
        for task_id, material in sorted((materials or {}).items()):
            for finding in lint_issue(question.question, material):
                if finding.severity in ("error", "warning"):
                    report(finding.severity, f"leak lint against {task_id}: {finding.key}")
    return findings


def _snippet(mirror: Path, commit: str, target: GoldenTarget) -> list[str]:
    blob = read_blobs(mirror, [f"{commit}:{target.path}"]).get(f"{commit}:{target.path}")
    if blob is None:
        return ["(missing)"]
    lines = blob.decode("utf-8", errors="replace").splitlines()
    start, end = target.lines
    shown = lines[start - 1 : min(end, start - 1 + SNIPPET_LINES)]
    if end - start + 1 > SNIPPET_LINES:
        shown.append(f"... ({end - start + 1 - SNIPPET_LINES} more lines)")
    return shown


def golden_review_sheet(golden: Golden, findings: list[GoldenFinding], mirror: Path) -> str:
    """Markdown for the reviewer: every question, what each target shows, and the findings."""
    commit = _resolve(mirror, golden.commit) or golden.commit
    errors = sum(f.severity == "error" for f in findings)
    warnings = sum(f.severity == "warning" for f in findings)
    out = [
        "# Golden set review",
        "",
        f"{len(golden.questions)} questions about `{golden.repo}` at `{commit[:10]}`; "
        f"{errors} errors, {warnings} warnings. Each target shows the first lines it points "
        "at, so it can be checked against the question.",
        "",
    ]
    by_question: dict[str, list[GoldenFinding]] = {}
    for finding in findings:
        by_question.setdefault(finding.question, []).append(finding)
    for question in golden.questions:
        out += [f"## {question.id} · {question.category}", "", f"**{question.question}**", ""]
        for target in question.targets:
            if target.commit:
                summary = git_text(
                    ["log", "-1", "--date=short", "--format=%h %ad %s", target.commit], cwd=mirror
                ).strip()
                out += [f"- commit: {summary}", ""]
                continue
            start, end = target.lines
            symbol = f" ({target.symbol})" if target.symbol else ""
            out += [f"- `{target.path}:{start}-{end}`{symbol}", "", "```text"]
            out += _snippet(mirror, commit, target) + ["```", ""]
        notes = by_question.get(question.id, [])
        out += [f"- **{f.severity}** {f.message}" for f in notes] or ["No findings."]
        out.append("")
    return "\n".join(out)


# --- the retrieval eval -----------------------------------------------------------------------

K_RECALL = 5
K_MRR = 10


def target_hit(chunk, target: GoldenTarget) -> bool:
    """Whether a retrieved chunk hits a target: the same commit, or overlapping lines of a file."""
    if target.commit:
        return chunk.kind == "commit" and chunk.symbol == target.commit
    if chunk.kind == "commit" or chunk.path != target.path:
        return False
    start, end = target.lines
    return chunk.start <= end and chunk.end >= start


def _summary(rows: list[dict]) -> dict:
    count = len(rows)
    if not count:
        return {"questions": 0, "recall@5": 0.0, "mrr@10": 0.0}
    found = sum(1 for row in rows if row["rank"] is not None and row["rank"] <= K_RECALL)
    reciprocal = sum(1 / row["rank"] for row in rows if row["rank"] is not None)
    return {"questions": count, "recall@5": found / count, "mrr@10": reciprocal / count}


def score_golden(golden: Golden, search) -> dict:
    """Score a retriever: ``search(question)`` returns chunks, best first."""
    rows = []
    for question in golden.questions:
        results = list(search(question.question))[:K_MRR]
        rank = next(
            (
                number
                for number, chunk in enumerate(results, 1)
                if any(target_hit(chunk, target) for target in question.targets)
            ),
            None,
        )
        rows.append(
            {
                "id": question.id,
                "category": question.category,
                "rank": rank,
                "top": [chunk.citation for chunk in results[:K_RECALL]],
            }
        )
    categories = dict.fromkeys(question.category for question in golden.questions)
    return {
        "overall": _summary(rows),
        "by_category": {c: _summary([r for r in rows if r["category"] == c]) for c in categories},
        "questions": rows,
    }


def golden_index(golden: Golden, mirror: Path, work: Path, embedder=None):
    """The kit's index of an isolated checkout at the golden commit, built once and cached.

    With an ``embedder``, the index carries one vector per chunk, cached per model.
    """
    from repopilot.index.store import build_index, load_index, save_index
    from repopilot_eval.checkout import make_isolated_checkout

    commit = _resolve(mirror, golden.commit)
    if commit is None:
        raise GoldenError(f"commit {golden.commit} doesn't exist in the mirror")
    model = re.sub(r"[^A-Za-z0-9]+", "-", embedder.model_name).strip("-") if embedder else ""
    index_dir = work / (f"index-{commit[:12]}-{model}" if model else f"index-{commit[:12]}")
    if (index_dir / "manifest.json").exists():
        return load_index(index_dir)
    checkout = work / f"checkout-{commit[:12]}"
    if not checkout.exists():
        make_isolated_checkout(mirror, commit, checkout)
    index = build_index(checkout)
    if embedder is not None:
        from repopilot.search.dense import add_vectors

        index = add_vectors(index, embedder)
    save_index(index, index_dir)
    return index


def _spread(values: list[float], digits: int) -> dict:
    ordered = sorted(values)
    p95 = ordered[min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)]
    return {
        "median": round(statistics.median(ordered), digits),
        "p95": round(p95, digits),
        "max": round(ordered[-1], digits),
    }


def bm25_benchmark(checkout: Path, questions: list[str], *, builds: int = 5, repeats: int = 5):
    """Time the kit's BM25 path on this machine: index, engine, then every question's query.

    - **index_s:** ``build_index``: chunking code, tests, docs and configs, and the history,
      then (from kit-v1.1) tokenizing the chunks for BM25's statistics.
    - **engine_s:** ``SearchEngine`` in BM25 mode: from kit-v1.1 it only takes over the saved
      statistics, so it can round to 0.
    - **query_ms:** one ``search`` (k = 10, as the retrieval eval asks), after a warm-up query.
    - **index_peak_mb:** the Python heap's peak during one index build (``tracemalloc``).
    """
    from repopilot.index.store import build_index
    from repopilot.search.engine import SearchConfig, SearchEngine

    index_s, engine_s, ready_s = [], [], []
    index = engine = None
    for _ in range(builds):
        started = time.perf_counter()
        index = build_index(checkout)
        built = time.perf_counter()
        engine = SearchEngine(index, SearchConfig(mode="bm25"))
        ready = time.perf_counter()
        index_s.append(built - started)
        engine_s.append(ready - built)
        ready_s.append(ready - started)
    tracemalloc.start()
    build_index(checkout)
    _current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    engine.search(questions[0], k=K_MRR)  # warm-up
    query_ms = []
    for _ in range(repeats):
        for question in questions:
            started = time.perf_counter()
            engine.search(question, k=K_MRR)
            query_ms.append((time.perf_counter() - started) * 1000)
    return {
        "chunks": len(index.chunks),
        "builds": builds,
        "index_s": _spread(index_s, 3),
        "engine_s": _spread(engine_s, 3),
        "ready_s": _spread(ready_s, 3),
        "queries": len(query_ms),
        "query_ms": _spread(query_ms, 2),
        "index_peak_mb": round(peak / 2**20, 1),
    }


def run_rag_eval(golden: Golden, index, modes: list[str], embedder=None) -> dict:
    """Score each retrieval mode on the golden set."""
    from repopilot.search.engine import SearchConfig, SearchEngine

    report = {
        "commit": golden.commit,
        "index": index.counts(),
        "model": index.model,
        "query_instruction": getattr(embedder, "query_instruction", None),
        "modes": {},
    }
    for mode in modes:
        engine = SearchEngine(index, SearchConfig(mode=mode), embedder=embedder)
        report["modes"][mode] = score_golden(
            golden, lambda question, e=engine: [hit.chunk for hit in e.search(question, k=K_MRR)]
        )
    return report


def render_rag_report(report: dict) -> str:
    modes = list(report["modes"])
    categories = list(next(iter(report["modes"].values()))["by_category"]) if modes else []
    out = [
        f"# Retrieval eval at `{report['commit'][:10]}`",
        "",
        "Index: " + ", ".join(f"{count} {kind}" for kind, count in sorted(report["index"].items())),
        "",
    ]
    if report.get("model"):
        instruction = report.get("query_instruction") or ""
        out += [f'Dense model: {report["model"]}, query instruction "{instruction}"', ""]
    out += [
        "| Mode | recall@5 | MRR@10 | " + " | ".join(f"{c} r@5" for c in categories) + " |",
        "|---|---|---|" + "---|" * len(categories),
    ]
    for mode in modes:
        scores = report["modes"][mode]
        cells = [f"{scores['by_category'][c]['recall@5']:.2f}" for c in categories]
        out.append(
            f"| {mode} | {scores['overall']['recall@5']:.2f} | {scores['overall']['mrr@10']:.3f} | "
            + " | ".join(cells)
            + " |"
        )
    out += ["", "## Per question (rank of the first hit, or -)", ""]
    out.append("| Question | Category | " + " | ".join(modes) + " |")
    out.append("|---|---|" + "---|" * len(modes))
    rows = report["modes"][modes[0]]["questions"] if modes else []
    for number, row in enumerate(rows):
        ranks = [report["modes"][m]["questions"][number]["rank"] for m in modes]
        cells = [str(rank) if rank else "-" for rank in ranks]
        out.append(f"| {row['id']} | {row['category']} | " + " | ".join(cells) + " |")
    return "\n".join(out) + "\n"

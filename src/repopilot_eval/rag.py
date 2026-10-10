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

import re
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

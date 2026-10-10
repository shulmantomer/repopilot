"""Command line: ``python -m repopilot_eval <command>``.

Tasks: ``build``, ``validate``, ``grade``. Issue texts and the freeze: ``check-repro``,
``lint``, ``acknowledge``, ``record-review``, ``review``, ``freeze``.

All paths are relative to ``--root`` (default: the current directory). The candidates file
names the target repository, its local mirror, and the fix commits to turn into tasks.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

from repopilot_eval.build import build_task
from repopilot_eval.fixsplit import RepoSpec
from repopilot_eval.freeze import MANIFEST_FILE, freeze_problems, write_manifest
from repopilot_eval.leaklint import blocking
from repopilot_eval.repro import check_repro
from repopilot_eval.review import (
    ReviewError,
    acknowledge,
    issue_path,
    lint_task,
    record_review,
    write_review_sheet,
)
from repopilot_eval.task import GOLD_PATCH, TASK_FILE, load_task
from repopilot_eval.testrun import DEFAULT_TIMEOUT_S
from repopilot_eval.validate import (
    EvalSettings,
    grade_patch,
    record_controls,
    run_controls,
    validate_task,
    write_summary,
)


@dataclass(frozen=True)
class Candidates:
    spec: RepoSpec
    mirror: Path
    tasks: list[dict]


def _under(root: Path, path: Path) -> Path:
    return path if path.is_absolute() else root / path


def load_candidates(path: Path, root: Path) -> Candidates:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    repo = data["repo"]
    spec = RepoSpec(
        name=repo["name"],
        url=repo["url"],
        test_prefixes=tuple(repo["test_prefixes"]),
        source_prefixes=tuple(repo["source_prefixes"]),
        probe_module=repo["probe_module"],
        pytest_args=tuple(repo.get("pytest_args", ())),
    )
    return Candidates(spec, _under(root, Path(repo["mirror"])), list(data["tasks"]))


def default_python(root: Path, repo_name: str) -> Path:
    scripts = Path("Scripts/python.exe") if os.name == "nt" else Path("bin/python")
    return root / f".venv-{repo_name}" / scripts


def _selected(tasks: list[dict], only: list[str] | None) -> list[dict]:
    if not only:
        return tasks
    unknown = set(only) - {entry["id"] for entry in tasks}
    if unknown:
        raise ValueError(f"unknown task ids: {', '.join(sorted(unknown))}")
    return [entry for entry in tasks if entry["id"] in only]


def _settings(args, root: Path, cands: Candidates) -> EvalSettings:
    python = args.python or default_python(root, cands.spec.name)
    if not python.exists():
        raise FileNotFoundError(f"test environment interpreter not found: {python}")
    return EvalSettings(cands.mirror, python, _under(root, args.work_dir), root, args.timeout)


def cmd_build(args, root: Path, cands: Candidates) -> int:
    tasks_dir = _under(root, args.tasks_dir)
    for entry in _selected(cands.tasks, args.only):
        task = build_task(
            cands.mirror,
            str(entry["fix"]),
            entry["id"],
            entry["split"],
            tasks_dir,
            cands.spec,
            source_issue=entry.get("source_issue"),
            overwrite=args.overwrite,
        )
        note = f": {task.status_reason}" if task.status_reason else ""
        print(f"{task.id}: built from {task.fix_sha[:10]} ({task.status}{note})")
    return 0


def cmd_validate(args, root: Path, cands: Candidates) -> int:
    settings = _settings(args, root, cands)
    tasks_dir = _under(root, args.tasks_dir)
    selected = [tasks_dir / entry["id"] for entry in _selected(cands.tasks, args.only)]
    for task_dir in selected:
        result = validate_task(task_dir, settings, cands.spec, runs=args.runs)
        note = f" ({result.reason})" if result.reason else ""
        print(f"{result.task_id}: {result.status} at {result.stopped_at}{note}", flush=True)

    if not args.no_controls:
        all_valid = sorted(
            d
            for d in tasks_dir.iterdir()
            if (d / TASK_FILE).exists() and load_task(d).status == "valid"
        )
        for task_dir in (d for d in selected if load_task(d).status == "valid"):
            # Wrong-fix candidates: the other tasks' real fixes, starting after this task.
            others = [d for d in all_valid if d.name > task_dir.name] + [
                d for d in all_valid if d.name < task_dir.name
            ]
            controls = run_controls(
                task_dir,
                settings,
                cands.spec,
                wrong_patches=[
                    (f"{d.name} real fix", (d / GOLD_PATCH).read_bytes()) for d in others
                ],
            )
            ok = record_controls(task_dir, controls, settings)
            print(f"{task_dir.name}: grader controls {'ok' if ok else 'FAILED'}", flush=True)

    print(f"summary: {write_summary(tasks_dir)}")
    return 0


def cmd_grade(args, root: Path, cands: Candidates) -> int:
    settings = _settings(args, root, cands)
    task_dir = _under(root, args.tasks_dir) / args.task
    result = grade_patch(task_dir, args.patch.read_bytes(), settings, cands.spec, label="cli")
    print(json.dumps(asdict(result), indent=2))
    return 0


def _valid_task_dirs(args, root: Path, cands: Candidates) -> list[Path]:
    tasks_dir = _under(root, args.tasks_dir)
    dirs = [
        tasks_dir / entry["id"] for entry in _selected(cands.tasks, getattr(args, "only", None))
    ]
    return [d for d in dirs if load_task(d).status == "valid"]


def _short(run: dict) -> str:
    output = run["output"].splitlines()
    return f"{run['status']}/{run['exit_code']}: {output[-1] if output else ''}"


def cmd_check_repro(args, root: Path, cands: Candidates) -> int:
    settings = _settings(args, root, cands)
    no_difference = 0
    for task_dir in _valid_task_dirs(args, root, cands):
        if not issue_path(task_dir, load_task(task_dir)).exists():
            print(f"{task_dir.name}: no issue text yet")
            continue
        result = check_repro(task_dir, settings, cands.spec)
        no_difference += not result["differs"]
        print(
            f"{task_dir.name}: base {_short(result['base'])} | fix {_short(result['fix'])} | "
            f"differs: {'yes' if result['differs'] else 'NO'}",
            flush=True,
        )
    return 1 if no_difference else 0


def cmd_lint(args, root: Path, cands: Candidates) -> int:
    failing = 0
    for task_dir in _valid_task_dirs(args, root, cands):
        task = load_task(task_dir)
        try:
            findings = lint_task(task_dir, cands.mirror, cands.spec)
        except ReviewError as exc:
            print(exc)  # the message already names the task
            failing += 1
            continue
        acknowledged = {item["finding"] for item in task.acknowledged}
        blockers = blocking(findings, acknowledged)
        failing += bool(blockers)
        print(f"{task.id}: {len(blockers)} blocking, {len(findings)} findings")
        for finding in findings:
            note = " (acknowledged)" if finding.key in acknowledged else ""
            print(f"  {finding.severity:<7} {finding.key}{note}")
    return 1 if failing else 0


def cmd_acknowledge(args, root: Path, cands: Candidates) -> int:
    task_dir = _under(root, args.tasks_dir) / args.task
    acknowledge(task_dir, cands.mirror, cands.spec, args.finding, args.reason)
    print(f"{args.task}: acknowledged {args.finding}")
    return 0


def cmd_record_review(args, root: Path, cands: Candidates) -> int:
    for task_id in args.task:
        task_dir = _under(root, args.tasks_dir) / task_id
        record_review(
            task_dir,
            cands.mirror,
            cands.spec,
            reviewer=args.reviewer,
            on=args.on,
            specified=not args.not_specified,
        )
        print(f"{task_id}: review recorded ({args.reviewer}, {args.on})")
    return 0


def cmd_review(args, root: Path, cands: Candidates) -> int:
    tasks_dir = _under(root, args.tasks_dir)
    print(f"review sheet: {write_review_sheet(tasks_dir, cands.tasks, cands.mirror, cands.spec)}")
    return 0


def cmd_freeze(args, root: Path, cands: Candidates) -> int:
    tasks_dir = _under(root, args.tasks_dir)
    problems = freeze_problems(tasks_dir, cands.tasks, cands.mirror, cands.spec)
    if problems:
        print("cannot freeze:")
        for problem in problems:
            print(f"  {problem}")
        return 1
    candidates_path = _under(root, args.candidates)
    envs = candidates_path.parent / "envs"
    extra = (
        [candidates_path, *sorted(p for p in envs.rglob("*") if p.is_file())]
        if envs.exists()
        else [candidates_path]
    )
    digest = write_manifest(root, tasks_dir, extra)
    print(f"frozen: {tasks_dir / MANIFEST_FILE} (sha256 {digest})")
    return 0


COMMANDS = {
    "build": cmd_build,
    "validate": cmd_validate,
    "grade": cmd_grade,
    "check-repro": cmd_check_repro,
    "lint": cmd_lint,
    "acknowledge": cmd_acknowledge,
    "record-review": cmd_record_review,
    "review": cmd_review,
    "freeze": cmd_freeze,
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m repopilot_eval",
        description="Build, validate and grade RepoPilot bug-fix tasks.",
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="repository root (default: .)")
    parser.add_argument("--candidates", type=Path, default=Path("eval/candidates.yaml"))
    parser.add_argument("--tasks-dir", type=Path, default=Path("eval/tasks"))
    parser.add_argument("--work-dir", type=Path, default=Path(".work"))
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser(
        "build", help="build task directories from the candidate fix commits"
    )
    build.add_argument("--only", nargs="+", metavar="TASK_ID")
    build.add_argument("--overwrite", action="store_true", help="rebuild tasks that already exist")

    for name, text in (
        ("validate", "validate tasks and self-test the grader"),
        ("grade", "grade a patch"),
        ("check-repro", "run each issue's reproduction at the base and with the real fix"),
    ):
        sub = commands.add_parser(name, help=text)
        sub.add_argument(
            "--python", type=Path, help="test environment interpreter (default: .venv-<repo>)"
        )
        sub.add_argument(
            "--timeout", type=float, default=DEFAULT_TIMEOUT_S, help="hard limit per test run, s"
        )
    validate = commands.choices["validate"]
    validate.add_argument("--only", nargs="+", metavar="TASK_ID")
    validate.add_argument("--runs", type=int, default=3, help="runs per phase (default: 3)")
    validate.add_argument("--no-controls", action="store_true", help="skip the grader self-test")
    grade = commands.choices["grade"]
    grade.add_argument("--task", required=True)
    grade.add_argument("--patch", type=Path, required=True)
    commands.choices["check-repro"].add_argument("--only", nargs="+", metavar="TASK_ID")

    lint = commands.add_parser("lint", help="check issue texts for leaks of the real fix")
    lint.add_argument("--only", nargs="+", metavar="TASK_ID")

    ack = commands.add_parser("acknowledge", help="accept a lint warning with a reason")
    ack.add_argument("--task", required=True)
    ack.add_argument("--finding", required=True, help="the warning's key, e.g. file-reference:x.py")
    ack.add_argument("--reason", required=True)

    review = commands.add_parser("record-review", help="record the reviewer's sign-off")
    review.add_argument("--task", nargs="+", required=True)
    review.add_argument("--reviewer", required=True)
    review.add_argument("--on", required=True, help="review date, YYYY-MM-DD")
    review.add_argument(
        "--not-specified",
        action="store_true",
        help="the issue can't specify the behaviour without giving the fix away",
    )

    commands.add_parser("review", help="write eval/tasks/REVIEW.md")
    commands.add_parser("freeze", help="check every precondition and write the manifest")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = args.root.resolve()
    try:
        cands = load_candidates(_under(root, args.candidates), root)
        return COMMANDS[args.command](args, root, cands)
    except (FileExistsError, FileNotFoundError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

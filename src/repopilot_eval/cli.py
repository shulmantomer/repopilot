"""Command line: ``python -m repopilot_eval {build,validate,grade}``.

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


COMMANDS = {"build": cmd_build, "validate": cmd_validate, "grade": cmd_grade}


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

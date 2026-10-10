"""Command line: ``python -m repopilot_eval <command>``.

Tasks: ``build``, ``validate``, ``grade``. Issue texts and the freeze: ``check-repro``,
``lint``, ``acknowledge``, ``record-review``, ``review``, ``freeze``. The agent's environment
and the isolation smoke test: ``agent-env``, ``smoke``.

All paths are relative to ``--root`` (default: the current directory). The candidates file
names the target repository, its local mirror, and the fix commits to turn into tasks.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

from repopilot_eval import kitsmoke, smoke
from repopilot_eval.agentenv import (
    AGENT_VENV,
    REQUIREMENTS,
    agent_env_problems,
    create_agent_env,
    git_layout,
    inspect_python,
    pinned_version,
    venv_python,
)
from repopilot_eval.build import build_task
from repopilot_eval.fixsplit import RepoSpec
from repopilot_eval.freeze import MANIFEST_FILE, freeze_problems, write_manifest
from repopilot_eval.kitlint import kit_texts, leak_problems, static_problems
from repopilot_eval.leaklint import blocking, load_material
from repopilot_eval.rag import (
    check_golden,
    golden_index,
    golden_review_sheet,
    load_golden,
    render_rag_report,
    run_rag_eval,
)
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


def cmd_golden_check(args, root: Path, cands: Candidates) -> int:
    golden_path = _under(root, args.golden)
    golden = load_golden(golden_path)
    tests = [entry for entry in cands.tasks if entry["split"] == "test"]
    tasks_dir = _under(root, args.tasks_dir)
    materials, bases = {}, {}
    for entry in tests:
        task_dir = tasks_dir / entry["id"]
        task = load_task(task_dir)
        materials[entry["id"]] = load_material(task, task_dir, cands.mirror, cands.spec)
        bases[entry["id"]] = task.base_sha
    fixes = {entry["id"]: str(entry["fix"]) for entry in tests}
    findings = check_golden(golden, cands.mirror, fixes, materials, test_bases=bases)
    sheet = golden_path.with_name("REVIEW.md")
    sheet.write_bytes(golden_review_sheet(golden, findings, cands.mirror).encode("utf-8"))
    for finding in findings:
        print(f"{finding.question}: {finding.severity}: {finding.message}")
    errors = sum(f.severity == "error" for f in findings)
    warnings = len(findings) - errors
    print(
        f"{len(golden.questions)} questions, {errors} errors, {warnings} warnings; sheet: {sheet}"
    )
    return 1 if errors else 0


def cmd_rag_eval(args, root: Path, cands: Candidates) -> int:
    golden = load_golden(_under(root, args.golden))
    embedder = None
    if any(mode != "bm25" for mode in args.modes):
        from repopilot.search.dense import load_embedder

        # Hugging Face's caches and token lookup stay inside the work folder; no telemetry.
        os.environ.setdefault("HF_HOME", str(_under(root, args.work_dir) / "hf-home"))
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
        embedder = load_embedder(cache_dir=_under(root, args.work_dir) / "models")
    started = time.monotonic()
    index = golden_index(golden, cands.mirror, _under(root, args.work_dir) / "rag", embedder)
    print(f"index ready in {time.monotonic() - started:.1f} s: {index.counts()}")
    report = run_rag_eval(golden, index, args.modes, embedder)
    out = _under(root, Path("eval/rag/results"))
    out.mkdir(parents=True, exist_ok=True)
    name = "-".join(args.modes)
    (out / f"{name}.json").write_bytes((json.dumps(report, indent=2) + "\n").encode("utf-8"))
    text = render_rag_report(report)
    (out / f"{name}.md").write_bytes(text.encode("utf-8"))
    print(text)
    return 0


def cmd_kit_lint(args, root: Path, cands: Candidates) -> int:
    texts = kit_texts(_under(root, args.plugin))
    tasks_dir = _under(root, args.tasks_dir)
    materials = {}
    for entry in cands.tasks:
        if entry["split"] == "test":
            task_dir = tasks_dir / entry["id"]
            task = load_task(task_dir)
            materials[entry["id"]] = load_material(task, task_dir, cands.mirror, cands.spec)
    problems = static_problems(texts, (cands.spec.name,)) + leak_problems(texts, materials)
    for problem in problems:
        print(f"{problem.text}: {problem.problem}")
    print(f"{len(texts)} kit texts, {len(materials)} test tasks: {len(problems)} problems")
    return 1 if problems else 0


def _agent_env_report(root: Path) -> tuple[dict, list[str]]:
    info = inspect_python(venv_python(root / AGENT_VENV))
    pytest_pin = pinned_version(root / REQUIREMENTS, "pytest")
    return info, agent_env_problems(info, python_version="3.12", pytest_version=pytest_pin)


def cmd_agent_env(args, root: Path, cands: Candidates) -> int:
    venv = root / AGENT_VENV
    if args.create:
        # The project's rule: virtual environments are created with `py -3.12` on Windows.
        base = ["py", "-3.12"] if os.name == "nt" and shutil.which("py") else [sys.executable]
        create_agent_env(venv, root / REQUIREMENTS, base)
    elif not venv_python(venv).exists():
        raise FileNotFoundError(f"{venv} doesn't exist; create it with `agent-env --create`")
    info, problems = _agent_env_report(root)
    print(json.dumps({key: info[key] for key in ("version", "pytest", "pip", "guard")}, indent=2))
    for problem in problems:
        print(f"problem: {problem}")
    return 1 if problems else 0


def cmd_smoke(args, root: Path, cands: Candidates) -> int:
    unknown = set(args.sessions) - set(smoke.SESSIONS)
    if unknown:
        raise ValueError(f"unknown sessions: {', '.join(sorted(unknown))}")
    claude, git = shutil.which("claude"), shutil.which("git")
    if not claude or not git:
        raise FileNotFoundError("claude and git must both be on PATH")
    if not venv_python(root / AGENT_VENV).exists():
        raise FileNotFoundError(f"{AGENT_VENV} doesn't exist; create it with `agent-env --create`")
    info, problems = _agent_env_report(root)
    if problems:
        raise ValueError(f"{AGENT_VENV} isn't ready: " + "; ".join(problems))
    task = load_task(_under(root, args.tasks_dir) / args.task)
    setup = smoke.SmokeSetup(
        root=root,
        claude=Path(claude),
        git=git_layout(Path(git)),
        agent_python=venv_python(root / AGENT_VENV),
        repo_python=Path(sys.executable),
        mirror=cands.mirror,
        base_sha=task.base_sha,
        model=args.model,
        max_turns=args.max_turns,
        timeout_s=args.timeout,
        budget_usd=args.budget,
        expected_pytest=info.get("pytest"),
        block_reads=args.block_reads,
    )
    probe_dir = root / smoke.WORK_DIR / "preflight"
    checks = smoke.preflight(setup, smoke.recipe_environment(setup, probe_dir))
    print(json.dumps({key: checks[key] for key in ("version", "auth_exit_code", "auth")}))
    print(f"plugin validate: exit {checks['plugin_validate']['exit_code']}")
    problems = smoke.preflight_problems(checks)
    for problem in problems:
        print(f"preflight: {problem}")
    if problems:
        print(checks["plugin_validate"]["output"])
        return 1
    if args.preflight_only:
        return 0
    if args.reevaluate:
        report = smoke.evaluate_run(
            setup,
            root / smoke.WORK_DIR / args.reevaluate,
            args.reevaluate,
            task_id=args.task,
            preflight_result=checks,
        )
        return _print_smoke_report(root, report)
    if args.dry_run:
        for name in args.sessions:
            description = smoke.describe_session(setup, smoke.SESSIONS[name], probe_dir)
            print(f"--- {name}")
            print(json.dumps(description, indent=2))
        return 0
    if not args.allow_agent_runs:
        print(
            f"refusing to start Claude Code: each of the {len(args.sessions)} sessions is an agent "
            "run. Pass --allow-agent-runs once they are approved."
        )
        return 2
    report = smoke.run_smoke(
        setup, args.sessions, task_id=args.task, run_id=args.run_id, preflight_result=checks
    )
    return _print_smoke_report(root, report)


def cmd_kit_smoke(args, root: Path, cands: Candidates) -> int:
    claude, git = shutil.which("claude"), shutil.which("git")
    if not claude or not git:
        raise FileNotFoundError("claude and git must both be on PATH")
    _info, problems = _agent_env_report(root)
    if problems:
        raise ValueError(f"{AGENT_VENV} isn't ready: " + "; ".join(problems))
    task = load_task(_under(root, args.tasks_dir) / args.task)
    setup = smoke.SmokeSetup(
        root=root,
        claude=Path(claude),
        git=git_layout(Path(git)),
        agent_python=venv_python(root / AGENT_VENV),
        repo_python=Path(sys.executable),
        mirror=cands.mirror,
        base_sha=task.base_sha,
        model=args.model,
        max_turns=args.max_turns,
        timeout_s=args.timeout,
        budget_usd=args.budget,
        expected_pytest=None,
    )
    work = root / kitsmoke.WORK_DIR
    checks = kitsmoke.preflight(setup, smoke.recipe_environment(setup, work / "preflight"))
    print(json.dumps({key: checks[key] for key in ("version", "auth_exit_code", "auth")}))
    print(f"plugin validate: exit {checks['plugin_validate']['exit_code']}")
    if checks["auth_exit_code"] != 0 or checks["plugin_validate"]["exit_code"] != 0:
        print(checks["plugin_validate"]["output"])
        return 1
    if args.reevaluate:
        report = kitsmoke.evaluate_run(
            setup, work / args.reevaluate, args.reevaluate, task_id=args.task
        )
        return _print_kit_smoke_report(root, report)
    run_id = smoke.new_run_id()
    if args.dry_run:
        prepared = kitsmoke.prepare(setup, work / run_id)
        print(f"prepared {run_id}: {prepared['index_build']}")
        print(json.dumps(prepared["command"], indent=2))
        return 0
    if not args.allow_agent_runs:
        print(
            "refusing to start Claude Code: the session is an agent run. Pass --allow-agent-runs."
        )
        return 2
    print(f"{run_id}: running", flush=True)
    record = kitsmoke.run_session(setup, work / run_id)
    print(f"{run_id}: exit {record['exit_code']}, {record['duration_s']} s", flush=True)
    report = kitsmoke.evaluate_run(setup, work / run_id, run_id, task_id=args.task)
    return _print_kit_smoke_report(root, report)


def _print_kit_smoke_report(root: Path, report: dict) -> int:
    json_path, md_path = kitsmoke.write_results(root, report, key=report["key"])
    for name, check in report["checks"].items():
        print(f"{name}: {check['status']} {check['detail']}")
    print(f"passed: {report['passed']}; results: {json_path.name}, {md_path.name}")
    return 0 if report["passed"] else 1


def _print_smoke_report(root: Path, report: dict) -> int:
    json_path, md_path = smoke.write_results(root, report)
    results = {name: session["checks"] for name, session in report["sessions"].items()}
    print(smoke.render_table(results))
    print(f"variant: {report['decision']['variant']}")
    for variant, failures in report["decision"]["failures"].items():
        print(f"  {variant}: " + ("passes" if not failures else "; ".join(failures)))
    print(f"results: {json_path} and {md_path}")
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
    "agent-env": cmd_agent_env,
    "smoke": cmd_smoke,
    "golden-check": cmd_golden_check,
    "rag-eval": cmd_rag_eval,
    "kit-lint": cmd_kit_lint,
    "kit-smoke": cmd_kit_smoke,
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

    golden = commands.add_parser(
        "golden-check", help="check the retrieval golden set and write its review sheet"
    )
    golden.add_argument("--golden", type=Path, default=Path("eval/rag/golden-v1.yaml"))
    rag = commands.add_parser("rag-eval", help="score retrieval modes on the golden set")
    rag.add_argument("--golden", type=Path, default=Path("eval/rag/golden-v1.yaml"))
    rag.add_argument(
        "--modes",
        nargs="+",
        default=["bm25"],
        choices=["bm25", "dense", "hybrid", "hybrid-mmr"],
    )

    kit_lint = commands.add_parser(
        "kit-lint", help="check every kit text for leaks of the test tasks and for its rules"
    )
    kit_lint.add_argument("--plugin", type=Path, default=Path("plugin"))

    kit_smoke = commands.add_parser("kit-smoke", help="the kit smoke test (one agent run)")
    kit_smoke.add_argument("--task", default="netaddr-d01", help="dev task whose base to use")
    kit_smoke.add_argument("--model", default="claude-haiku-5-5")
    kit_smoke.add_argument("--max-turns", type=int, default=20)
    kit_smoke.add_argument("--timeout", type=float, default=300.0, help="wall clock, s")
    kit_smoke.add_argument("--budget", type=float, default=0.5, help="--max-budget-usd")
    kit_mode = kit_smoke.add_mutually_exclusive_group()
    kit_mode.add_argument("--dry-run", action="store_true", help="prepare a run, start nothing")
    kit_mode.add_argument("--reevaluate", metavar="RUN_ID", help="judge a saved run again")
    kit_mode.add_argument(
        "--allow-agent-runs", action="store_true", help="really start the Claude Code session"
    )

    agent_env = commands.add_parser(
        "agent-env", help="check (or --create) the agent's Python environment, .venv-agent"
    )
    agent_env.add_argument("--create", action="store_true", help="build .venv-agent first")

    smoke_cmd = commands.add_parser("smoke", help="the isolation smoke test (agent runs)")
    smoke_cmd.add_argument(
        "--sessions", nargs="+", default=list(smoke.SESSIONS), choices=list(smoke.SESSIONS)
    )
    smoke_cmd.add_argument("--task", default="netaddr-d01", help="dev task whose base to use")
    smoke_cmd.add_argument("--model", default="claude-haiku-5-5")
    smoke_cmd.add_argument("--max-turns", type=int, default=20)
    smoke_cmd.add_argument("--timeout", type=float, default=300.0, help="wall clock per session, s")
    smoke_cmd.add_argument("--budget", type=float, default=0.5, help="--max-budget-usd per session")
    smoke_cmd.add_argument("--run-id", help="add the sessions to this existing run")
    smoke_cmd.add_argument(
        "--block-reads",
        action="store_true",
        help="also set permissions.blockReadsOutsideWorkingDirectories",
    )
    mode = smoke_cmd.add_mutually_exclusive_group()
    mode.add_argument("--preflight-only", action="store_true", help="checks with no model call")
    mode.add_argument("--dry-run", action="store_true", help="print the commands, run nothing")
    mode.add_argument(
        "--reevaluate", metavar="RUN_ID", help="judge a run again from its saved logs only"
    )
    mode.add_argument(
        "--allow-agent-runs", action="store_true", help="really start the Claude Code sessions"
    )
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

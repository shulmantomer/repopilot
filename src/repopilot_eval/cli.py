"""Command line: ``python -m repopilot_eval <command>``.

Tasks: ``build``, ``validate``, ``grade``. Issue texts and the freeze: ``check-repro``,
``lint``, ``acknowledge``, ``record-review``, ``review``, ``freeze``. The agent's environment
and the isolation smoke test: ``agent-env``, ``smoke``.

All paths are relative to ``--root`` (default: the current directory). The candidates file
names the target repository, its local mirror, and the fix commits to turn into tasks.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import shutil
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

from repopilot_eval import analysis, charts, kitsmoke, qasmoke, smoke, writeup
from repopilot_eval.agentenv import (
    agent_env_problems,
    create_agent_env,
    git_layout,
    inspect_python,
    pinned_version,
    venv_python,
)
from repopilot_eval.build import build_task
from repopilot_eval.fixsplit import RepoSpec
from repopilot_eval.freeze import (
    MANIFEST_FILE,
    freeze_problems,
    verify_manifest,
    write_manifest,
)
from repopilot_eval.gitenv import force_rmtree, git_ok, git_text
from repopilot_eval.kitlint import kit_texts, leak_problems, static_problems
from repopilot_eval.leaklint import blocking, load_material
from repopilot_eval.protocol import (
    FOLLOW_UP_FILE,
    KIT_TAG,
    PROTOCOL_FILE,
    V2_FILE,
    V2_KIT_TAG,
    problems_for_test_runs,
    problems_for_v2_runs,
)
from repopilot_eval.rag import (
    bm25_benchmark,
    check_golden,
    golden_index,
    golden_review_sheet,
    load_golden,
    render_rag_report,
    run_rag_eval,
)
from repopilot_eval.report import build_report, latest_attempts, render_report
from repopilot_eval.repro import check_repro
from repopilot_eval.review import (
    ReviewError,
    acknowledge,
    issue_path,
    lint_task,
    record_review,
    write_review_sheet,
)
from repopilot_eval.runner import (
    CLAUDE_VERSION,
    EvalConfig,
    check_version,
    prepare_run,
    reaudit,
    run_one,
)
from repopilot_eval.runset import create_runset, load_runset, next_runs, save_runset
from repopilot_eval.sanitize import default_replacements, sanitize_obj
from repopilot_eval.task import GOLD_PATCH, SPLIT_FOR_KIND, TASK_FILE, TASK_ID, load_task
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
    optional = {
        key: (tuple(repo[key]) if isinstance(repo[key], list) else repo[key])
        for key in (
            "pytest_args",
            "test_scope",
            "timeout_s",
            "requirements",
            "agent_venv",
            "workspace_package",
            "patch_excludes",
        )
        if key in repo
    }
    if optional.get("test_scope", "suite") not in ("suite", "hidden_files"):
        raise ValueError(f"{path}: test_scope must be suite or hidden_files")
    spec = RepoSpec(
        name=repo["name"],
        url=repo["url"],
        test_prefixes=tuple(repo["test_prefixes"]),
        source_prefixes=tuple(repo["source_prefixes"]),
        probe_module=repo["probe_module"],
        **optional,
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
    timeout = args.timeout if args.timeout is not None else cands.spec.timeout_s
    return EvalSettings(cands.mirror, python, _under(root, args.work_dir), root, timeout)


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


def cmd_rag_bench(args, root: Path, cands: Candidates) -> int:
    """Time the kit's BM25 path on this machine, at the golden commit, over the golden questions."""
    import platform

    from repopilot_eval.checkout import make_isolated_checkout

    golden = load_golden(_under(root, args.golden))
    commit = git_text(["rev-parse", golden.commit], cwd=cands.mirror).strip()
    checkout = _under(root, args.work_dir) / "rag" / f"checkout-{commit[:12]}"
    if not checkout.exists():
        make_isolated_checkout(cands.mirror, commit, checkout)
    questions = [question.question for question in golden.questions]
    result = bm25_benchmark(checkout, questions, builds=args.builds, repeats=args.repeats)
    record = {
        "measured_on": time.strftime("%Y-%m-%d"),
        "commit": commit,
        "machine": {
            "processor": platform.processor(),
            "cpus": os.cpu_count(),
            "system": f"{platform.system()} {platform.release()}",
            "python": platform.python_version(),
        },
        "method": (
            f"{args.builds} index and engine builds of an isolated checkout at the golden commit, "
            f"then {args.repeats} rounds of the {len(questions)} golden questions (k = 10) after "
            "one warm-up query; peak heap from tracemalloc during one more index build"
        ),
        **result,
    }
    out = _under(root, Path("eval/rag/results")) / "bm25-benchmark.json"
    out.write_bytes((json.dumps(record, indent=2) + "\n").encode("utf-8"))
    print(json.dumps(result, indent=2))
    print(f"wrote {out.relative_to(root)}")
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


def _agent_env_report(root: Path, spec: RepoSpec) -> tuple[dict, list[str]]:
    info = inspect_python(venv_python(root / spec.agent_venv))
    pytest_pin = pinned_version(root / spec.requirements_path, "pytest")
    return info, agent_env_problems(info, python_version="3.12", pytest_version=pytest_pin)


def cmd_agent_env(args, root: Path, cands: Candidates) -> int:
    venv = root / cands.spec.agent_venv
    if args.create:
        # The project's rule: virtual environments are created with `py -3.12` on Windows.
        base = ["py", "-3.12"] if os.name == "nt" and shutil.which("py") else [sys.executable]
        create_agent_env(venv, root / cands.spec.requirements_path, base)
    elif not venv_python(venv).exists():
        raise FileNotFoundError(f"{venv} doesn't exist; create it with `agent-env --create`")
    info, problems = _agent_env_report(root, cands.spec)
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
    agent_venv = cands.spec.agent_venv
    if not venv_python(root / agent_venv).exists():
        raise FileNotFoundError(f"{agent_venv} doesn't exist; create it with `agent-env --create`")
    info, problems = _agent_env_report(root, cands.spec)
    if problems:
        raise ValueError(f"{agent_venv} isn't ready: " + "; ".join(problems))
    task = load_task(_under(root, args.tasks_dir) / args.task)
    setup = smoke.SmokeSetup(
        root=root,
        claude=Path(claude),
        git=git_layout(Path(git)),
        agent_python=venv_python(root / cands.spec.agent_venv),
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
    _info, problems = _agent_env_report(root, cands.spec)
    if problems:
        raise ValueError(f"{cands.spec.agent_venv} isn't ready: " + "; ".join(problems))
    task = load_task(_under(root, args.tasks_dir) / args.task)
    setup = smoke.SmokeSetup(
        root=root,
        claude=Path(claude),
        git=git_layout(Path(git)),
        agent_python=venv_python(root / cands.spec.agent_venv),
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
            setup,
            work / args.reevaluate,
            args.reevaluate,
            task_id=args.task,
            package=cands.spec.package_prefix,
        )
        return _print_kit_smoke_report(root, report)
    run_id = smoke.new_run_id()
    route = kitsmoke.ROUTES[args.route]
    if args.dry_run:
        prepared = kitsmoke.prepare(setup, work / run_id, route)
        print(f"prepared {run_id} ({route.name} route): {prepared['index_build']}")
        print(json.dumps(prepared["command"], indent=2))
        return 0
    if not args.allow_agent_runs:
        print(
            "refusing to start Claude Code: the session is an agent run. Pass --allow-agent-runs."
        )
        return 2
    print(f"{run_id}: running ({route.name} route)", flush=True)
    record = kitsmoke.run_session(setup, work / run_id, route)
    print(f"{run_id}: exit {record['exit_code']}, {record['duration_s']} s", flush=True)
    report = kitsmoke.evaluate_run(
        setup, work / run_id, run_id, task_id=args.task, package=cands.spec.package_prefix
    )
    return _print_kit_smoke_report(root, report)


RUNS_DIR = Path("eval") / "runs"
KIT_PATHS = ("plugin", "src/repopilot")


def split_of(tasks: list[str]) -> str:
    """A run set's split. It never mixes dev and test tasks."""
    splits = set()
    for task in tasks:
        match = TASK_ID.match(task)
        if not match:
            raise ValueError(f"not a task id: {task}")
        splits.add(SPLIT_FOR_KIND[match["kind"]])
    if len(splits) != 1:
        raise ValueError(f"a run set never mixes dev and test tasks: {', '.join(tasks)}")
    return splits.pop()


def kit_commit(root: Path) -> str:
    """HEAD, after checking that the kit (``plugin/``, ``src/repopilot/``) is all committed."""
    status = git_text(["status", "--porcelain", "--", *KIT_PATHS], cwd=root)
    if status.strip():
        raise ValueError(f"the kit has uncommitted changes; commit them first:\n{status}")
    return git_text(["rev-parse", "HEAD"], cwd=root).strip()


def kit_trees(root: Path, rev: str = "HEAD") -> dict[str, str]:
    """The git tree of each kit folder at ``rev``: the same kit gives the same trees."""
    return {path: git_text(["rev-parse", f"{rev}:{path}"], cwd=root).strip() for path in KIT_PATHS}


def committed_unchanged(root: Path, path: Path) -> bool:
    """Whether ``path`` is committed and has no uncommitted changes."""
    rel = (path.relative_to(root) if path.is_absolute() else path).as_posix()
    if not git_ok(["ls-files", "--error-unmatch", "--", rel], cwd=root):
        return False
    return not git_text(["status", "--porcelain", "--", rel], cwd=root).strip()


def _test_run_problems(
    root: Path,
    cands: Candidates,
    args,
    *,
    model: str,
    tasks,
    seed: int,
    runset_trees,
    run_set: str,
    round_number: int,
) -> list[str]:
    """What stops a test run set: amendment v2, ``kit-v1``, tasks, seed, and its round."""
    tasks_dir = _under(root, args.tasks_dir)
    valid = sorted(
        entry["id"]
        for entry in cands.tasks
        if entry["split"] == "test" and load_task(tasks_dir / entry["id"]).status == "valid"
    )
    if cands.spec.name != "netaddr":  # eval v2
        v2_tag = f"refs/tags/{V2_KIT_TAG}"
        v2_file = root / V2_FILE
        frozen = (
            verify_manifest(root, tasks_dir) if (tasks_dir / MANIFEST_FILE).exists() else None
        )
        return problems_for_v2_runs(
            repo=cands.spec.name,
            protocol_text=v2_file.read_text(encoding="utf-8") if v2_file.exists() else None,
            protocol_committed=committed_unchanged(root, v2_file),
            model=model,
            tasks=tasks,
            seed=seed,
            valid_test_tasks=valid,
            frozen_problems=frozen,
            kit_tag_trees=kit_trees(root, v2_tag)
            if git_ok(["rev-parse", "--verify", "--quiet", v2_tag], cwd=root)
            else None,
            head_trees=kit_trees(root),
            runset_trees=runset_trees,
            run_set=run_set,
            round_number=round_number,
        )
    tag = f"refs/tags/{KIT_TAG}"
    tagged = git_ok(["rev-parse", "--verify", "--quiet", tag], cwd=root)
    follow = root / FOLLOW_UP_FILE
    return problems_for_test_runs(
        protocol_text=(root / PROTOCOL_FILE).read_text(encoding="utf-8"),
        model=model,
        tasks=tasks,
        seed=seed,
        valid_test_tasks=valid,
        kit_tag_trees=kit_trees(root, tag) if tagged else None,
        head_trees=kit_trees(root),
        runset_trees=runset_trees,
        run_set=run_set,
        round_number=round_number,
        follow_up_text=follow.read_text(encoding="utf-8") if follow.exists() else None,
        follow_up_committed=committed_unchanged(root, follow),
    )


def _eval_config(root: Path, cands: Candidates, args, model: str) -> EvalConfig:
    claude, git = shutil.which("claude"), shutil.which("git")
    if not claude or not git:
        raise FileNotFoundError("claude and git must both be on PATH")
    _info, problems = _agent_env_report(root, cands.spec)
    if problems:
        raise ValueError(f"{cands.spec.agent_venv} isn't ready: " + "; ".join(problems))
    grade_python = default_python(root, cands.spec.name)
    if not grade_python.exists():
        raise FileNotFoundError(f"the grader's environment is missing: {grade_python}")
    return EvalConfig(
        root=root,
        claude_command=(claude,),
        git=git_layout(Path(git)),
        agent_python=venv_python(root / cands.spec.agent_venv),
        repo_python=Path(sys.executable),
        grade_python=grade_python,
        mirror=cands.mirror,
        spec=cands.spec,
        tasks_dir=_under(root, args.tasks_dir),
        model=model,
    )


def cmd_eval_run(args, root: Path, cands: Candidates) -> int:
    path = _under(root, RUNS_DIR) / args.run_set / "run-set.json"
    if path.exists():
        runset = load_runset(path)
        if args.model and args.model != runset.model:
            raise ValueError(f"run set {runset.name} uses {runset.model}, not {args.model}")
        if args.round is not None and args.round != runset.round:
            raise ValueError(f"run set {runset.name} is round {runset.round}, not {args.round}")
    else:
        if not args.tasks or not args.model:
            raise ValueError("a new run set needs --tasks and --model")
        split = split_of(args.tasks)
        seed = args.seed if args.seed is not None else int(time.strftime("%Y%m%d"))
        round_number = args.round if args.round is not None else 1
        if split == "test":
            kit_commit(root)  # refuses uncommitted kit changes
            found = _test_run_problems(
                root,
                cands,
                args,
                model=args.model,
                tasks=args.tasks,
                seed=seed,
                runset_trees=kit_trees(root),
                run_set=args.run_set,
                round_number=round_number,
            )
            if found:
                raise ValueError("this test run set can't start: " + "; ".join(found))
        runset = create_runset(
            path,
            name=args.run_set,
            split=split,
            model=args.model,
            tasks=args.tasks,
            seed=seed,
            claude_code_version=CLAUDE_VERSION,
            kit_commit=kit_commit(root),
            kit_trees=kit_trees(root),
            round_number=round_number,
        )
        print(
            f"created run set {runset.name}: round {runset.round}, seed {runset.seed},"
            f" order {runset.order}"
        )
    kit_commit(root)  # refuses uncommitted kit changes
    if runset.split == "test":
        found = _test_run_problems(
            root,
            cands,
            args,
            model=runset.model,
            tasks=runset.tasks,
            seed=runset.seed,
            runset_trees=runset.kit_trees,
            run_set=runset.name,
            round_number=runset.round,
        )
        if found:
            raise ValueError(f"test run set {runset.name} can't run: " + "; ".join(found))
    if kit_trees(root) != runset.kit_trees:
        raise ValueError(f"the kit changed since run set {runset.name} began; start a new one")
    config = _eval_config(root, cands, args, runset.model)
    check_version(config)
    todo = next_runs(runset, rerun=tuple(args.rerun) if args.rerun else None)
    if args.limit is not None:
        todo = todo[: args.limit]
    print(f"{runset.name}: {len(todo)} run(s) to make: " + ", ".join(f"{t}/{a}" for t, a in todo))
    if args.dry_run:
        dry = dataclasses.replace(config, work_dir=Path(".work") / "eval-dry")
        replacements = default_replacements(root)
        for task, arm in todo:
            target = root / dry.work_dir / runset.name / task / arm
            if target.exists():
                force_rmtree(target)
            attempt = runset.runs[f"{task}/{arm}"].get("attempts", 0) + 1
            prepared = prepare_run(dry, runset.name, task, arm, attempt)
            print(f"--- {task}/{arm}, attempt {attempt}")
            print(json.dumps(sanitize_obj(prepared.command, replacements)))
            print(
                f"prompt: {len(prepared.prompt)} characters; env: {', '.join(sorted(prepared.env))}"
            )
        return 0
    if not args.allow_agent_runs:
        print("refusing to start Claude Code: each run is an agent run. Pass --allow-agent-runs.")
        return 2
    return run_queue(config, path, todo)


def run_queue(config: EvalConfig, path: Path, todo: list[tuple[str, str]]) -> int:
    """Run ``todo`` in order. An infrastructure error stops the set: its cause may hit the rest."""
    for task, arm in todo:
        print(f"{task}/{arm}: running", flush=True)
        summary = run_one(config, path, task, arm)
        print(f"{task}/{arm}: {summary}", flush=True)
        if summary["status"] == "infra":
            print(
                f"stopping at an infrastructure error. Once its cause clears, rerun it with"
                f" --rerun {task} {arm}, then resume the set.",
                flush=True,
            )
            return 1
    return 0


def cmd_eval_report(args, root: Path, cands: Candidates) -> int:
    runset_dir = _under(root, RUNS_DIR) / args.run_set
    if args.reaudit:
        path = runset_dir / "run-set.json"
        runset = load_runset(path)
        for (task, arm), run in latest_attempts(runset_dir).items():
            audit = reaudit(root, runset.name, task, arm, run["attempt"])
            record = json.loads(
                (runset_dir / task / arm / f"attempt-{run['attempt']}" / "run.json").read_text(
                    encoding="utf-8"
                )
            )
            runset.runs[f"{task}/{arm}"]["resolved"] = record["resolved"]
            print(f"{task}/{arm}: audited again, ok {audit['ok']}, review {len(audit['review'])}")
        save_runset(path, runset)
    report = build_report(runset_dir)
    (runset_dir / "report.json").write_bytes((json.dumps(report, indent=2) + "\n").encode("utf-8"))
    text = render_report(report)
    (runset_dir / "REPORT.md").write_bytes(text.encode("utf-8"))
    print(text)
    return 0


def cmd_kit_equivalence(args, root: Path, cands: Candidates) -> int:
    """Record the kit's outputs for the fixed calls on a checkout, or compare two recordings."""
    from repopilot_eval import kitequiv

    if args.compare:
        old, new = (json.loads(Path(p).read_text(encoding="utf-8")) for p in args.compare)
        found = kitequiv.differences(old, new)
        for call in found:
            print(f"differs: {call}")
        print(f"{len(old['calls'])} calls, {len(found)} differ")
        return 1 if found else 0
    if not args.repo or not args.ws or not args.out:
        raise ValueError("kit-equivalence needs --repo, --ws and --out (or --compare A B)")
    calls = kitequiv.load_calls(root / kitequiv.CALLS_FILE, args.repo)
    index_dir = _under(root, args.work_dir) / "kit-equivalence" / f"{args.repo}-index"
    if index_dir.exists():
        force_rmtree(index_dir)
    record = kitequiv.run_calls(Path(sys.executable), args.ws.resolve(), index_dir, calls)
    out = args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes((json.dumps(record, indent=2) + "\n").encode("utf-8"))
    print(
        f"index {record['index_s']} s; "
        + ", ".join(f"{c['tool']} {c['seconds']} s" for c in record["calls"])
    )
    return 0


def _print_kit_smoke_report(root: Path, report: dict) -> int:
    json_path, md_path = kitsmoke.write_results(root, report, key=report["key"])
    for name, check in report["checks"].items():
        print(f"{name}: {check['status']} {check['detail']}")
    print(f"passed: {report['passed']}; results: {json_path.name}, {md_path.name}")
    return 0 if report["passed"] else 1


def cmd_qa_smoke(args, root: Path, cands: Candidates) -> int:
    claude, git = shutil.which("claude"), shutil.which("git")
    if not claude or not git:
        raise FileNotFoundError("claude and git must both be on PATH")
    layout = git_layout(Path(git))
    env, _dropped = qasmoke.eval_environment(os.environ, git=layout)

    def version() -> str:
        return smoke._run_text([claude, "--version"], env=env, cwd=root)["stdout"].strip()

    if args.reevaluate:
        return _qa_smoke_results(root, root / qasmoke.WORK_DIR / args.reevaluate)
    if version() != CLAUDE_VERSION:
        raise ValueError(f"claude --version isn't {CLAUDE_VERSION!r}: the version is pinned")
    run_id = smoke.new_run_id()
    work = root / qasmoke.WORK_DIR / run_id
    logs = work / "logs"
    logs.mkdir(parents=True)
    plugin = work / "plugin"
    deviations = qasmoke.stage_plugin(
        root, plugin, python=Path(sys.executable), server_log=logs / "mcp.jsonl"
    )
    validate = smoke._run_text(
        [claude, "plugin", "validate", "--strict", str(plugin)], env=env, cwd=root
    )
    print(f"plugin validate (the staged copy): exit {validate['exit_code']}")
    if validate["exit_code"] != 0:
        print(validate["stdout"] + validate["stderr"])
        return 1
    commit = qasmoke.golden_commit(root)
    staged = qasmoke.stage_case(
        root, args.case, plugin / qasmoke.EVAL_DIR, mirror=cands.mirror, commit=commit
    )
    checked = qasmoke.check_scaffold(
        layout.bash, staged / qasmoke.SCAFFOLD, work / "scaffold-check" / "ws"
    )
    print(f"scaffold under Git Bash: exit {checked['exit_code']}, head {checked['head']}")
    if checked["exit_code"] != 0 or checked["head"] != commit or checked["remotes"]:
        print(f"the scaffold check failed: {checked}")
        return 1
    command = qasmoke.eval_command(
        Path(claude),
        plugin,
        work / "results",
        model=args.model,
        judge_model=args.judge_model,
        runs=args.runs,
    )
    replacements = default_replacements(root)
    print(json.dumps(sanitize_obj(command, replacements)))
    print(f"env: {', '.join(sorted(env))}")
    record = {
        **qasmoke.new_report(
            run_id,
            case=args.case,
            commit=commit,
            model=args.model,
            judge_model=args.judge_model,
            runs=args.runs,
        ),
        "deviations": deviations,
        "scaffold_check": checked,
        "env_names": sorted(env),
    }
    if args.dry_run:
        return 0
    if not args.allow_agent_runs:
        print("refusing to start claude plugin eval: it makes agent runs. Pass --allow-agent-runs.")
        return 2
    print(f"{run_id}: running claude plugin eval", flush=True)
    outcome = qasmoke.run_eval(command, env=env, cwd=work, logs=logs, timeout_s=args.timeout)
    record["eval"] = {**outcome, "command": command, "version_after": version()}
    (logs / "record.json").write_bytes((json.dumps(record, indent=2) + "\n").encode("utf-8"))
    return _qa_smoke_results(root, work)


def _qa_smoke_results(root: Path, work: Path) -> int:
    """Summarize a saved ``plugin eval`` run from its files alone, and write the results."""
    logs = work / "logs"
    record = json.loads((logs / "record.json").read_text(encoding="utf-8"))
    aggregate_path = work / "results" / "aggregate-result.json"
    aggregate = (
        json.loads(aggregate_path.read_text(encoding="utf-8")) if aggregate_path.exists() else None
    )
    log = logs / "mcp.jsonl"
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    server_log = [json.loads(line) for line in lines if line.strip()]
    record["summary"] = qasmoke.summarize(aggregate or {}, server_log)
    paths = qasmoke.write_results(root, record, aggregate)
    print(qasmoke.render_summary(sanitize_obj(record, default_replacements(root))))
    print("results: " + ", ".join(path.name for path in paths))
    return 0 if aggregate is not None else 1


def cmd_final_report(args, root: Path, cands: Candidates) -> int:
    """docs/results from committed data alone: results.json and the charts (Phase 4)."""
    path = analysis.write_results(root)
    results = json.loads(path.read_text(encoding="utf-8"))
    for chart in charts.write_charts(results, root / analysis.RESULTS_DIR):
        print(f"wrote {chart.relative_to(root)}")
    for dataset in analysis.write_share_datasets(results, root / analysis.SHARE_DIR):
        print(f"wrote {dataset.relative_to(root)}")
    for name, check in results["equivalence"].items():
        verdict = "equivalent" if not check["unexpected"] and not check["problems"] else "NOT"
        print(f"arm equivalence, {name}: {check['pairs']} pairs, {verdict}")
        for task, found in {**check["unexpected"], **check["problems"]}.items():
            print(f"  {task}: {'; '.join(found)}")
    print(f"wrote {path.relative_to(root)}")
    ok = all(not c["unexpected"] and not c["problems"] for c in results["equivalence"].values())
    return 0 if ok else 1


def cmd_writeup(args, root: Path, cands: Candidates) -> int:
    """The Word document: WRITEUP.md filled from results.json, pandoc, then a Word pass."""
    document, record = root / writeup.DOCUMENT, root / writeup.BUILD_RECORD
    if writeup.edited_since_build(document, record) and not args.force:
        print(
            f"{document.relative_to(root)} has changed since it was built (edited?), so it isn't "
            "overwritten. Save the edits under another name, or pass --force."
        )
        return 1
    results_path = root / analysis.RESULTS_DIR / analysis.RESULTS_FILE
    results = json.loads(results_path.read_text(encoding="utf-8"))
    work = root / writeup.WORK
    work.mkdir(parents=True, exist_ok=True)
    print(f"figures: {len(writeup.render_figures(root, work / 'png'))} PNGs from docs/results")
    shots = writeup.copy_shots(root, work / writeup.DEMO_DIR.name)
    print(f"screenshots: {len(shots)} from {writeup.DEMO_DIR.as_posix()}")
    source = (root / writeup.SOURCE).read_text(encoding="utf-8")
    filled = work / "WRITEUP.md"
    text = writeup.fill(source, results, figures=Path("png"), shots=shots)
    filled.write_bytes(text.encode("utf-8"))
    raw = work / "raw.docx"
    writeup.run_pandoc(filled, raw)
    built = work / writeup.DOCUMENT.name
    print(f"Word pass: {writeup.run_word_pass(raw, built, work / 'check.pdf')}")
    writeup.set_authors(built)
    problems = writeup.docx_problems(built, home=Path.home())
    for problem in problems:
        print(f"problem: {problem}")
    if problems:
        return 1
    if writeup.open_in_word(document):
        print(
            f"built and checked {built.relative_to(root)}, but {document.relative_to(root)} is "
            "open in Word: close it and run writeup again to publish."
        )
        return 2
    writeup.publish(built, document, record)
    check = (work / "check.pdf").relative_to(root)
    print(f"wrote {document.relative_to(root)}; layout check: {check}")
    return 0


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
    "rag-bench": cmd_rag_bench,
    "kit-lint": cmd_kit_lint,
    "kit-smoke": cmd_kit_smoke,
    "kit-equivalence": cmd_kit_equivalence,
    "qa-smoke": cmd_qa_smoke,
    "final-report": cmd_final_report,
    "writeup": cmd_writeup,
    "eval-run": cmd_eval_run,
    "eval-report": cmd_eval_report,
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
            "--timeout",
            type=float,
            help=f"hard limit per test run, s (default: the repo's, else {DEFAULT_TIMEOUT_S:g})",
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
    bench = commands.add_parser("rag-bench", help="time the kit's BM25 index and queries")
    bench.add_argument("--golden", type=Path, default=Path("eval/rag/golden-v1.yaml"))
    bench.add_argument("--builds", type=int, default=5)
    bench.add_argument("--repeats", type=int, default=5)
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

    eval_run = commands.add_parser(
        "eval-run", help="make the runs of a run set (each one an agent run)"
    )
    eval_run.add_argument("--run-set", required=True, help="the run set's name, e.g. pilot-haiku")
    eval_run.add_argument("--tasks", nargs="+", metavar="TASK_ID", help="for a new run set")
    eval_run.add_argument("--model", help="the full model ID, for a new run set")
    eval_run.add_argument("--seed", type=int, help="the arm-order seed (default: today, YYYYMMDD)")
    eval_run.add_argument(
        "--round", type=int, help="for a new run set: its round (eval/PROTOCOL-rounds.md)"
    )
    eval_run.add_argument("--limit", type=int, help="make at most this many runs now")
    eval_run.add_argument(
        "--rerun", nargs=2, metavar=("TASK", "ARM"), help="rerun one infrastructure error"
    )
    eval_mode = eval_run.add_mutually_exclusive_group()
    eval_mode.add_argument("--dry-run", action="store_true", help="prepare the runs, start none")
    eval_mode.add_argument(
        "--allow-agent-runs", action="store_true", help="really start the Claude Code sessions"
    )
    eval_report = commands.add_parser("eval-report", help="write a run set's report")
    eval_report.add_argument("--run-set", required=True)
    eval_report.add_argument(
        "--reaudit", action="store_true", help="audit each saved run again from its raw logs first"
    )
    commands.add_parser(
        "final-report", help="rebuild docs/results (results.json, charts) from committed data"
    )
    writeup_cmd = commands.add_parser("writeup", help="build the write-up's Word document")
    writeup_cmd.add_argument(
        "--force", action="store_true", help="overwrite the document even if it was edited"
    )

    kit_equiv = commands.add_parser(
        "kit-equivalence", help="record the kit's outputs for fixed calls, or compare two runs"
    )
    kit_equiv.add_argument("--repo", help="the calls to make: a key of calls.yaml")
    kit_equiv.add_argument("--ws", type=Path, help="the checkout to index and serve")
    kit_equiv.add_argument("--out", type=Path, help="where to write the recording")
    kit_equiv.add_argument("--compare", nargs=2, type=Path, metavar=("OLD", "NEW"))

    kit_smoke = commands.add_parser("kit-smoke", help="the kit smoke test (one agent run)")
    kit_smoke.add_argument("--task", required=True, help="dev task whose base to use")
    kit_smoke.add_argument("--model", default="claude-haiku-5-5")
    kit_smoke.add_argument("--max-turns", type=int, default=20)
    kit_smoke.add_argument("--timeout", type=float, default=300.0, help="wall clock, s")
    kit_smoke.add_argument("--budget", type=float, default=0.5, help="--max-budget-usd")
    kit_smoke.add_argument(
        "--route",
        choices=sorted(kitsmoke.ROUTES),
        default="mcp-config",
        help="the server through --mcp-config (the eval's route) or the plugin's own .mcp.json",
    )
    kit_mode = kit_smoke.add_mutually_exclusive_group()
    kit_mode.add_argument("--dry-run", action="store_true", help="prepare a run, start nothing")
    kit_mode.add_argument("--reevaluate", metavar="RUN_ID", help="judge a saved run again")
    kit_mode.add_argument(
        "--allow-agent-runs", action="store_true", help="really start the Claude Code session"
    )

    qa_smoke = commands.add_parser(
        "qa-smoke", help="the Q&A smoke test on claude plugin eval (agent runs)"
    )
    qa_smoke.add_argument("--case", default=qasmoke.DEFAULT_CASE, help="a case in eval/qa/cases")
    qa_smoke.add_argument("--model", default="claude-haiku-5-5")
    qa_smoke.add_argument("--judge-model", default="claude-haiku-5-5")
    qa_smoke.add_argument("--runs", type=int, default=1, help="runs per arm")
    qa_smoke.add_argument("--timeout", type=float, default=1800.0, help="the whole eval, s")
    qa_mode = qa_smoke.add_mutually_exclusive_group()
    qa_mode.add_argument("--dry-run", action="store_true", help="stage and check, run nothing")
    qa_mode.add_argument("--reevaluate", metavar="RUN_ID", help="summarize a saved run again")
    qa_mode.add_argument(
        "--allow-agent-runs", action="store_true", help="really start claude plugin eval"
    )

    agent_env = commands.add_parser(
        "agent-env", help="check (or --create) the agent's Python environment (agent_venv)"
    )
    agent_env.add_argument("--create", action="store_true", help="build the environment first")

    smoke_cmd = commands.add_parser("smoke", help="the isolation smoke test (agent runs)")
    smoke_cmd.add_argument(
        "--sessions", nargs="+", default=list(smoke.SESSIONS), choices=list(smoke.SESSIONS)
    )
    smoke_cmd.add_argument("--task", required=True, help="dev task whose base to use")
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

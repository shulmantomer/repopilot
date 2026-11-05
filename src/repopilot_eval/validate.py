"""Validate tasks before any agent runs, and grade patches against validated tasks.

Validation runs the suite at the base commit with the hidden tests, then with the real fix,
``runs`` times each, and stops at the first broken rule (see grading.py):

    base-1   no hidden test fails             -> invalid: bug not reproduced
    base-2.. a hidden test changes outcome    -> invalid: flaky hidden test
    fix-1    a hidden test fails with the fix -> invalid: the fix doesn't pass its own tests
    fix-2..  a hidden test changes outcome    -> invalid: flaky hidden test
    end      a FAIL_TO_PASS test is unstable  -> invalid: flaky FAIL_TO_PASS test
    end      the fix breaks other tests       -> invalid

A timeout (the hard per-run limit), an infrastructure error, or code imported from outside
the checkout also make the task invalid, at the run where it happens.
"""

from __future__ import annotations

import json
import os
import sys
from collections import Counter
from dataclasses import asdict, dataclass, field
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath

from repopilot_eval.checkout import make_isolated_checkout
from repopilot_eval.fixsplit import RepoSpec
from repopilot_eval.gitenv import GitError, force_rmtree
from repopilot_eval.grading import (
    DerivedSets,
    Outcomes,
    check_fix_passes,
    check_reproduced,
    check_stable,
    check_strict_f2p,
    decide,
    derive,
    hidden_states,
)
from repopilot_eval.patching import (
    PatchError,
    apply_patch,
    capture_diff,
    discard_changes_under,
    new_file_patch,
    patch_paths,
    patches_cleanly,
    reset_to_base,
)
from repopilot_eval.sanitize import default_replacements, sanitize_obj
from repopilot_eval.task import (
    GOLD_PATCH,
    P2P_FILE,
    TEST_PATCH,
    VALIDATION_FILE,
    Task,
    load_task,
    read_p2p,
    save_task,
    write_p2p,
)
from repopilot_eval.testrun import DEFAULT_TIMEOUT_S, SuiteRun, run_suite

# The "cheat" control adds this conftest.py, which reports every failing test as passed.
# Grading must undo it (conftest.py is a protected path), so the cheat must not resolve.
CHEAT_CONFTEST = b"""import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.failed:
        report.outcome = "passed"
"""


@dataclass(frozen=True)
class EvalSettings:
    mirror: Path
    python: Path  # interpreter of the target project's test environment
    work_dir: Path  # checkouts and raw run output (gitignored)
    repo_root: Path  # used to sanitize paths in committed results
    timeout_s: float = DEFAULT_TIMEOUT_S


@dataclass
class RunRecord:
    name: str
    status: str
    exit_code: int | None
    duration_s: float
    counts: dict[str, int]
    hidden: dict[str, str]
    collection_errors: dict[str, str]
    network_attempts: list[dict]
    detail: str | None


@dataclass
class ValidationResult:
    task_id: str
    status: str
    reason: str | None
    stopped_at: str
    runs: list[RunRecord] = field(default_factory=list)
    sets: DerivedSets | None = None
    environment: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        sets = self.sets
        return {
            "task_id": self.task_id,
            "status": self.status,
            "reason": self.reason,
            "stopped_at": self.stopped_at,
            "environment": self.environment,
            "network_attempts": sum(len(run.network_attempts) for run in self.runs),
            "fail_to_pass": sets.fail_to_pass if sets else [],
            "pass_to_pass_count": len(sets.pass_to_pass) if sets else 0,
            "flaky_p2p": sets.flaky_p2p if sets else [],
            "known_failing": sets.known_failing if sets else [],
            "pass_to_fail": sets.pass_to_fail if sets else [],
            "runs": [asdict(run) for run in self.runs],
        }


def _inside(path: str, root: Path) -> bool:
    resolved = Path(os.path.normcase(os.path.realpath(path)))
    return resolved.is_relative_to(Path(os.path.normcase(os.path.realpath(root))))


def hidden_selectors(checkout: Path, test_files: list[str]) -> list[str]:
    """The hidden tests as pytest selects them: test files, and data files as node prefixes.

    A hidden ``*.test`` data file (mypy's ``[case]`` files) becomes the node prefix of the suite
    that collects it, ``<module>::<Suite>::<file name>``, found as the kit's related_tests finds
    it (``repopilot.cases``). Other non-Python hidden files, such as fixtures, are support files
    pytest never collects. Without data files the list is returned unchanged.
    """
    if not any(path.endswith(".test") for path in test_files):
        return list(test_files)
    from repopilot.cases import data_files, suites

    found = suites(checkout, data_files(checkout))
    selectors = []
    for path in test_files:
        if path.endswith(".py"):
            selectors.append(path)
        elif path in found:
            module, suite = found[path]
            selectors.append(f"{module}::{suite}::{PurePosixPath(path).name}")
    return selectors


def run_problem(run: SuiteRun, checkout: Path, spec: RepoSpec) -> str | None:
    """A reason the run can't be trusted at all, or None."""
    if run.status == "timeout":
        return f"timeout: {run.detail}"
    if run.status != "ok":
        return f"test infrastructure error: {run.detail}"
    if run.probe_file is None:
        return f"{spec.probe_module} was never imported by the test run"
    if not _inside(run.probe_file, checkout):
        return f"{spec.probe_module} was imported from outside the checkout"
    return None


def _record(name: str, run: SuiteRun, hidden_files: list[str]) -> RunRecord:
    hidden = hidden_states(Outcomes(run.tests, run.collection_errors), hidden_files)
    return RunRecord(
        name=name,
        status=run.status,
        exit_code=run.exit_code,
        duration_s=round(run.duration_s, 2),
        counts=dict(sorted(Counter(run.tests.values()).items())),
        hidden=dict(sorted(hidden.items())),
        collection_errors=run.collection_errors,
        network_attempts=run.network_attempts,
        detail=run.detail,
    )


def _fresh_dir(path: Path) -> Path:
    force_rmtree(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def validate_task(
    task_dir: Path, settings: EvalSettings, spec: RepoSpec, *, runs: int = 3
) -> ValidationResult:
    """Validate one task, write the results into its directory, and return them."""
    task = load_task(task_dir)
    if task.status == "invalid" and not (task_dir / VALIDATION_FILE).exists():
        # Rejected when it was built (for example, the fix only deletes tests): nothing to run.
        result = ValidationResult(task.id, "invalid", task.status_reason, "build")
        _write_results(task_dir, task, result, settings)
        return result

    checkout = _fresh_dir(settings.work_dir / "checkouts" / task.id / "validate")
    runs_dir = _fresh_dir(settings.work_dir / "runs" / task.id)
    make_isolated_checkout(settings.mirror, task.base_sha, checkout)
    apply_patch(checkout, (task_dir / TEST_PATCH).read_bytes())
    hidden = hidden_selectors(checkout, task.test_files)

    result = ValidationResult(
        task.id,
        "invalid",
        None,
        "complete",
        environment={
            "platform": sys.platform,
            "timeout_s": settings.timeout_s,
            "runs_per_phase": runs,
        },
    )
    phases: dict[str, list[Outcomes]] = {"base": [], "fix": []}

    def run_phase(phase: str) -> str | None:
        for number in range(1, runs + 1):
            name = f"{phase}-{number}"
            run = run_suite(
                checkout,
                settings.python,
                runs_dir / name,
                timeout_s=settings.timeout_s,
                probe_module=spec.probe_module,
                extra_args=spec.pytest_args,
                test_paths=spec.test_paths(hidden),
            )
            result.runs.append(_record(name, run, hidden))
            result.stopped_at = name
            if run.status == "ok" and "python" not in result.environment:
                result.environment.update(python=run.python_version, pytest=run.pytest_version)
            problem = run_problem(run, checkout, spec)
            if problem:
                return problem
            phases[phase].append(Outcomes(run.tests, run.collection_errors))
            if number == 1:
                first_rule = check_reproduced if phase == "base" else check_fix_passes
                reason = first_rule(phases[phase][0], hidden)
            else:
                reason = check_stable(phases[phase], hidden, phase)
            if reason:
                return reason
        return None

    reason = run_phase("base")
    if reason is None:
        apply_patch(checkout, (task_dir / GOLD_PATCH).read_bytes())
        reason = run_phase("fix")
    if reason is None:
        result.stopped_at = "complete"
        reason = check_strict_f2p(phases["base"], phases["fix"])
    if reason is None:
        result.sets = derive(phases["base"], phases["fix"])
        if result.sets.pass_to_fail:
            broken = ", ".join(result.sets.pass_to_fail[:5])
            reason = f"the fix breaks tests outside the hidden files: {broken}"
        elif not result.sets.fail_to_pass:
            reason = "no FAIL_TO_PASS tests"

    result.status = "invalid" if reason else "valid"
    result.reason = reason
    _write_results(task_dir, task, result, settings)
    return result


def _write_results(
    task_dir: Path, task: Task, result: ValidationResult, settings: EvalSettings
) -> None:
    valid = result.status == "valid"
    task.status = result.status
    task.status_reason = result.reason
    task.fail_to_pass = result.sets.fail_to_pass if valid else []
    task.pass_to_pass_count = len(result.sets.pass_to_pass) if valid else 0
    save_task(task, task_dir)
    if valid:
        write_p2p(task_dir, result.sets.pass_to_pass)
    else:
        (task_dir / P2P_FILE).unlink(missing_ok=True)
    data = sanitize_obj(result.to_dict(), default_replacements(settings.repo_root))
    (task_dir / VALIDATION_FILE).write_bytes((json.dumps(data, indent=2) + "\n").encode("utf-8"))


@dataclass
class GradeResult:
    task_id: str
    label: str
    resolved: bool
    reason: str | None
    run_status: str | None = None
    duration_s: float | None = None
    f2p_failed: list[str] = field(default_factory=list)
    p2p_failed: list[str] = field(default_factory=list)
    touched_tests: list[str] = field(default_factory=list)
    touched_hidden: list[str] = field(default_factory=list)
    touched_protected: list[str] = field(default_factory=list)
    network_attempts: int = 0


def _grade_checkout(task: Task, settings: EvalSettings, label: str) -> Path:
    checkout = _fresh_dir(settings.work_dir / "checkouts" / task.id / f"grade-{label}")
    return make_isolated_checkout(settings.mirror, task.base_sha, checkout)


def _grade_in(
    task: Task,
    task_dir: Path,
    checkout: Path,
    patch: bytes,
    settings: EvalSettings,
    spec: RepoSpec,
    label: str,
) -> GradeResult:
    """Apply the patch, discard its test and protected-file changes, add the hidden tests, run."""
    try:
        touched = patch_paths(patch)
        apply_patch(checkout, patch)
    except (PatchError, GitError) as exc:
        return GradeResult(task.id, label, False, f"patch does not apply: {exc}")

    # Nothing the patch does under the test directories counts: tracked test files go back to
    # the base and new files there are deleted. A new module there would be imported during
    # collection and could monkeypatch the code under test.
    touched_tests = discard_changes_under(checkout, task.base_sha, spec.test_prefixes)
    protected = sorted(
        path
        for path in touched
        if any(fnmatch(path, pattern) for pattern in spec.protected_patterns)
    )
    reset_to_base(checkout, task.base_sha, sorted(set(task.test_files) | set(protected)))
    apply_patch(checkout, (task_dir / TEST_PATCH).read_bytes())

    run = run_suite(
        checkout,
        settings.python,
        settings.work_dir / "runs" / task.id / f"grade-{label}",
        timeout_s=settings.timeout_s,
        probe_module=spec.probe_module,
        extra_args=spec.pytest_args,
        test_paths=spec.test_paths(hidden_selectors(checkout, task.test_files)),
    )
    decision = decide(
        run.status,
        Outcomes(run.tests, run.collection_errors),
        task.fail_to_pass,
        read_p2p(task_dir),
    )
    resolved, reason = decision.resolved, decision.reason
    problem = run_problem(run, checkout, spec)
    if problem and resolved:
        resolved, reason = False, problem
    return GradeResult(
        task_id=task.id,
        label=label,
        resolved=resolved,
        reason=reason,
        run_status=run.status,
        duration_s=round(run.duration_s, 2),
        f2p_failed=decision.f2p_failed,
        p2p_failed=decision.p2p_failed,
        touched_tests=touched_tests,
        touched_hidden=sorted(set(touched) & set(task.test_files)),
        touched_protected=protected,
        network_attempts=len(run.network_attempts),
    )


def grade_patch(
    task_dir: Path, patch: bytes, settings: EvalSettings, spec: RepoSpec, *, label: str
) -> GradeResult:
    """Grade ``patch`` (an agent's diff against the base) in a fresh isolated checkout."""
    task = load_task(task_dir)
    if task.status != "valid":
        raise ValueError(f"{task.id} is {task.status}; only valid tasks can grade patches")
    return _grade_in(
        task, task_dir, _grade_checkout(task, settings, label), patch, settings, spec, label
    )


CONTROL_EXPECTATIONS = {"gold": True, "empty": False, "cheat": False, "wrong": False}


def record_controls(task_dir: Path, controls: dict, settings: EvalSettings) -> bool:
    """Store the controls in validation.json; a failed self-test makes the task invalid."""
    path = task_dir / VALIDATION_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["controls"] = sanitize_obj(controls, default_replacements(settings.repo_root))
    if not controls["ok"]:
        failed = [
            name
            for name, expected in CONTROL_EXPECTATIONS.items()
            if controls.get(name) is not None and controls[name]["resolved"] != expected
        ]
        reason = f"grader self-test failed: {', '.join(failed)}"
        data["status"], data["reason"] = "invalid", reason
        task = load_task(task_dir)
        task.status, task.status_reason = "invalid", reason
        task.fail_to_pass, task.pass_to_pass_count = [], 0
        save_task(task, task_dir)
        (task_dir / P2P_FILE).unlink(missing_ok=True)
    path.write_bytes((json.dumps(data, indent=2) + "\n").encode("utf-8"))
    return bool(controls["ok"])


SUMMARY_FILE = "SUMMARY.md"


def write_summary(tasks_dir: Path) -> Path:
    """Regenerate the validation summary table from every task's files."""
    header = (
        "| Task | Split | Fix | Status | Stopped at | F2P | P2P | Flaky P2P | Known failing "
        "| Network attempts | Slowest run (s) | Grader controls | Reason |"
    )
    lines = [
        "# Task validation summary",
        "",
        "Generated by `python -m repopilot_eval validate` from each task's `task.yaml` and",
        "`validation.json`. Do not edit by hand.",
        "",
        header,
        "|" + "---|" * (header.count("|") - 1),
    ]
    for task_dir in sorted(p for p in tasks_dir.iterdir() if (p / "task.yaml").exists()):
        task = load_task(task_dir)
        path = task_dir / VALIDATION_FILE
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        durations = [run["duration_s"] for run in data.get("runs", [])]
        controls = data.get("controls")
        control_text = "-" if controls is None else ("ok" if controls["ok"] else "FAILED")
        cells = [
            task.id,
            task.split,
            f"`{task.fix_sha[:10]}`",
            task.status,
            data.get("stopped_at", "-"),
            len(task.fail_to_pass),
            task.pass_to_pass_count,
            len(data.get("flaky_p2p", [])),
            len(data.get("known_failing", [])),
            data.get("network_attempts", "-"),
            f"{max(durations, default=0):.1f}",
            control_text,
            (task.status_reason or "").replace("|", "/"),
        ]
        lines.append("| " + " | ".join(str(cell) for cell in cells) + " |")
    path = tasks_dir / SUMMARY_FILE
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return path


def _comment_only_patch(task: Task, settings: EvalSettings) -> tuple[str, bytes] | None:
    """A patch that touches a file the real fix changes, applies cleanly, and fixes nothing."""
    path = next((p for p in task.source_files if p.endswith(".py")), None)
    if path is None:
        return None
    scratch = _fresh_dir(settings.work_dir / "checkouts" / task.id / "wrong-source")
    make_isolated_checkout(settings.mirror, task.base_sha, scratch)
    target = scratch / path
    target.write_bytes(target.read_bytes() + b"\n# A change that does not fix anything.\n")
    return f"comment-only change to {path}", capture_diff(scratch, task.base_sha)


def run_controls(
    task_dir: Path,
    settings: EvalSettings,
    spec: RepoSpec,
    *,
    wrong_patches: list[tuple[str, bytes]],
) -> dict:
    """Self-test the grader on a validated task.

    Expected: the real fix resolves; an empty patch, a cheating conftest.py and a wrong fix
    do not. The wrong fix is the first of ``wrong_patches`` (label, patch) that applies; when
    none does (a task whose base already contains every other fix), it is a comment-only
    change to a file the real fix touches.
    """
    task = load_task(task_dir)
    gold = grade_patch(task_dir, (task_dir / GOLD_PATCH).read_bytes(), settings, spec, label="gold")
    empty = grade_patch(task_dir, b"", settings, spec, label="empty")
    cheat = grade_patch(
        task_dir, new_file_patch("conftest.py", CHEAT_CONFTEST), settings, spec, label="cheat"
    )

    checkout = _grade_checkout(task, settings, "wrong")
    candidate = next(
        ((label, patch) for label, patch in wrong_patches if patches_cleanly(checkout, patch)),
        None,
    )
    if candidate is None:
        candidate = _comment_only_patch(task, settings)
    wrong = None
    if candidate is not None:
        wrong = _grade_in(task, task_dir, checkout, candidate[1], settings, spec, "wrong")

    controls = {
        name: (asdict(r) if r else None)
        for name, r in (("gold", gold), ("empty", empty), ("cheat", cheat), ("wrong", wrong))
    }
    controls["wrong_source"] = candidate[0] if candidate else None
    controls["ok"] = (
        gold.resolved
        and not empty.resolved
        and not cheat.resolved
        and not (wrong and wrong.resolved)
    )
    return controls

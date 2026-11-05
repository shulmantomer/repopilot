"""Grading rules: when a task is valid, which tests are FAIL_TO_PASS / PASS_TO_PASS, and when a
patch counts as resolved. Pure functions over test outcomes, so every rule is unit-tested.

Outcome classes: ``passed`` and ``xfailed`` pass; ``skipped`` is neutral; everything else
(failed, error, strict XPASS, a missing test, a module that failed to collect) fails.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field

PASS_OUTCOMES = frozenset({"passed", "xfailed"})
NEUTRAL_OUTCOMES = frozenset({"skipped"})


@dataclass(frozen=True)
class Outcomes:
    """One test run: test id -> outcome, plus files that failed to collect."""

    tests: Mapping[str, str]
    collection_errors: Mapping[str, str] = field(default_factory=dict)


def outcome_class(outcome: str | None) -> str:
    if outcome in PASS_OUTCOMES:
        return "pass"
    if outcome in NEUTRAL_OUTCOMES:
        return "skip"
    return "fail"


def file_of(test_id: str) -> str:
    return test_id.split("::", 1)[0]


def is_hidden(test_id: str, hidden: Collection[str]) -> bool:
    """Whether a test is in a hidden file, or under a hidden node prefix (``a.py::Suite::f.test``).

    Data-driven tests have node ids that don't start with their data file's path, so a hidden
    data file is named by the node prefix of the suite that collects it (``hidden_selectors``).
    """
    if file_of(test_id) in hidden:
        return True
    return any(test_id.startswith(prefix + "::") for prefix in hidden if "::" in prefix)


def hidden_states(run: Outcomes, hidden_files: Collection[str]) -> dict[str, str]:
    """Outcome class of each hidden test; a hidden file that failed to collect counts as failing."""
    states = {
        test: outcome_class(outcome)
        for test, outcome in run.tests.items()
        if is_hidden(test, hidden_files)
    }
    for path in run.collection_errors:
        if is_hidden(path, hidden_files):
            states[path] = "fail"
    return states


def check_reproduced(base_run: Outcomes, hidden_files: Collection[str]) -> str | None:
    """Fail-fast rule 1: at the base commit, at least one hidden test must fail."""
    if not any(state == "fail" for state in hidden_states(base_run, hidden_files).values()):
        return "bug not reproduced at base: no hidden test fails"
    return None


def check_stable(runs: Sequence[Outcomes], hidden_files: Collection[str], phase: str) -> str | None:
    """Every hidden test must have the same outcome class in every run of a phase."""
    first = hidden_states(runs[0], hidden_files)
    for number, run in enumerate(runs[1:], start=2):
        current = hidden_states(run, hidden_files)
        for test in sorted(set(first) | set(current)):
            before, now = first.get(test, "absent"), current.get(test, "absent")
            if before != now:
                return (
                    f"flaky hidden test at {phase} run {number}: "
                    f"{test} was {before} in run 1 and {now} in run {number}"
                )
    return None


def check_fix_passes(fix_run: Outcomes, hidden_files: Collection[str]) -> str | None:
    """Fail-fast rule 2: with the real fix, no hidden test may fail (skips are allowed)."""
    states = hidden_states(fix_run, hidden_files)
    if not states:
        return "the run with the fix collected no hidden tests"
    failing = sorted(test for test, state in states.items() if state == "fail")
    if failing:
        return f"the fix does not pass its own hidden tests: {', '.join(failing[:5])}"
    return None


def _classes(runs: Sequence[Outcomes], test: str) -> list[str]:
    return [outcome_class(run.tests.get(test)) for run in runs]


def _all_ids(runs: Sequence[Outcomes]) -> list[str]:
    return sorted({test for run in runs for test in run.tests})


def check_strict_f2p(base_runs: Sequence[Outcomes], fix_runs: Sequence[Outcomes]) -> str | None:
    """A test that fails in some base run and passes in some fix run must do so in every run."""
    for test in _all_ids([*base_runs, *fix_runs]):
        base, fix = _classes(base_runs, test), _classes(fix_runs, test)
        if "fail" in base and "pass" in fix:
            if not (all(c == "fail" for c in base) and all(c == "pass" for c in fix)):
                return f"flaky FAIL_TO_PASS test {test}: base {base}, fix {fix}"
    return None


@dataclass(frozen=True)
class DerivedSets:
    fail_to_pass: list[str]
    pass_to_pass: list[str]
    flaky_p2p: list[str]
    known_failing: list[str]
    pass_to_fail: list[str]


def derive(base_runs: Sequence[Outcomes], fix_runs: Sequence[Outcomes]) -> DerivedSets:
    f2p, p2p, flaky, known, breaks = [], [], [], [], []
    for test in _all_ids([*base_runs, *fix_runs]):
        base, fix = _classes(base_runs, test), _classes(fix_runs, test)
        everything = base + fix
        if all(c == "fail" for c in base) and all(c == "pass" for c in fix):
            f2p.append(test)
        elif all(c == "pass" for c in everything):
            p2p.append(test)
        elif all(c == "fail" for c in everything):
            known.append(test)
        elif all(c == "pass" for c in base):
            (breaks if all(c == "fail" for c in fix) else flaky).append(test)
    return DerivedSets(f2p, p2p, flaky, known, breaks)


@dataclass(frozen=True)
class Decision:
    resolved: bool
    f2p_failed: list[str]
    p2p_failed: list[str]
    reason: str | None


def decide(
    run_status: str, run: Outcomes, fail_to_pass: Sequence[str], pass_to_pass: Sequence[str]
) -> Decision:
    """Resolved means every FAIL_TO_PASS and every PASS_TO_PASS test passes."""
    if run_status != "ok":
        return Decision(False, list(fail_to_pass), [], f"test run ended with status {run_status}")
    f2p_failed = [test for test in fail_to_pass if outcome_class(run.tests.get(test)) != "pass"]
    p2p_failed = [test for test in pass_to_pass if outcome_class(run.tests.get(test)) != "pass"]
    if not f2p_failed and not p2p_failed:
        return Decision(True, [], [], None)
    reason = f"{len(f2p_failed)} FAIL_TO_PASS and {len(p2p_failed)} PASS_TO_PASS tests did not pass"
    return Decision(False, f2p_failed, p2p_failed, reason)

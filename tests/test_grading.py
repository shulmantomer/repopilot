from repopilot_eval.grading import (
    Outcomes,
    check_fix_passes,
    check_reproduced,
    check_stable,
    check_strict_f2p,
    decide,
    derive,
)

HIDDEN = ["pkg/tests/test_a.py"]
NEW = "pkg/tests/test_a.py::test_new"
OLD = "pkg/tests/test_b.py::test_old"


def run(tests, errors=None):
    return Outcomes(tests, errors or {})


def test_reproduced_when_a_hidden_test_fails_at_base():
    assert check_reproduced(run({NEW: "failed", OLD: "passed"}), HIDDEN) is None


def test_not_reproduced_when_every_hidden_test_passes_at_base():
    assert "not reproduced" in check_reproduced(run({NEW: "passed", OLD: "failed"}), HIDDEN)


def test_a_hidden_file_that_fails_to_collect_counts_as_failing():
    assert (
        check_reproduced(run({OLD: "passed"}, {"pkg/tests/test_a.py": "ImportError"}), HIDDEN)
        is None
    )


def test_stability_check_spots_a_hidden_test_that_changes():
    reason = check_stable([run({NEW: "failed"}), run({NEW: "passed"})], HIDDEN, "base")
    assert reason.startswith("flaky hidden test at base run 2")


def test_stability_check_ignores_tests_outside_the_hidden_files():
    runs = [run({NEW: "failed", OLD: "passed"}), run({NEW: "failed", OLD: "failed"})]
    assert check_stable(runs, HIDDEN, "base") is None


def test_stability_check_treats_failed_and_error_as_the_same_outcome():
    assert check_stable([run({NEW: "failed"}), run({NEW: "error"})], HIDDEN, "base") is None


def test_the_fix_must_pass_its_hidden_tests_but_may_skip_some():
    assert (
        check_fix_passes(run({NEW: "passed", "pkg/tests/test_a.py::test_osx": "skipped"}), HIDDEN)
        is None
    )
    assert "does not pass its own hidden tests" in check_fix_passes(run({NEW: "failed"}), HIDDEN)
    assert "collected no hidden tests" in check_fix_passes(run({OLD: "passed"}), HIDDEN)


def test_strict_f2p_rule_rejects_a_test_that_flips_at_base():
    base = [run({NEW: "failed"}), run({NEW: "failed"}), run({NEW: "passed"})]
    fix = [run({NEW: "passed"})] * 3
    assert check_strict_f2p(base, fix).startswith("flaky FAIL_TO_PASS test")


def test_strict_f2p_rule_rejects_a_test_that_flips_with_the_fix():
    base = [run({NEW: "failed"})] * 3
    fix = [run({NEW: "passed"}), run({NEW: "failed"}), run({NEW: "passed"})]
    assert check_strict_f2p(base, fix).startswith("flaky FAIL_TO_PASS test")


def test_strict_f2p_rule_accepts_a_test_missing_at_base_and_passing_with_the_fix():
    base = [run({OLD: "passed"}, {"pkg/tests/test_a.py": "ImportError"})] * 3
    fix = [run({NEW: "passed", OLD: "passed"})] * 3
    assert check_strict_f2p(base, fix) is None


def test_derive_sorts_tests_into_sets():
    base = [
        run(
            {
                "f2p": "failed",
                "p2p": "passed",
                "known": "failed",
                "breaks": "passed",
                "wobbly": "passed",
                "skip": "skipped",
                "xf": "xfailed",
            }
        )
    ] * 3
    fix = [
        run(
            {
                "f2p": "passed",
                "p2p": "passed",
                "known": "error",
                "breaks": "failed",
                "wobbly": wobble,
                "skip": "skipped",
                "xf": "xfailed",
            }
        )
        for wobble in ("passed", "failed", "passed")
    ]

    sets = derive(base, fix)

    assert sets.fail_to_pass == ["f2p"]
    assert sets.pass_to_pass == ["p2p", "xf"]
    assert sets.known_failing == ["known"]
    assert sets.pass_to_fail == ["breaks"]
    assert sets.flaky_p2p == ["wobbly"]


def test_resolved_only_when_every_f2p_and_p2p_test_passes():
    assert decide("ok", run({"f": "passed", "p": "passed"}), ["f"], ["p"]).resolved

    missing = decide("ok", run({"f": "passed"}), ["f"], ["p"])
    assert not missing.resolved and missing.p2p_failed == ["p"]

    skipped = decide("ok", run({"f": "skipped", "p": "passed"}), ["f"], ["p"])
    assert not skipped.resolved and skipped.f2p_failed == ["f"]


def test_a_timed_out_run_is_never_resolved():
    decision = decide("timeout", run({}), ["f"], [])
    assert not decision.resolved and "timeout" in decision.reason

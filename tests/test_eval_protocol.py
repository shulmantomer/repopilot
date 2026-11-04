"""What the protocol pins for test runs, and the checks a test run set must pass."""

from pathlib import Path

import pytest

from gitfixture import FixtureRepo
from repopilot_eval import cli
from repopilot_eval.protocol import (
    TEST_SEED,
    V2_KIT_TAG,
    V2_MODEL,
    V2_SEED,
    amendment_v2,
    follow_up,
    problems_for_test_runs,
    problems_for_v2_runs,
    round_run_set,
    v2_in_force,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
TEST_TASKS = [f"netaddr-t{n:02d}" for n in range(2, 11)]
TREES = {"plugin": "a" * 40, "src/repopilot": "b" * 40}

FINAL = """## 10. Amendments
### Amendment v2 (2026-10-11)
**Status: in force from 2026-10-11.**

2. **The model:** `claude-haiku-5-5`, picked by Tomer.
3. **The command line**
"""


def test_the_amendment_is_read_from_its_heading_and_model_line():
    draft = FINAL.replace("(2026-10-11)", "(DRAFT, 2026-10-11)")

    assert amendment_v2(FINAL).in_force is True and amendment_v2(FINAL).model == "claude-haiku-5-5"
    assert amendment_v2(draft).in_force is False
    assert amendment_v2("## 10. Amendments\n*No amendments yet.*\n").model is None


def test_the_real_protocol_has_amendment_v2_in_force_with_haiku():
    text = (REPO_ROOT / "eval" / "PROTOCOL.md").read_text(encoding="utf-8")

    assert amendment_v2(text).in_force is True and amendment_v2(text).model == "claude-haiku-5-5"


def problems(**overrides):
    fields = {
        "protocol_text": FINAL,
        "model": "claude-haiku-5-5",
        "tasks": TEST_TASKS,
        "seed": TEST_SEED,
        "valid_test_tasks": TEST_TASKS,
        "kit_tag_trees": TREES,
        "head_trees": TREES,
        "runset_trees": TREES,
        "run_set": "test-haiku",
    }
    return problems_for_test_runs(**{**fields, **overrides})


def test_a_run_set_that_matches_the_protocol_passes():
    assert problems() == []


@pytest.mark.parametrize(
    "overrides, expected",
    [
        ({"protocol_text": FINAL.replace("(2026", "(DRAFT, 2026")}, "isn't in force"),
        ({"model": "claude-sonnet-5-5"}, "names claude-haiku-5-5"),
        ({"kit_tag_trees": None}, "no kit-v1 tag"),
        ({"head_trees": {**TREES, "plugin": "c" * 40}}, "HEAD isn't kit-v1"),
        ({"runset_trees": {**TREES, "plugin": "c" * 40}}, "began on another kit"),
        ({"tasks": TEST_TASKS[:3]}, "exactly"),
        ({"tasks": list(reversed(TEST_TASKS))}, "exactly"),
        ({"seed": 7}, "seed 20261010"),
        ({"run_set": "test-haiku-again"}, "test-haiku"),
    ],
)
def test_each_mismatch_is_named(overrides, expected):
    found = problems(**overrides)

    assert len(found) == 1 and expected in found[0], found


def test_a_run_set_stops_at_its_first_infrastructure_error(monkeypatch, capsys):
    calls = []

    def fake_run_one(config, path, task, arm):
        calls.append((task, arm))
        return {"status": "infra", "end_state": "infra", "resolved": False}

    monkeypatch.setattr(cli, "run_one", fake_run_one)

    code = cli.run_queue(None, Path("run-set.json"), [("t1", "kit"), ("t1", "vanilla")])

    assert calls == [("t1", "kit")] and code == 1
    assert "--rerun t1 kit" in capsys.readouterr().out


FOLLOW_UP = """# Follow-up protocol: repeated rounds on the test tasks

- **Status: in force from 2026-10-11, before any new run.**
- **The new rounds:** round 2 as run set `test-haiku-r2`, then round 3 as `test-haiku-r3`.
"""


def test_the_follow_up_is_read_from_its_status_and_rounds_lines():
    draft = FOLLOW_UP.replace("in force from", "DRAFT, not in force before")

    assert follow_up(FOLLOW_UP).in_force is True and follow_up(FOLLOW_UP).rounds == (2, 3)
    assert follow_up(draft).in_force is False
    assert follow_up(None).in_force is False and follow_up(None).rounds == ()
    assert [round_run_set(n) for n in (1, 2, 3)] == ["test-haiku", "test-haiku-r2", "test-haiku-r3"]


def test_the_real_follow_up_registers_rounds_two_and_three():
    text = (REPO_ROOT / "eval" / "PROTOCOL-rounds.md").read_text(encoding="utf-8")

    assert follow_up(text).in_force is True and follow_up(text).rounds == (2, 3)


def round_problems(**overrides):
    fields = {
        "round_number": 2,
        "run_set": "test-haiku-r2",
        "follow_up_text": FOLLOW_UP,
        "follow_up_committed": True,
    }
    return problems(**{**fields, **overrides})


def test_a_registered_round_on_the_committed_follow_up_passes():
    assert round_problems() == []
    assert round_problems(round_number=3, run_set="test-haiku-r3") == []


@pytest.mark.parametrize(
    "overrides, expected",
    [
        ({"follow_up_text": None}, "isn't in force"),
        ({"follow_up_text": FOLLOW_UP.replace("in force from", "DRAFT")}, "isn't in force"),
        ({"follow_up_committed": False}, "committed"),
        ({"round_number": 4, "run_set": "test-haiku-r4"}, "round 4 isn't registered"),
        ({"run_set": "test-haiku-2"}, "test-haiku-r2"),
    ],
)
def test_each_round_mismatch_is_named(overrides, expected):
    found = round_problems(**overrides)

    assert len(found) == 1 and expected in found[0], found


def test_a_round_still_needs_everything_round_one_needs():
    found = round_problems(seed=7, model="claude-sonnet-5-5")

    assert len(found) == 2


def test_the_follow_up_must_be_tracked_and_unchanged(tmp_path):
    repo = FixtureRepo(tmp_path / "repo")
    repo.write("README.md", "x\n")
    repo.commit("start")
    path = repo.path / "eval" / "PROTOCOL-rounds.md"
    path.parent.mkdir()
    path.write_text(FOLLOW_UP, encoding="utf-8")

    assert cli.committed_unchanged(repo.path, path) is False  # untracked
    repo.commit("follow-up")
    assert cli.committed_unchanged(repo.path, path) is True
    path.write_text(FOLLOW_UP + "edited\n", encoding="utf-8")
    assert cli.committed_unchanged(repo.path, path) is False


# --- eval v2 (eval/PROTOCOL-v2.md) ---------------------------------------------------------

V2_TASKS = [
    "astroid-t04",
    "astroid-t05",
    "astroid-t06",
    "astroid-t07",
    "astroid-t11",
    "astroid-t19",
]
V2_TEXT = "# Protocol v2\n\n- **Status: in force from 2026-11-04, before any eval v2 run.**\n"


def v2_problems(**changes):
    arguments = dict(
        repo="astroid",
        protocol_text=V2_TEXT,
        protocol_committed=True,
        model="claude-haiku-5-5",
        tasks=V2_TASKS,
        seed=V2_SEED,
        valid_test_tasks=V2_TASKS,
        frozen_problems=[],
        kit_tag_trees=TREES,
        head_trees=TREES,
        runset_trees=TREES,
        run_set="astroid-haiku-r1",
        round_number=1,
    )
    return problems_for_v2_runs(**{**arguments, **changes})


def test_a_v2_run_set_that_follows_the_protocol_may_run():
    assert v2_problems() == []
    assert v2_problems(run_set="astroid-haiku-r3", round_number=3) == []


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"protocol_text": V2_TEXT.replace("in force from", "DRAFT, in force from")}, "in force"),
        ({"protocol_text": None}, "in force"),
        ({"protocol_committed": False}, "committed"),
        ({"model": "claude-sonnet-5-5"}, "the model"),
        ({"kit_tag_trees": None}, "kit-v1.1 tag"),
        ({"head_trees": {**TREES, "plugin": "c" * 40}}, "the kit at HEAD"),
        ({"frozen_problems": None}, "isn't frozen"),
        ({"frozen_problems": ["changed: x"]}, "changed"),
        ({"tasks": V2_TASKS[:5]}, "runs exactly"),
        ({"valid_test_tasks": []}, "runs exactly"),
        ({"seed": TEST_SEED}, "seed"),
        ({"round_number": 4, "run_set": "astroid-haiku-r4"}, "registers rounds"),
        ({"run_set": "test-haiku"}, "astroid-haiku-r1"),
    ],
)
def test_a_v2_run_set_is_refused_when_it_breaks_the_protocol(changes, expected):
    assert any(expected in problem for problem in v2_problems(**changes))


def test_the_real_v2_protocol_is_in_force_and_names_what_the_runner_checks():
    text = (REPO_ROOT / "eval" / "PROTOCOL-v2.md").read_text(encoding="utf-8")

    assert v2_in_force(text)
    for pinned in (V2_MODEL, V2_KIT_TAG, str(V2_SEED), "<repo>-haiku-r1"):
        assert pinned in text

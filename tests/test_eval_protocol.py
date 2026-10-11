"""What the protocol pins for test runs, and the checks a test run set must pass."""

from pathlib import Path

import pytest

from repopilot_eval import cli
from repopilot_eval.protocol import TEST_SEED, amendment_v2, problems_for_test_runs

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

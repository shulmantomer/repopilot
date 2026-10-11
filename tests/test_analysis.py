"""Phase 4's final analysis: the arm-equivalence check and results.json (no agent runs)."""

import copy
import json
from pathlib import Path

import pytest

from repopilot_eval import analysis

REPO_ROOT = Path(__file__).resolve().parents[1]

VANILLA = {
    "type": "system",
    "subtype": "init",
    "cwd": "<repo>/.work/eval/s/netaddr-t03/vanilla/attempt-1/ws",
    "session_id": "a",
    "uuid": "b",
    "messaging_socket_path": "pipe-1",
    "claude_code_version": "2.1.283",
    "model": "claude-haiku-5-5",
    "permissionMode": "dontAsk",
    "agents": ["claude", "Explore", "general-purpose", "Plan", "statusline-setup"],
    "skills": ["dataviz", "verify"],
    "slash_commands": ["dataviz", "verify"],
    "tools": ["Task", "Bash", "Read", "Skill"],
    "mcp_servers": [],
    "plugins": [{"name": "agents-md", "path": "builtin", "source": "agents-md@builtin"}],
}
KIT_SKILLS = ["repopilot:fix-issue", "repopilot:onboard", "repopilot:review"]
KIT_TOOLS = [f"mcp__repo-knowledge__{t}" for t in analysis.KIT_TOOLS]


def kit_init() -> dict:
    kit = copy.deepcopy(VANILLA)
    kit.update(
        cwd="<repo>/.work/eval/s/netaddr-t03/kit/attempt-1/ws",
        session_id="c",
        uuid="d",
        messaging_socket_path="pipe-2",
    )
    kit["agents"] = [*VANILLA["agents"][:4], "repopilot:reviewer", VANILLA["agents"][4]]
    kit["skills"] = [*KIT_SKILLS, *VANILLA["skills"]]
    kit["slash_commands"] = [*KIT_SKILLS, *VANILLA["slash_commands"]]
    kit["tools"] = [*VANILLA["tools"], *KIT_TOOLS]
    kit["mcp_servers"] = [{"name": "repo-knowledge", "status": "connected", "source": "dynamic"}]
    kit["plugins"] = [{"name": "repopilot", "path": "<repo>/plugin"}, *VANILLA["plugins"]]
    return kit


def test_arms_that_differ_only_by_the_kit_are_equivalent():
    diff = analysis.arm_differences(kit_init(), VANILLA)

    assert diff["unexpected"] == []
    assert diff["kit_only"]["tools"] == KIT_TOOLS
    assert diff["kit_only"]["mcp_servers"] == ["repo-knowledge"]
    assert diff["kit_only"]["plugins"] == ["repopilot"]
    assert diff["kit_only"]["agents"] == ["repopilot:reviewer"]
    assert analysis.kit_problems(kit_init()) == []


@pytest.mark.parametrize(
    "change",
    [
        lambda kit, van: kit.update(model="claude-sonnet-5-5"),
        lambda kit, van: kit.update(permissionMode="default"),
        lambda kit, van: kit["tools"].append("WebFetch"),
        lambda kit, van: van["tools"].append("mcp__repo-knowledge__search"),
        lambda kit, van: kit["tools"].reverse(),
        lambda kit, van: kit.update(output_style="explanatory"),
    ],
    ids=["model", "permissions", "extra-tool", "kit-tool-in-vanilla", "order", "new-field"],
)
def test_any_other_difference_is_unexpected(change):
    kit, vanilla = kit_init(), copy.deepcopy(VANILLA)
    change(kit, vanilla)

    assert analysis.arm_differences(kit, vanilla)["unexpected"]


def test_a_kit_run_must_show_the_whole_kit():
    kit = kit_init()
    kit["mcp_servers"][0]["status"] = "failed"
    kit["skills"].remove("repopilot:review")

    problems = analysis.kit_problems(kit)

    assert any("repo-knowledge" in p for p in problems)
    assert any("repopilot:review" in p for p in problems)


def test_a_run_must_show_the_pinned_version_and_model():
    assert analysis.run_problems(VANILLA) == []
    assert analysis.run_problems({**VANILLA, "claude_code_version": "2.1.296"})
    assert analysis.run_problems({**VANILLA, "model": "claude-sonnet-5-5"})
    assert analysis.run_problems(None) == ["no init event"]


@pytest.mark.parametrize("name, tasks", [("test-haiku", 9), ("pilot-haiku", 4)])
def test_the_committed_run_sets_are_equivalent(name, tasks):
    result = analysis.equivalence(REPO_ROOT / "eval" / "runs" / name)

    assert result["pairs"] == tasks
    assert result["unexpected"] == {} and result["problems"] == {}
    assert set(result["kit_only_fields"]) == {
        "agents",
        "mcp_servers",
        "plugins",
        "skills",
        "slash_commands",
        "tools",
    }


@pytest.fixture(scope="module")
def results() -> dict:
    return analysis.build_results(REPO_ROOT)


def test_the_results_restate_the_reports(results):
    report = json.loads(
        (REPO_ROOT / "eval/runs/test-haiku/report.json").read_text(encoding="utf-8")
    )
    test = results["bugfix"]["test"]

    assert test["resolved"] == report["resolved"] and test["paired"] == report["paired"]
    assert test["medians"] == report["medians"]
    assert test["median_differences"]["turns"] == report["differences"]["turns"]["median"]
    assert test["kit_higher"]["turns"] == 9 and test["kit_higher"]["total_tokens"] == 8
    assert test["first_edit_in_fix_files"] == {"kit": 9, "vanilla": 8}
    assert test["kit_usage"]["runs_using_the_kit"] == 9
    assert test["audits"] == {"runs": 18, "clean": 18}
    assert results["bugfix"]["pilot"]["split"] == "dev"


def test_each_arms_tool_calls_add_up_from_its_runs(results):
    calls = results["bugfix"]["test"]["tool_calls"]
    vanilla = {}
    for path in (REPO_ROOT / "eval/runs/test-haiku").glob("*/vanilla/attempt-*/metrics.json"):
        for tool, n in json.loads(path.read_text(encoding="utf-8"))["tool_calls"].items():
            vanilla[tool] = vanilla.get(tool, 0) + n

    assert calls["vanilla"] == dict(sorted(vanilla.items()))
    assert not any(tool.startswith("mcp__") for tool in calls["vanilla"])
    assert calls["kit"]["mcp__repo-knowledge__find_symbol"] > 0


def test_the_retrieval_cost_compares_like_with_like(results):
    cost = results["retrieval"]["cost"]

    assert cost["chunks"] == sum(results["retrieval"]["index_chunks"].values())
    assert cost["bm25_ready_s"] >= cost["bm25_index_s"] and cost["bm25_query_ms"] > 0
    assert cost["dense_embed_s"] > 100 * cost["bm25_ready_s"]
    assert cost["dense_over_bm25_build"] == round(cost["dense_embed_s"] / cost["bm25_ready_s"])


def test_the_totals_add_up_from_each_runs_metrics(results):
    totals = results["bugfix"]["test"]["totals"]

    assert totals["cost_usd"]["all"] == pytest.approx(
        totals["cost_usd"]["kit"] + totals["cost_usd"]["vanilla"], abs=1e-6
    )
    assert 0.11 < totals["cost_usd"]["all"] < 0.13
    assert totals["claude_code_estimate_usd"]["all"] > 25 * totals["cost_usd"]["all"]


def test_every_section_names_its_source(results):
    def sections(node):
        for value in node.values():
            if isinstance(value, dict) and "source" in value:
                yield value
            elif isinstance(value, dict):
                yield from sections(value)

    found = list(sections(results))
    assert len(found) >= 6
    for section in found:
        sources = section["source"] if isinstance(section["source"], list) else [section["source"]]
        assert all((REPO_ROOT / source).exists() for source in sources), sources


def test_the_share_datasets_are_plain_rows_from_the_results(results):
    data = analysis.share_datasets(results)
    block = results["bugfix"]["rounds"]

    runs = data["test_runs"]
    assert len(runs) == block["runs"] and {r["arm"] for r in runs} == {"kit", "vanilla"}
    assert sorted({r["round"] for r in runs}) == block["rounds"]
    assert sum(r["resolved"] for r in runs) == sum(block["h1"]["totals"].values())
    assert {(r["task"], r["round"]) for r in runs if not r["resolved"]} == {
        ("t02", 1),
        ("t05", 2),
        ("t05", 3),
    }
    assert all(r["graded_resolved"] for r in runs if r["resolved"])
    assert {(r["task"], r["round"]) for r in runs if not r["audit_clean"]} == {
        ("t05", 2),
        ("t05", 3),
    }
    assert all(r["cc_estimate_usd"] > r["cost_usd"] for r in runs)

    tests = {row["measure"]: row for row in data["tests"]}
    assert tests["resolved"]["p"] == block["h1"]["p"] and tests["resolved"]["pre_registered"]
    assert tests["resolved_grader_only"]["pre_registered"] is False
    assert tests["turns"]["p_holm"] == block["h2"]["turns"]["p_holm"]
    assert tests["wall_time_s"]["p"] is None  # descriptive only
    assert len({tuple(sorted(row)) for row in data["tests"]}) == 1  # one schema for every row

    assert [r["mode"] for r in data["retrieval"] if r["chosen"]] == ["bm25"]
    audit = next(c for c in data["checks"] if "audit" in c["check"])
    assert (audit["passed"], audit["total"]) == (block["audits"]["clean"], block["audits"]["runs"])
    assert all(c["passed"] == c["total"] > 0 for c in data["checks"] if c is not audit)


def test_the_committed_share_datasets_are_current(results, tmp_path):
    for path in analysis.write_share_datasets(results, tmp_path):
        committed = REPO_ROOT / analysis.SHARE_DIR / path.name
        assert committed.read_bytes() == path.read_bytes(), (
            "run: python -m repopilot_eval final-report"
        )


def test_the_committed_results_are_current(tmp_path):
    written = analysis.write_results(REPO_ROOT, out_dir=tmp_path)

    committed = REPO_ROOT / analysis.RESULTS_DIR / written.name
    assert committed.read_bytes() == written.read_bytes(), (
        "run: python -m repopilot_eval final-report"
    )

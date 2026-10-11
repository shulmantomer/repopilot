"""The eval runner end to end, with a scripted stand-in for `claude` (no agent runs)."""

import gzip
import json
import shutil
import sys
from pathlib import Path

import pytest

from gitfixture import CALC_SPEC, make_calc_repo, make_mirror
from repopilot_eval.agentenv import git_layout
from repopilot_eval.build import build_task
from repopilot_eval.runner import (
    PROMPT_TEMPLATE,
    EvalConfig,
    VersionMismatch,
    build_prompt,
    reaudit,
    run_one,
)
from repopilot_eval.runset import create_runset, load_runset
from repopilot_eval.validate import EvalSettings, validate_task

REPO_ROOT = Path(__file__).resolve().parents[1]
FAKE_CLAUDE = Path(__file__).with_name("fake_claude.py")


def test_the_prompt_template_is_protocol_v1_section_4_verbatim():
    protocol = (REPO_ROOT / "eval" / "PROTOCOL.md").read_text(encoding="utf-8")
    section = protocol.split("## 4. Prompt", 1)[1]
    block = section.split("```text\n", 1)[1].split("\n```", 1)[0]

    assert PROMPT_TEMPLATE == block.replace("{contents of issue.md}", "{issue}") + "\n"


def test_the_prompt_drops_only_the_issues_final_newline():
    assert "<issue>\nLine one.\n\nLine two.\n</issue>\n" in build_prompt("Line one.\n\nLine two.\n")
    assert "<issue>\nNo newline\n</issue>\n" in build_prompt("No newline")
    assert "{x}" in build_prompt("keeps {x} braces\n")


@pytest.fixture(scope="module")
def calc_task(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("runner")
    repo = make_calc_repo(tmp / "calc")
    mirror = make_mirror(repo.path, tmp / "mirror.git")
    tasks = tmp / "tasks"
    build_task(mirror, repo.fix, "calc-d01", "dev", tasks, CALC_SPEC)
    settings = EvalSettings(mirror, Path(sys.executable), tmp / "work", tmp)
    result = validate_task(tasks / "calc-d01", settings, CALC_SPEC, runs=1)
    assert result.status == "valid", result.reason
    (tasks / "calc-d01" / "issue.md").write_bytes(b"clamp() ignores its upper bound.\n")
    return mirror, tasks


def make_config(tmp_path, mirror, tasks, **overrides) -> EvalConfig:
    root = tmp_path / "root"
    (root / "plugin").mkdir(parents=True, exist_ok=True)
    fields = {
        "root": root,
        "claude_command": (sys.executable, str(FAKE_CLAUDE)),
        "git": git_layout(Path(shutil.which("git"))),
        "agent_python": Path(sys.executable),
        "repo_python": Path(sys.executable),
        "grade_python": Path(sys.executable),
        "mirror": mirror,
        "spec": CALC_SPEC,
        "tasks_dir": tasks,
        "model": "claude-haiku-5-5",
    }
    return EvalConfig(**{**fields, **overrides})


def new_runset(config: EvalConfig, name: str) -> Path:
    path = config.root / config.results_dir / name / "run-set.json"
    create_runset(
        path,
        name=name,
        split="dev",
        model=config.model,
        tasks=["calc-d01"],
        seed=1,
        claude_code_version=config.claude_version,
        kit_commit="0" * 40,
    )
    return path


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_both_arms_run_end_to_end_and_are_graded_audited_and_saved(calc_task, tmp_path):
    mirror, tasks = calc_task
    config = make_config(tmp_path, mirror, tasks)
    runset_path = new_runset(config, "e2e")

    summaries = {arm: run_one(config, runset_path, "calc-d01", arm) for arm in ("vanilla", "kit")}

    assert all(s["status"] == "done" and s["resolved"] for s in summaries.values()), summaries
    assert {run["status"] for run in load_runset(runset_path).runs.values()} == {"done"}
    for arm in ("vanilla", "kit"):
        saved = runset_path.parent / "calc-d01" / arm / "attempt-1"
        record, metrics = read_json(saved / "run.json"), read_json(saved / "metrics.json")
        assert read_json(saved / "grade.json")["resolved"] is True
        assert read_json(saved / "audit.json")["ok"] is True
        assert metrics["end_state"] == "completed" and metrics["api_requests"] == 3
        assert metrics["tokens"]["output"] == 100 and metrics["inexact_output_requests"] == 0
        assert metrics["first_edit"] == "calc/__init__.py"
        assert metrics["first_edit_in_fix_files"] is True
        assert "--include-partial-messages" in record["command"]
        assert "--max-budget-usd" not in record["command"]
        patch = (saved / "patch.diff").read_text(encoding="utf-8")
        assert "calc/__init__.py" in patch and ".coverage" not in patch
        transcript = gzip.decompress((saved / "transcript.jsonl.gz").read_bytes()).decode()
        for text in (transcript, json.dumps(record)):
            assert str(tmp_path).lower() not in text.lower().replace("\\\\", "\\")
            assert tmp_path.as_posix().lower() not in text.lower()
    kit_dir = runset_path.parent / "calc-d01" / "kit" / "attempt-1"
    vanilla = read_json(runset_path.parent / "calc-d01" / "vanilla" / "attempt-1" / "run.json")
    kit = read_json(kit_dir / "run.json")
    assert "--plugin-dir" in kit["command"] and "--mcp-config" in kit["command"]
    assert kit["kit_index"].startswith("indexed ")
    assert "--plugin-dir" not in vanilla["command"] and vanilla["kit_index"] is None
    assert read_json(kit_dir / "metrics.json")["kit"]["mcp_calls"] == {"search": 1}


def test_a_saved_run_can_be_audited_again_from_its_raw_logs(tmp_path):
    root = tmp_path / "root"
    raw = root / ".work" / "eval" / "rs" / "calc-d01" / "kit" / "attempt-1"
    (raw / "logs").mkdir(parents=True)
    (raw / "ws").mkdir()
    skill = {
        "type": "user",
        "isSynthetic": True,
        "message": {"content": [{"type": "text", "text": "Base directory for this skill: x"}]},
    }
    (raw / "logs" / "stream.jsonl").write_text(json.dumps(skill) + "\n", encoding="utf-8")
    saved = root / "eval" / "runs" / "rs" / "calc-d01" / "kit" / "attempt-1"
    saved.mkdir(parents=True)
    old_audit = {
        "ok": True,
        "violations": [],
        "blocked": [],
        "review": [{"kind": "inbound-message"}],
    }
    (saved / "audit.json").write_text(json.dumps(old_audit), encoding="utf-8")
    (saved / "metrics.json").write_text(json.dumps({"end_state": "completed"}), encoding="utf-8")
    record = {"grade_resolved": True, "audit_ok": True, "resolved": True}
    (saved / "run.json").write_text(json.dumps(record), encoding="utf-8")

    audit = reaudit(root, "rs", "calc-d01", "kit", 1)

    assert audit["review"] == [] and read_json(saved / "audit.json")["review"] == []
    updated = read_json(saved / "run.json")
    assert updated["resolved"] is True and "audit_recomputed" in updated


def test_the_version_gate_refuses_any_other_claude_code(calc_task, tmp_path):
    mirror, tasks = calc_task
    config = make_config(tmp_path, mirror, tasks, claude_version="9.9.9 (Claude Code)")
    runset_path = new_runset(config, "gate")

    with pytest.raises(VersionMismatch, match="2.1.283"):
        run_one(config, runset_path, "calc-d01", "vanilla")

    assert not (config.root / config.work_dir).exists()  # nothing was prepared
    assert load_runset(runset_path).runs["calc-d01/vanilla"]["status"] == "pending"

"""The kit lint, on made-up texts, and on the real kit against the real test tasks."""

from pathlib import Path

import pytest

from repopilot_eval.cli import main
from repopilot_eval.kitlint import kit_texts, leak_problems, static_problems
from repopilot_eval.leaklint import SolutionMaterial

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN = REPO_ROOT / "plugin"

MATERIAL = SolutionMaterial(
    base_sha="a" * 40,
    fix_sha="b" * 40,
    fix_subject="Fix the frobnicator for empty inputs",
    gold_patch="--- a/pkg/core.py\n+++ b/pkg/core.py\n@@ -1 +1 @@\n"
    "-    return frob(items)\n+    return frob(items or default_items())\n",
    test_patch="",
    changed_sources=(),
    public_names=frozenset(),
    gold_files=("pkg/core.py",),
    hidden_files=(),
    package="pkg",
)


def test_the_lint_finds_leaks_names_and_settings_in_made_up_texts():
    texts = {
        "skills/x/SKILL.md": "---\ndescription: d\nmodel: haiku\n---\nUse frob(items or "
        "default_items()) as in core.py.",
        "agents/y.md": "---\ndescription: d\n---\nWorks on MyRepo only.",
    }

    leaks = leak_problems(texts, {"t01": MATERIAL})
    static = static_problems(texts, ("myrepo",))

    assert any("error fix-code" in p.problem for p in leaks)
    assert any("warning file-reference" in p.problem for p in leaks)
    assert [p.problem for p in static if p.text == "skills/x/SKILL.md"] == [
        "sets model (PROTOCOL v1, section 3)"
    ]
    assert [p.problem for p in static if p.text == "agents/y.md"] == [
        "names the eval's repository, myrepo"
    ]


def test_the_kit_texts_include_the_server_and_every_plugin_file():
    texts = kit_texts(PLUGIN)

    assert "server instructions" in texts and "tool search" in texts
    assert "skills/fix-issue/SKILL.md" in texts and "agents/reviewer.md" in texts
    assert "hooks/session_context.py" in texts and ".claude-plugin/plugin.json" in texts


def test_the_kit_passes_the_static_checks():
    assert static_problems(kit_texts(PLUGIN), ("netaddr",)) == []


@pytest.mark.skipif(
    not (REPO_ROOT / ".work" / "mirror" / "netaddr.git").exists(),
    reason="needs the local netaddr mirror",
)
def test_the_kit_doesnt_leak_any_test_task(capsys):
    code = main(["--root", str(REPO_ROOT), "kit-lint"])

    assert code == 0, capsys.readouterr().out

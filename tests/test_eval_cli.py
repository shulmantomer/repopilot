"""The eval-run command's guards: the run set's split, the kit's state, and agent-run consent."""

import pytest

from gitfixture import FixtureRepo
from repopilot_eval.cli import kit_commit, kit_trees, split_of


def test_a_run_set_is_all_dev_or_all_test():
    assert split_of(["netaddr-d01", "netaddr-d02"]) == "dev"
    assert split_of(["netaddr-t02"]) == "test"
    with pytest.raises(ValueError, match="mixes"):
        split_of(["netaddr-d01", "netaddr-t02"])


def test_the_kit_must_be_committed_before_a_run_set_starts(tmp_path):
    repo = FixtureRepo(tmp_path / "repo")
    repo.write("plugin/skills/x/SKILL.md", "---\ndescription: x\n---\n")
    repo.write("src/repopilot/__init__.py", "")
    repo.write("eval/notes.md", "anything\n")
    sha = repo.commit("kit")

    assert kit_commit(repo.path) == sha
    trees = kit_trees(repo.path)
    (repo.path / "eval" / "notes.md").write_text("other files may change\n")
    repo.commit("notes")  # HEAD moves, but the kit's trees don't
    assert kit_trees(repo.path) == trees and set(trees) == {"plugin", "src/repopilot"}
    (repo.path / "plugin" / "skills" / "x" / "SKILL.md").write_text("edited\n")
    with pytest.raises(ValueError, match="uncommitted"):
        kit_commit(repo.path)

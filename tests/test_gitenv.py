import stat
import subprocess

import pytest

from repopilot_eval.gitenv import (
    GitError,
    force_rmtree,
    git,
    git_ok,
    git_text,
    hermetic_env,
    read_blobs,
)


def _write_hostile_config(path):
    path.write_text("[core]\n\tautocrlf = true\n[diff]\n\tnoprefix = true\n", encoding="utf-8")
    return path


def test_hermetic_git_ignores_global_and_system_config(tmp_path, monkeypatch):
    hostile = _write_hostile_config(tmp_path / "hostile.gitconfig")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(hostile))
    monkeypatch.delenv("GIT_CONFIG_NOSYSTEM", raising=False)

    plain = subprocess.run(
        ["git", "config", "--get", "core.autocrlf"], cwd=tmp_path, capture_output=True, text=True
    )
    assert plain.stdout.strip() == "true"  # control: plain git does read the hostile file

    assert not git_ok(["config", "--get", "core.autocrlf"], cwd=tmp_path)
    assert not git_ok(["config", "--get", "diff.noprefix"], cwd=tmp_path)


def test_hermetic_env_drops_inherited_git_variables(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "somewhere-else"))
    monkeypatch.setenv("GIT_INDEX_FILE", str(tmp_path / "other-index"))

    env = hermetic_env()

    assert "GIT_DIR" not in env and "GIT_INDEX_FILE" not in env
    assert env["GIT_CONFIG_NOSYSTEM"] == "1"
    git(["init", "--quiet", str(tmp_path / "repo")])
    assert git_text(["rev-parse", "--git-dir"], cwd=tmp_path / "repo").strip() == ".git"


def test_git_raises_with_the_command_on_failure(tmp_path):
    with pytest.raises(GitError, match="rev-parse"):
        git(["rev-parse", "--verify", "no-such-ref"], cwd=tmp_path)


def test_read_blobs_returns_contents_and_marks_missing_objects(calc, mirror):
    present = f"{calc.base}:calc/__init__.py"
    missing = f"{calc.base}:no/such/file.txt"

    blobs = read_blobs(mirror, [present, missing])

    assert blobs[present] == git(["show", present], cwd=mirror)
    assert blobs[missing] is None
    assert read_blobs(mirror, []) == {}


def test_force_rmtree_removes_read_only_files(tmp_path):
    folder = tmp_path / "folder"
    (folder / "sub").mkdir(parents=True)
    read_only = folder / "sub" / "read-only.txt"
    read_only.write_text("x", encoding="utf-8")
    read_only.chmod(stat.S_IREAD)

    force_rmtree(folder)

    assert not folder.exists()


def test_force_rmtree_ignores_missing_paths(tmp_path):
    force_rmtree(tmp_path / "missing")

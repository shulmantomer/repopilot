import subprocess

import pytest

from repopilot_eval.checkout import make_isolated_checkout
from repopilot_eval.gitenv import git, git_ok, git_text


def _refs(repo):
    return git_text(["for-each-ref", "--format=%(refname)"], cwd=repo).split()


def test_checkout_contains_only_the_base_and_its_ancestors(calc, mirror, tmp_path):
    dest = make_isolated_checkout(mirror, calc.base, tmp_path / "co")

    assert git_text(["rev-parse", "HEAD"], cwd=dest).strip() == calc.base
    assert set(git_text(["rev-list", "--all"], cwd=dest).split()) == {calc.c0, calc.base}
    for future in (calc.fix, calc.later):
        assert not git_ok(["cat-file", "-e", f"{future}^{{commit}}"], cwd=dest)
    assert not git_ok(["cat-file", "-e", calc.later_only_blob], cwd=dest)


def test_checkout_has_no_remote_tags_or_trace_of_the_mirror(calc, mirror, tmp_path):
    dest = make_isolated_checkout(mirror, calc.base, tmp_path / "co")

    assert git_text(["remote"], cwd=dest).strip() == ""
    assert git_text(["tag"], cwd=dest).strip() == ""
    assert git_text(["branch", "--show-current"], cwd=dest).strip() == "master"
    assert git_text(["reflog"], cwd=dest).strip() == ""
    config = (dest / ".git" / "config").read_text(encoding="utf-8")
    assert "rp-tmp" not in config and "mirror.git" not in config
    assert git_text(["config", "--get", "core.autocrlf"], cwd=dest).strip() == "false"


def test_checkout_leaves_the_mirror_refs_unchanged(calc, mirror, tmp_path):
    before = _refs(mirror)
    make_isolated_checkout(mirror, calc.base, tmp_path / "co")
    assert _refs(mirror) == before


def test_checkout_keeps_bytes_exact_under_a_hostile_global_config(
    calc, mirror, tmp_path, monkeypatch
):
    hostile = tmp_path / "hostile.gitconfig"
    hostile.write_text("[core]\n\tautocrlf = true\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(hostile))

    plain = tmp_path / "plain"
    subprocess.run(["git", "clone", "--quiet", str(mirror), str(plain)], check=True)
    assert b"\r\n" in (plain / "calc" / "__init__.py").read_bytes()  # control: the config bites

    dest = make_isolated_checkout(mirror, calc.base, tmp_path / "co")
    expected = git(["show", f"{calc.base}:calc/__init__.py"], cwd=mirror)
    assert (dest / "calc" / "__init__.py").read_bytes() == expected
    assert b"\r\n" not in expected


def test_checkout_refuses_an_existing_destination(calc, mirror, tmp_path):
    dest = tmp_path / "co"
    dest.mkdir()
    with pytest.raises(FileExistsError):
        make_isolated_checkout(mirror, calc.base, dest)

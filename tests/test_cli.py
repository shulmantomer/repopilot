import json
import re
import sys
from pathlib import Path

import pytest
import yaml

from repopilot_eval.cli import load_candidates, main
from repopilot_eval.task import TASK_ID, load_task

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_the_netaddr_candidates_file_is_well_formed():
    candidates = load_candidates(REPO_ROOT / "eval" / "candidates.yaml", REPO_ROOT)

    ids = [entry["id"] for entry in candidates.tasks]
    assert len(ids) == len(set(ids))
    assert sum(entry["split"] == "test" for entry in candidates.tasks) == 10
    assert sum(entry["split"] == "dev" for entry in candidates.tasks) == 4
    for entry in candidates.tasks:
        match = TASK_ID.match(entry["id"])
        assert match and {"t": "test", "d": "dev"}[match["kind"]] == entry["split"]
        assert re.fullmatch(r"[0-9a-f]{10,40}", str(entry["fix"]))
    assert candidates.spec.pytest_args == ("--no-cov",)
    assert candidates.mirror == REPO_ROOT / ".work" / "mirror" / "netaddr.git"


def test_pytest_args_are_optional_in_a_candidates_file(tmp_path):
    repo = {
        "name": "x",
        "url": "https://example.invalid/x",
        "mirror": "m.git",
        "test_prefixes": ["x/tests/"],
        "source_prefixes": ["x/"],
        "probe_module": "x",
    }
    path = tmp_path / "candidates.yaml"
    path.write_text(yaml.safe_dump({"repo": repo, "tasks": []}), encoding="utf-8")

    assert load_candidates(path, tmp_path).spec.pytest_args == ()


@pytest.fixture
def root(calc, mirror, tmp_path):
    root = tmp_path / "root"
    (root / "eval").mkdir(parents=True)
    candidates = {
        "repo": {
            "name": "calc",
            "url": "https://example.invalid/calc",
            "mirror": str(mirror),
            "test_prefixes": ["calc/tests/"],
            "source_prefixes": ["calc/"],
            "probe_module": "calc",
        },
        "tasks": [
            {
                "id": "calc-t01",
                "split": "test",
                "fix": calc.fix[:10],
                "source_issue": None,
                "note": "clamp",
            }
        ],
    }
    (root / "eval" / "candidates.yaml").write_text(
        yaml.safe_dump(candidates, sort_keys=False), encoding="utf-8"
    )
    return root


def test_build_validate_and_grade_from_the_command_line(root, capsys):
    common = ["--root", str(root)]
    assert main([*common, "build"]) == 0
    assert (
        main([*common, "validate", "--python", sys.executable, "--runs", "1", "--no-controls"]) == 0
    )

    task_dir = root / "eval" / "tasks" / "calc-t01"
    assert load_task(task_dir).status == "valid"
    assert "calc-t01" in (root / "eval" / "tasks" / "SUMMARY.md").read_text(encoding="utf-8")

    patch = root / "candidate.patch"
    patch.write_bytes((task_dir / "gold.patch").read_bytes())
    capsys.readouterr()
    assert (
        main(
            [
                *common,
                "grade",
                "--task",
                "calc-t01",
                "--patch",
                str(patch),
                "--python",
                sys.executable,
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["resolved"] is True


def test_validate_stores_the_grader_controls(root):
    common = ["--root", str(root)]
    main([*common, "build"])

    assert main([*common, "validate", "--python", sys.executable, "--runs", "1"]) == 0

    data = json.loads(
        (root / "eval" / "tasks" / "calc-t01" / "validation.json").read_text(encoding="utf-8")
    )
    assert data["controls"]["ok"] is True
    assert data["controls"]["gold"]["resolved"] is True


def test_build_refuses_to_overwrite_an_existing_task(root, capsys):
    common = ["--root", str(root)]
    assert main([*common, "build"]) == 0
    assert main([*common, "build"]) == 1
    assert "already exists" in capsys.readouterr().err

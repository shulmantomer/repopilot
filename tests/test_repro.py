import json
import sys
from pathlib import Path

import pytest

from repopilot_eval.build import build_task
from repopilot_eval.repro import ReproError, check_repro, extract_repro
from repopilot_eval.validate import EvalSettings

ISSUE = """# clamp ignores the upper bound

## Reproduce
```python
from calc import clamp
print(clamp(50, 0, 10))
```

## Actual behaviour
```text
50
```
"""


def write_issue(task_dir: Path, code: str) -> None:
    (task_dir / "issue.md").write_text(f"# t\n\n```python\n{code}\n```\n", encoding="utf-8")


@pytest.fixture
def calc_task(calc, mirror, spec, tmp_path):
    build_task(mirror, calc.fix, "calc-t01", "test", tmp_path / "tasks", spec)
    task_dir = tmp_path / "tasks" / "calc-t01"
    settings = EvalSettings(mirror, Path(sys.executable), tmp_path / "work", tmp_path, 60.0)
    return task_dir, settings


def test_extract_repro_takes_the_first_python_block():
    assert extract_repro(ISSUE) == "from calc import clamp\nprint(clamp(50, 0, 10))\n"
    with pytest.raises(ReproError):
        extract_repro("# no code here\n```text\n1\n```\n")


def test_repro_runs_at_the_base_and_with_the_fix(calc_task, spec, tmp_path):
    task_dir, settings = calc_task
    (task_dir / "issue.md").write_text(ISSUE, encoding="utf-8")

    result = check_repro(task_dir, settings, spec)

    assert result["base"] == {"status": "ok", "exit_code": 0, "output": "50"}
    assert result["fix"] == {"status": "ok", "exit_code": 0, "output": "10"}
    assert result["differs"] is True
    saved = (task_dir / "repro.json").read_text(encoding="utf-8")
    assert json.loads(saved) == result
    assert str(tmp_path).lower() not in saved.lower().replace("\\\\", "\\")


def test_a_repro_that_shows_no_difference_is_reported(calc_task, spec):
    task_dir, settings = calc_task
    write_issue(task_dir, "from calc import add\nprint(add(2, 3))")

    assert check_repro(task_dir, settings, spec)["differs"] is False


def test_repro_runs_are_offline(calc_task, spec):
    task_dir, settings = calc_task
    write_issue(
        task_dir,
        "import socket\ntry:\n    socket.getaddrinfo('example.invalid', 80)\n"
        "except RuntimeError as exc:\n    print(type(exc).__name__)",
    )

    assert check_repro(task_dir, settings, spec)["base"]["output"] == "NetworkBlocked"


def test_a_hanging_repro_is_stopped_at_the_timeout(calc_task, spec):
    task_dir, settings = calc_task
    write_issue(task_dir, "while True:\n    pass")
    quick = EvalSettings(
        settings.mirror, settings.python, settings.work_dir, settings.repo_root, 3.0
    )

    result = check_repro(task_dir, quick, spec)

    assert result["base"]["status"] == "timeout" and result["base"]["exit_code"] is None

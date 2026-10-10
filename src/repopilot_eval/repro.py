"""Run an issue's reproduction at the base commit and with the real fix.

An issue's "Actual behaviour" must be something we have observed, not something we believe.
``check_repro`` runs the first ```python block of a task's issue.md in two isolated
checkouts, one at the base commit and one with the real fix applied, offline and under the
hard per-run limit, and records both outputs in repro.json. If the two outputs are the same,
the snippet doesn't show the bug.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from repopilot_eval.checkout import make_isolated_checkout
from repopilot_eval.fixsplit import RepoSpec
from repopilot_eval.gitenv import force_rmtree
from repopilot_eval.patching import apply_patch
from repopilot_eval.sanitize import default_replacements, path_variants, sanitize_obj
from repopilot_eval.task import GOLD_PATCH, ISSUE_FILE, load_task, save_task
from repopilot_eval.testrun import run_with_timeout, suite_env
from repopilot_eval.validate import EvalSettings

REPRO_FILE = "repro.json"
PYTHON_BLOCK = re.compile(r"^```(?:python|py)[ \t]*\n(.*?)^```", re.MULTILINE | re.DOTALL)
# Runs the snippet with the same network block as graded test runs.
WRAPPER = (
    "import runpy, sys\n"
    "import rp_pytest\n"
    "rp_pytest.install_network_guard()\n"
    "runpy.run_path(sys.argv[1], run_name='__main__')\n"
)


class ReproError(ValueError):
    """The issue has no reproduction to run."""


def extract_repro(issue_text: str) -> str:
    match = PYTHON_BLOCK.search(issue_text.replace("\r\n", "\n"))
    if not match:
        raise ReproError("the issue has no ```python block that reproduces the bug")
    return match.group(1)


def _run_snippet(settings: EvalSettings, code: str, checkout: Path, run_dir: Path) -> dict:
    run_dir.mkdir(parents=True, exist_ok=True)
    script = run_dir / "repro.py"
    script.write_text(code, encoding="utf-8")
    log = run_dir / "repro.log"
    process = run_with_timeout(
        [str(settings.python), "-c", WRAPPER, str(script)],
        cwd=checkout,
        env=suite_env(settings.python),
        log_path=log,
        timeout_s=settings.timeout_s,
    )
    output = log.read_bytes().decode("utf-8", errors="replace").replace("\r\n", "\n").strip()
    return {
        "status": "timeout" if process.timed_out else "ok",
        "exit_code": process.exit_code,
        "output": output,
    }


def check_repro(task_dir: Path, settings: EvalSettings, spec: RepoSpec) -> dict:
    """Run the issue's snippet at the base and with the fix; write and return repro.json."""
    task = load_task(task_dir)
    issue = (task_dir / (task.issue_file or ISSUE_FILE)).read_text(encoding="utf-8")
    code = extract_repro(issue)

    result: dict = {"code": code}
    local_paths: list[tuple[str, str]] = []
    for phase in ("base", "fix"):
        checkout = settings.work_dir / "checkouts" / task.id / f"repro-{phase}"
        run_dir = settings.work_dir / "runs" / task.id / f"repro-{phase}"
        for folder in (checkout, run_dir):
            force_rmtree(folder)
        checkout.parent.mkdir(parents=True, exist_ok=True)
        make_isolated_checkout(settings.mirror, task.base_sha, checkout)
        if phase == "fix":
            apply_patch(checkout, (task_dir / GOLD_PATCH).read_bytes())
        result[phase] = _run_snippet(settings, code, checkout, run_dir)
        local_paths += [(v, "<checkout>") for v in path_variants(str(checkout))]
        local_paths += [(v, "<run>") for v in path_variants(str(run_dir))]

    replacements = sorted(local_paths, key=lambda pair: len(pair[0]), reverse=True)
    replacements += default_replacements(settings.repo_root)
    result = sanitize_obj(result, replacements)
    result["differs"] = (result["base"]["status"], result["base"]["output"]) != (
        result["fix"]["status"],
        result["fix"]["output"],
    )
    (task_dir / REPRO_FILE).write_bytes((json.dumps(result, indent=2) + "\n").encode("utf-8"))
    if task.issue_file is None:  # the issue now exists and has been run: link it to the task
        task.issue_file = ISSUE_FILE
        save_task(task, task_dir)
    return result

# RepoPilot eval v2: a size ladder of larger repositories

## Context
The PoC was evaluated on netaddr only, which has about 55 Python files and 11k lines. That is too small to show what the kit is for: in a small repo, plain grep and reading files are enough. So the result we got (the kit costs more, and its benefit can't be separated) can't be generalized.

The goal is to rerun the bug-fix eval on three pure-Python repos of rising size, to answer one question: **does the kit's benefit grow, or its extra cost shrink, as the codebase gets bigger?**

Decisions made with Tomer:
- **Repos (measured in Step 1, source lines at HEAD):** netaddr 7k → astroid 31k → mypy 116k → sympy 528k.
  - sphinx was dropped: it has only 2 fixes with tests since the model's cutoff.
- **Budget:** 6 test tasks per repo, 3 repos, 2 arms and 3 runs each, so 108 eval runs, plus about 6 smoke runs.
- **Order (Tomer, 2026-11-03):** one repo at a time. Finish astroid end to end (tasks, runs, results), then mypy, then sympy.
  - Steps 2–7 below run once per repo, and the multi-repo harness work in Step 2 is done with astroid first.
  - `PROTOCOL-v2` is fixed for all three repos before astroid's runs, so its results can't shape the later rounds.

Constraints from the existing harness (mapped from the code):
- The kit's index is Python-only and `ast`-based (`src/repopilot/index/code.py`, `files.py`). So the repos must be Python, and pure Python so that the grader's rule that the package is imported from the checkout (`src/repopilot_eval/validate.py:141`) still holds.
- No agent runs without Tomer's explicit OK (`CLAUDE.md:34`). Claude Code stays pinned at 2.1.283, with `claude-haiku-5-5`.

## Step 1: Check the repos before committing to them (no agent runs), done 2026-11-03
- **Model cutoff:** Haiku 5.5's training data cutoff is June 2026 (Anthropic's models overview). So the fixes must be merged in July–October 2026, and SWE-bench (2023–2025) can't contain them.
- **Fix candidates since 2026-07-01** (commits touching 1–3 source files and tests, with a fix-like subject):
  - astroid 25
  - mypy 36
  - sympy 56
  - sphinx 2 (dropped)
- **Still to do per repo:** time the scoped tests on Windows, which happens in Step 4.

The original Step 1 checks:
- Mirror each repo under `.work/mirror/<repo>.git`, and measure its Python files and lines (excluding vendored code) and how long its test files take on Windows with Python 3.12.
- Count the candidate bug fixes with tests. Keep a repo only if it has at least 8, so we can choose 6 test tasks and 1–2 dev tasks.
- **Contamination:** sympy, sphinx and pylint/astroid are SWE-bench repos, so the model may have seen their old fixes.
  - Take only fixes merged after the model's training cutoff.
  - Exclude any commit that appears in SWE-bench or SWE-bench Verified.
- **Fallbacks** if a repo fails these checks: pylint in place of astroid, sqlalchemy in place of sphinx, mypy in place of sympy.

## Step 2: Make the harness multi-repo (code)
Pull the netaddr-specific values into one spec per repo, and keep netaddr working unchanged.
- **Per-repo spec:** a `RepoSpec` loaded from `eval/repos/<name>.yaml`, replacing the `NETADDR` constant (`src/repopilot_eval/fixsplit.py:36`) and the single `repo:` block in `eval/candidates.yaml`. Move netaddr into `eval/repos/netaddr.yaml`.
- **Fields it holds:**
  - test and source prefixes
  - `probe_module`
  - extra pytest arguments
  - the requirements file
  - `workspace_package` (now `kitsmoke.py:49`)
  - `patch_excludes` (now `runner.py:65`)
  - a test timeout
  - the test scope
- **Test scope:** for large repos, run only the test files that `test.patch` touches, plus the test files of the touched source modules. Keep the full suite for netaddr. Change `testrun.py:149-186` to take an explicit list of test paths, and replace the fixed 60-second limit (`testrun.py:21`) with the spec's timeout.
- **Per-repo environments:** `.venv-<repo>` for the grader (`cli.py:114` is already generic by name), and `.venv-agent-<repo>` built from `eval/envs/<repo>-requirements.txt` (generalizing `agentenv.py:27` and `cli.py:397-406`).
- **Remove the remaining netaddr defaults:**
  - `cli.py:1076,1118`: the smoke default `--task netaddr-d01` becomes a required argument.
  - `charts.py:286`: the chart label.
  - `leaklint.py:88,121`: move the history heuristics into the spec.
- **Tests:** extend the unit tests in `tests/` for the spec loader and the test-scope selection. `tests/test_frozen_tasks.py` must still pass for the netaddr tasks.

## Step 3: Make the kit work at sympy's size (code, kit-v1.1)
- **Measure first:** run `rag-bench` on each repo with `kit-v1`, which reports index build time, query latency and the first-call latency of `find_symbol` and `related_tests`.
- **Fix only what crosses the thresholds** (index build over 60 s, or a tool's first call over 5 s):
  - `symbols.py:172,187` and `related.py:94` parse every Python file on the first call. Build the symbol and import tables during indexing and store them with the index (`index/store.py`).
  - Cap the history indexed in `index/history.py`, for example to the last N commits, with N in the config.
- Tag the result `kit-v1.1`, and record in a new ADR why it changed and that the change is about scale, not behavior.

## Step 4: Build and freeze the tasks (no agent runs)
- **For each repo:** 6 test tasks and 1–2 dev tasks, using the existing pipeline (`build.py`, `fixsplit.classify`, 3+3 validation).
- **Selection criteria, the same as netaddr's ADR-004, plus:**
  - the fix touches 1–3 source files
  - the scoped tests pass on Windows
  - the fix comes after the cutoff and isn't in SWE-bench
- **Check each task's grading** with the existing gold, empty, wrong and cheat grade cases (the `grade-*` checkouts).
- **Issue texts:** Claude writes them, leaklint checks them, and Tomer reviews them, as before.
- **Freeze** under `eval/tasks/` with the manifest, and tag `tasks-v2`.

## Step 5: Pre-register `eval/PROTOCOL-v2.md` before any run
- **Hypotheses:**
  - **H1 (resolution):** the kit resolves more runs than vanilla, pooled over the 18 tasks.
  - **H2 (cost):** the kit costs more in turns and tokens.
  - **H3 (size, the new question):** the kit's resolution gain and its cost ratio change monotonically with repo size.
- **Analysis:**
  - a sign-flip test over tasks, pooled and per repo
  - Holm adjustment
  - for H3, a per-repo effect with a trend test across the 3 sizes
- **Fixed in advance:** the isolation recipe, the audits, and the 15-minute and 50-turn limits from `PROTOCOL.md`.
- **Budget:** 108 runs, with no reruns except for a documented infrastructure failure.

## Step 6: Runs (each step needs Tomer's explicit OK)
- **Smoke:** a `kit-smoke` on one dev task per repo, about 6 runs.
- **Eval:** 3 rounds of 36 runs. We can stop after round 1 if the quota runs short, and report it as such.

## Step 7: Analysis and write-up
- Extend `final-report` to cover several repos: the per-repo and pooled tables, and a size-trend chart.
- Keep the netaddr results reproducible byte for byte.
- Update the README status, `docs/results/` and the write-up, keeping claims only as strong as the data supports.

## Out of scope (optional later)
- Golden retrieval sets for the new repos (about 15 hand-written questions each). These cost Tomer's review time, not quota.
- Non-Python repos, which would need a new indexer.

## Verification
- `.venv\Scripts\pytest.exe -m "not network"` passes, including `test_frozen_tasks.py`, and `final-report` rebuilds netaddr's `docs/results/` with no diff.
- Every new task passes the gold case and fails the empty, wrong and cheat cases.
- The kit index and tool latency on sympy are under the thresholds in Step 3, according to `rag-bench`.
- `kit-smoke` passes on one dev task per repo, and the audit shows the arms differ only by the kit.

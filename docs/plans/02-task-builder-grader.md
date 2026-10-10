> **Status:** approved by Tomer on 2026-10-10, after four corrections he asked for before
> approving: fail-fast validation, a hard 60 s per-run timeout, the strict FAIL_TO_PASS
> flakiness rule, and network isolation for test runs. Written in plan mode and copied here
> verbatim.

# Block 2: task builder and deterministic grader (revised with Tomer's four constraints)

## Context
Phase 1, Block 2 of the approved plan (`docs/plans/01-phase1-plan.md`; ADR-001 and ADR-004 in `docs/decisions.md`).

The goal is the first "how we'll know it works" criterion: **the grader is validated before any agent runs**. For every task:
- the base commit plus the hidden tests fails FAIL_TO_PASS (F2P);
- the real fix passes F2P and PASS_TO_PASS (P2P), stably;
- grading the real fix returns "resolved", and grading an empty or wrong patch does not.

Nothing here calls Claude, so Block 2 uses no Pro quota.

**What I checked in the netaddr mirror before designing (read-only):**
- **How netaddr runs its own tests.** Its CI does `pip install .`, then bare `pytest` from the repo root, on Ubuntu, macOS **and Windows**. `pytest.ini` adds `--doctest-modules --doctest-glob="*.rst"`.
- **Nothing that could change test behaviour:** there are no `conftest.py` files, and the test folders are packages.
- **The suite is small:** about 205 test functions, plus parametrized cases and doctests.
- **Hidden tests are small.** `2c89b344a8` adds a single test, `test_ipnetwork_nohost`.
- **Older bases run on Python 3.12.** They load data through stdlib `importlib.resources`.
- **2022–2023 history is mostly features.** Dev-task candidates that are real fixes:
  - `c2b6491130` (2023-09, RFC 6164 re-land);
  - `0df293285b` (2023-12, reject invalid flags);
  - `606a44b62e` (2021-01, `is_loopback`, issue #222);
  - `2ce9c813f7` (2020-06, `spanning_cidr` regression).

**Scope.**
- **In:** task builder, isolated checkouts, patch handling, the grading pytest plugin (outcomes plus offline guard), the test runner with a hard timeout, grading logic, the validation pipeline with fail-fast, the netaddr test environment, a log sanitizer, a CLI, and a real run on all candidates.
- **Out:** issue texts and the leak lint move to Block 3. The agent runner and run audit come in phase 3.

## Decisions
1. **Grade with netaddr's own test command:** bare `pytest` from the checkout root, as its CI does. P2P therefore covers the whole suite, doctests included.
2. **Grading runs load our own stdlib-only pytest plugin, `rp_pytest`**, through `PYTHONPATH` plus `-p rp_pytest`. It does two things:
   - records exact per-test outcomes as JSON;
   - blocks the network (decision 6).

   It is never installed in the agents' environment.
3. **Hard per-run timeout of 60 s (Tomer).**
   - Output goes to log files, not pipes, so a leftover child process can't hang the runner.
   - On timeout the whole process tree is killed: `taskkill /T /F` on Windows, the process group on POSIX.
   - A timed-out validation run makes the task INVALID ("timeout"). A timed-out agent grading run is unresolved ("timeout").
4. **Validation order, with fail-fast (Tomer).** "Hidden tests" means the tests in the files that `test.patch` touches. A collection error in one of those files counts as a failing hidden test.
   1. **Base run #1:** if no hidden test fails, **stop: INVALID**, "bug not reproduced at base". The remaining repeats are skipped.
   2. **Base runs #2 and #3:** after each, any hidden test whose outcome differs from run #1 means **stop: INVALID**, "flaky hidden test".
   3. **Gold run #1:** if any hidden test does not pass, **stop: INVALID**, "the fix doesn't pass its own tests". This mirrors rule 1 and is my addition in the same spirit.
   4. **Gold runs #2 and #3:** the same stability check as for the base runs.
   5. **After all 6 runs, the strict F2P rule (Tomer):** any test anywhere that fails in some base run and passes in some gold run must fail in **all** base runs and pass in **all** gold runs. Otherwise the whole task is INVALID: "flaky F2P".
   6. **The final sets:**
      - **F2P:** tests that fail in all base runs and pass in all gold runs.
      - **P2P:** tests that pass in all 6 runs.
      - Tests that pass in every base run but are unstable in the gold runs are left out of P2P and listed as `flaky_p2p`.
      - Tests that fail in all runs are listed as `known_failing`.
5. **Outcome classes.** Pass is `passed` or `xfailed`. Fail is `failed`, `error`, a strict `xpassed`, a collection error, missing, or a timeout. `skipped` is neutral.
6. **Network isolation (Tomer).** In every grading run, `rp_pytest` patches Python's socket layer before collection starts:
   - What it blocks: `socket.socket.connect`, `connect_ex` and `sendto`, plus `socket.create_connection`, `getaddrinfo`, `gethostbyname`, `gethostbyname_ex` and `gethostbyaddr`. This covers `urllib`, `http.client`, `requests` and asyncio.
   - A blocked call raises `NetworkBlocked`, a `RuntimeError` subclass, so code that catches `OSError` doesn't silently swallow it. Each attempt is recorded with its test id.
   - Pure conversion functions such as `socket.inet_pton` keep working; netaddr uses them.
   - The test process gets no proxy variables, thanks to the env allowlist.
   - **Limit:** this is enforced inside the Python test process. A subprocess spawned by a test, or a C extension, could bypass it. netaddr is pure Python and spawns nothing, and validation records every attempt (expected: 0).
   - OS-level blocking would need a Windows Firewall rule, which requires admin rights and changes a system security setting. I won't do that; you can add one yourself if you want it.
7. **Hermetic git.** Every eval git command runs with `GIT_CONFIG_NOSYSTEM=1` and an empty `GIT_CONFIG_GLOBAL`. This laptop's `autocrlf=true` and similar settings can't change checkouts or patches.
8. **Opaque task IDs:** `netaddr-t01…` (test) and `netaddr-d01…` (dev). Agents can see their workspace path, so fix SHAs appear only in `task.yaml`.
9. **netaddr is never pip-installed in the eval environment.** Every run records `netaddr.__file__` and fails if it isn't inside the checkout.
10. **Agent patches are graded in a fresh checkout:**
    1. apply the patch;
    2. reset the hidden-test files and the protected test-infrastructure files (`pytest.ini`, any `conftest.py`) to the base version, recording whether the agent touched them;
    3. apply the hidden tests;
    4. run the suite once (stability was established during validation).
11. **Dev tasks may come from 2020–2023** (amends ADR-004, which said 2023): 2022–2023 has too few real fixes.

## Layout
```
eval/
  README.md                    how to rebuild and validate the tasks; layout; licensing
  NOTICE-netaddr.md            netaddr's BSD license (the patches contain netaddr code)
  candidates.yaml              fix SHA -> opaque id, split, source issue, why chosen
  envs/netaddr-requirements.txt   pytest==7.4.4 plus exact dependency pins
  tasks/netaddr-t01/           task.yaml, test.patch, gold.patch, p2p.txt, validation.json
src/repopilot_eval/
  gitenv.py      hermetic git runner; force_rmtree (read-only .git files on Windows)
  checkout.py    make_isolated_checkout
  fixsplit.py    classify changed paths; extract test.patch / gold.patch
  patching.py    apply_patch, reset_to_base, capture_diff (for Phase 3 agent workspaces)
  task.py        Task dataclass, YAML load/save, schema validation
  pytest_plugin/rp_pytest.py     outcome recorder + network guard (stdlib only)
  testrun.py     run the suite: env allowlist, log files, 60 s hard timeout, tree kill
  grading.py     fail-fast checks, strict F2P stability, derive sets, decide (pure logic)
  validate.py    validation pipeline + grader controls
  sanitize.py    home/repo/temp path replacement (home_path_variants moves here)
  cli.py, __main__.py   python -m repopilot_eval {build, validate, grade}
.work/ (ignored)  mirror/, checkouts/, per-run logs and raw outcome JSON
```

## Components. The unit tests are written before each component.
| Component | Behaviour | Unit tests (fixture repo or pure data) |
|---|---|---|
| `gitenv` | Run git with a hermetic env; raise on errors with stderr; `force_rmtree` | A hostile global config (`autocrlf=true`, `diff.noprefix=true`) set in the test's env has no effect; `force_rmtree` deletes read-only files |
| `checkout` | Pin a temporary branch at the base in the mirror, then `git clone --no-local --single-branch --no-tags -c core.autocrlf=false`, then remove the temp ref; in the clone: rename the branch to `master`, remove `origin`, expire the reflog | The fix and later commits are absent; `rev-list --all` equals the base's ancestors; no remotes and no tags; the reflog no longer names the mirror; working-tree bytes equal the blob bytes |
| `fixsplit` | Classify changed paths as test, source or ignored; build patches with `git diff --binary --full-index --no-renames --no-color --no-ext-diff` | Classification; base + both patches equals the fix tree; a test-deletion-only commit is flagged |
| `patching` | `apply_patch` checks first; `reset_to_base` restores modified files and deletes new ones; `capture_diff` includes untracked files | Each case, including conflicts and binary safety |
| `task` | Schema v1, with the Block 3 fields (`issue`, `specified`, `reviewed_by`) left empty | Round-trip; rejects a bad SHA, a missing field, or "valid" status with empty F2P |
| `rp_pytest`: outcomes | `nodeid -> passed/failed/error/skipped/xfailed/xpassed`, collection errors, versions, `exitstatus`, the probe module's `__file__`; JSON to `--rp-outcomes` | `pytester` in a subprocess: pass, fail, skip, xfail, strict xpass, setup error, teardown error, parametrized ids, a doctest module, a file that fails to collect |
| `rp_pytest`: offline | Patches the socket functions in `pytest_configure`; raises `NetworkBlocked`; records attempts | Connecting to `203.0.113.1:80` (TEST-NET, unroutable) fails with `NetworkBlocked` and is recorded; a DNS lookup of `example.invalid` is blocked; `socket.inet_pton` still passes |
| `testrun` | Allowlisted env (`SYSTEMROOT`, `TEMP`, `PATH`…, no proxy variables), `PYTHONHASHSEED=0`, `PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`, output to log files, **60 s timeout with tree kill**; pytest exit codes 2–4 count as infrastructure errors | An infinite-loop test times out and the runner returns within the bound; **a test that spawns a long-sleeping grandchild still returns within the bound, and the grandchild is gone**; `PYTEST_ADDOPTS` doesn't leak in |
| `grading` | `check_reproduced(base1)`, `check_stable(hidden, runs)`, `check_fix_passes(gold1)`, `check_strict_f2p(base_runs, gold_runs)`, `derive`, `decide` | Table-driven: each fail-fast reason; the strict flaky-F2P rule invalidates the task; missing counts as fail; a collection error counts as failing hidden tests; `xfail` and `skip` handling; resolved only when all F2P and all P2P pass |
| `sanitize` | Home, repo and temp-folder paths replaced; the hygiene test imports `home_path_variants` from here | Windows, forward-slash and Git Bash spellings; case-insensitive |
| end-to-end | `build`, then `validate`, then `grade` on fixture repos with this repo's `.venv` pytest | F2P is exactly the new test; **fail-fast stops after one run when the bug isn't reproduced** (the run count is asserted); **a flaky hidden test (driven by a counter file) makes the task INVALID**; grading the gold patch resolves, an empty or wrong patch doesn't |

## Real validation on netaddr
1. **Create the netaddr test environment.** `py -3.12 -m venv .venv-netaddr`, then `.venv-netaddr\Scripts\python.exe -m pip install pytest==7.4.4`. Freeze the exact pins into `eval/envs/netaddr-requirements.txt`. This is the only step that uses the network.
2. **Build the tasks:** `.venv\Scripts\python.exe -m repopilot_eval build --candidates eval\candidates.yaml` builds 10 test candidates and 4 dev candidates.
3. **Validate:** `.venv\Scripts\python.exe -m repopilot_eval validate --all --runs 3 --timeout 60`. This applies the fail-fast and strict-flakiness rules above and writes F2P into `task.yaml`, plus `p2p.txt` and a sanitized `validation.json` (environment, run count, stop reason, counts, `flaky_p2p`, `known_failing`, network attempts, timings).
4. **Grader controls for each valid task:** grading the gold patch must resolve; grading an empty patch and another task's gold patch must not.
5. **Acceptance:**
   - every task ends valid, or invalid with a stated reason and the run where it stopped;
   - no grading run made a network attempt;
   - no valid task hit the timeout;
   - `netaddr.__file__` was inside the checkout in every run;
   - all controls behaved as expected;
   - about 2–3 dev tasks are valid.

   My expectation is that at least 8 of the 10 test candidates validate. If fewer do, I report why rather than loosening the rules.

## Implementation order (about 3.5 h)
1. Copy this plan to `docs/plans/02-task-builder-grader.md`.
2. Write the fixture-repo helper and the unit tests, see them fail, then implement, in this order: `gitenv`, `checkout`, `fixsplit`, `patching`, `task`, `rp_pytest`, `testrun`, `grading`, `sanitize`, the end-to-end tests.
3. Write the CLI, `eval/README.md`, `NOTICE-netaddr.md` and `candidates.yaml`.
4. Create the netaddr environment, then run build and validate on the real candidates.
5. Write the DEVLOG entry (your prompt and these four corrections verbatim, what was done, what went wrong, decisions), and record the ADR-004 amendment.
6. Commit as you, with the trailer.
- **The task set is not frozen yet.** Freezing (`tasks-v1`) happens in Block 3.

## Verification (definition of done)
- `.venv\Scripts\pytest.exe` passes, including the timeout, tree-kill, offline, fail-fast and flaky-F2P tests, and `ruff check .` is clean. The new tests need only git and Python, so they also run in CI on Ubuntu and Windows (once pushed).
- A validation report table lists each task with its status, the reason and the run where it stopped, F2P and P2P counts, `flaky_p2p`, network attempts and runtime. It goes into the DEVLOG and `eval/README.md`.
- `git status` is clean after the runs; everything temporary stays under the ignored `.work/`.
- The hygiene test passes: no home paths in the committed `validation.json` files.

## What I'm unsure about
- **The 60 s cap might cut runs short.** A full netaddr run on Windows should take about 5–20 s, but if real runs come close to 60 s the cap would mark valid tasks as timed out. I'll report the measured times rather than raise the cap silently.
- **Platform-specific failures on Windows.** Some candidates may fail validation there: `3644adaa75` touches a macOS-only test, and `cd351598e5` changes the fallback `inet_pton`. They'll be reported as invalid.
- **Older dev bases.** The 2020–2021 bases may not run cleanly under pytest 7.4.4 on Python 3.12, which would mean fewer dev tasks.
- **Writes to the mirror.** `make_isolated_checkout` briefly creates and removes a branch ref in the mirror, our local cache. I chose this over fetching by SHA, which depends on upload-pack settings I haven't verified.

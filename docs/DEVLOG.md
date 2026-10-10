# Development log

One entry per work block, oldest first. Each entry records Tomer's prompt verbatim, what
Claude did, what went wrong and how it was caught, and what was decided. Architecture
decisions are numbered in [decisions.md](decisions.md); approved plans are in [plans/](plans/).

---

## 2026-10-09 · Planning: review of the draft plan, Phase 1 plan

### Prompt (Tomer, verbatim)
```text
I'm building RepoPilot: a Claude Code kit that any engineering team can drop into a
repository so Claude Code works like an engineer who already knows the codebase, its
history and the team's conventions.  The process matters as much as the code.

THE PROBLEM
On an unfamiliar repo, Claude Code (like a new engineer) wastes time rediscovering the
structure, misses project conventions, and has no access to WHY the code is the way it
is (git history). Teams adopting AI coding tools also have no evidence that their setup
actually helps.

WHAT TO BUILD
1. An MCP server ("repo-knowledge") with hybrid RAG (BM25 + embeddings, RRF fusion) over
   code (AST chunks with exact line ranges), docs and git history, plus find_symbol,
   related_tests and get_conventions.
2. A Claude Code plugin: skills (onboard, fix-issue, review), a read-only reviewer
   subagent, and a pre-commit hook that blocks commits with secrets or failing tests.
3. A SWE-bench-style eval: real bug-fix commits from netaddr/netaddr, checked out at the
   parent commit, with the fix's own tests hidden and used for grading. Compare vanilla
   Claude Code vs Claude Code + RepoPilot, headless (claude -p).
4. A retrieval eval (golden questions -> recall@5 / MRR) and an LLM-as-judge for answer
   quality that I validate against my own manual grades.

HOW WE'LL KNOW IT WORKS
- The grader is validated before any agent runs: the base commit fails the hidden tests,
  the real fix passes them.
- The two eval arms differ only by the kit.
- Results reproduce from saved logs.

CONSTRAINTS
- Windows 10 laptop, no GPU.
- The project requires Python >= 3.12 isolated within a virtual environment (.venv). All commands must run explicitly via the venv interpreter.
- Claude Pro plan, so eval runs must be few (~10 tasks x 2 arms) and cheap.
- Public GitHub repo with CI.
- All files, commits and docs use my identity (Tomer Shulman, tshulman5@gmail.com) and
  only paths inside this project.

NON-GOALS
No model training, no web UI beyond a static results page, Python repos only.

HOW I WANT TO WORK
- Plan before code, for every component. Tell me what you're unsure about instead of
  guessing.
- Verify, don't assume: check facts against real sources (the netaddr repo, the Claude
  Code docs for plugin and hook formats on Windows) before building on them.
- Deterministic parts get unit tests first.
- Keep docs/DEVLOG.md: after each work block, log my prompt, what you did, what went
  wrong and what we decided.

STARTING POINT
A draft plan from an earlier planning session is in docs/plans/00-initial-plan.md.
Don't just follow it. Review it critically: what's wrong, risky or missing? Then propose
a concrete plan for Phase 1 only. Don't write code yet.
```
*Edited quote:* at Tomer's request during Block 0, the Python line in this quote was reworded to
the project's standard phrasing. The original named the laptop's old system interpreter.

Tomer's answers to the four questions Claude asked (verbatim):
- GitHub repo: `shulmantomer/repopilot, public (Recommended)`
- How to copy the draft: `no need anymore of pikuah-rag it is a different project`
- Runner for the Q&A eval: `claude plugin eval for Q&A (Recommended)`
- How the kit arm is triggered: `Identical prompts (Recommended)`

### What Claude did
1. Looked for the draft. The project folder was empty and not a git repository, and
   `docs/plans/00-initial-plan.md` did not exist. The draft was found in Claude Code's
   plan-mode folder, where the earlier plan-mode session had saved it.
2. Checked the laptop: the Python launcher, git configuration, the `gh` login, the Claude Code
   version, and the user-level Claude Code configuration.
3. Checked the draft's claims against real sources:
   - the Claude Code docs: CLI reference, headless mode, hooks, plugin reference, memory,
     permissions, environment variables, plugin evals;
   - netaddr through the GitHub API: commit SHAs, commit count, the `pyproject.toml`
     migration date, test layout, `pytest.ini`, `.gitattributes`, license, linked issues.
4. Wrote a critical review (what holds up, what's wrong, risky or missing) and a Phase 1 plan,
   asked four decisions, and got the plan approved:
   [plans/01-phase1-plan.md](plans/01-phase1-plan.md).

### What went wrong, and how it was caught
- **The draft wasn't where the prompt said.** Caught by listing the project folder first; the
  draft is now copied to [plans/00-initial-plan.md](plans/00-initial-plan.md).
- **Claude's own wrong assumption.** Claude suspected the draft had invented
  `--permission-prompts none`. The CLI reference shows the flag exists (since v2.1.259).
  Caught by checking before "correcting" the draft. Lesson: verify before criticizing, not
  only before building.
- **The app quit while the plan was waiting for approval.** After the restart, Claude checked
  that the plan file was intact and the project folder untouched, then asked for approval
  again.

### Eval leakage risks found in the draft
These would let the two arms differ by more than the kit, or let an agent see the fix. Init-event
diffs, the draft's only arm check, show almost none of them.
1. **`CLAUDE.md` inheritance.** Claude Code loads `CLAUDE.md` from the working directory and
   every parent directory, plus `~/.claude/CLAUDE.md`. Eval workspaces must live inside this
   repo, so they would inherit RepoPilot's own `CLAUDE.md`.
2. **User settings.** Both arms would get the user's `effortLevel: xhigh` (an uncontrolled
   variable that also burns Pro quota), the default model, and broad allow rules such as
   `PowerShell(pip *)`. With that rule, `pip download netaddr==1.3.0` hands the agent the
   fixed code.
3. **Reads outside the working directory.** Claude Code's built-in read-only commands (`cat`,
   `grep`, `find`, read-only `git`) run without a prompt in every permission mode, even outside
   the working directory, unless `permissions.blockReadsOutsideWorkingDirectories` is set.
   The hidden tests, gold patches and netaddr mirror all live inside this repo.
4. **`git worktree` leaks the future.** A worktree shares refs and objects with the full clone,
   so `git log --all` shows the fix commit. The draft's "ancestors only" rule protected only
   RepoPilot's history index.
5. **Other channels.** Auto memory is on by default, WebFetch and WebSearch were not removed,
   and claude.ai MCP connectors load unless `--strict-mcp-config` is used.
6. **Developer leakage.** The draft planned to "iterate the skills on what fails" on netaddr,
   which could tune the kit to the test tasks.

Mitigations: per-task clones holding only ancestors of the base commit, plus explicit
isolation flags and environment variables and a post-run audit of every tool call (ADR-001,
proven by the Phase 1 smoke test, ADR-005); a dev/test task split (ADR-004); and tagging the kit
before any test-task run.

### Windows CRLF pitfalls
- This laptop has `core.autocrlf=true` both globally and system-wide, and GitHub's Windows
  runners default to it as well.
- netaddr has carried `* -text` in `.gitattributes` since 2020-06-14 because CRLF conversion
  breaks its tests on Windows. Every candidate base commit (2023–2024) includes that file.
- The grader applies patches with `git apply`. A CRLF checkout would make the working tree
  differ from the patches' LF context, so patches could fail to apply or show whole-file diffs.
- Fixtures, golden files and logs must be byte-identical on Windows and on Linux CI.
- **Decisions:**
  - This repo uses `* text=auto eol=lf` and `*.patch -text` in `.gitattributes`, plus a
    repo-local `core.autocrlf=false`.
  - Task clones use `core.autocrlf=false`.
  - A Block 2 unit test asserts that working-tree bytes equal blob bytes.

### `--bare` and the Claude Pro plan
- The Claude Code docs recommend `--bare` for scripted and CI runs, because it skips hooks,
  plugins, MCP servers, auto memory and `CLAUDE.md` discovery. They also say it will become the
  default for `-p` in a future release.
- But bare mode never reads OAuth credentials or the system keychain. It needs
  `ANTHROPIC_API_KEY` or an `apiKeyHelper`, so the Pro subscription login does not work there.
- **Decision (ADR-002):** don't use `--bare`; build the isolation from explicit flags and
  environment variables (ADR-001) and prove it on this machine.
- **Risk to watch:** if a later Claude Code release makes bare mode the default for `-p`, the
  eval runner breaks on a subscription login. Every run therefore records the Claude Code
  version, and the version is pinned for the eval window (open decision D4).

### Other findings
- Bare `bash` on this laptop resolves to the WSL launcher, not Git Bash, so it must not appear
  in hooks, scripts or docs. The project requires Python >= 3.12 isolated within a virtual
  environment (.venv). All commands must run explicitly via the venv interpreter.
- A PreToolUse command hook that times out does not block the tool call (the default timeout is
  600 s). The commit guard must time-box its own test run and fail closed.
- netaddr has only about 10 bug-fix commits with tests after its 2024-01-03 move to
  `pyproject.toml`. Four of them encode a behaviour or API choice, and all are small fixes that
  are probably in the model's training data. Expect a ceiling effect, and pre-register process
  metrics (ADR-004, `eval/PROTOCOL.md`).
- `claude plugin eval` already runs a plugin's cases with and without the plugin, in clean
  isolation. It can't run hidden tests or grant shell access on native Windows, so it fits the
  Q&A eval but not the bug-fix eval (ADR-006).

### Decisions
- Public GitHub repo `shulmantomer/repopilot`, created after a final OK.
- The draft is copied verbatim, minus the reference to a different project (ADR-003).
- Q&A and LLM-judge eval on `claude plugin eval`; a custom `claude -p` runner for the bug-fix
  eval only (ADR-006).
- Identical prompts in both arms of the bug-fix eval (ADR-007).
- ADR-001 (isolation, proposed), ADR-002 (no `--bare`), ADR-004 (task-pool rule).

---

## 2026-10-09 · Phase 1, Block 0: bootstrap

### Prompt (Tomer, verbatim)
```text
The app was quit while you were working. Please continue from where you left off.
```
```text
approve

Environment confirmed:
- Python 3.12.10 is installed and accessible via `py -3.12`.
- You must strictly use `py -3.12` when creating the virtual environment (`py -3.12 -m venv .venv`) and use `.venv\Scripts\python.exe` / `.venv\Scripts\pytest.exe` for all commands. Never run bare `python`.
- Git author: Set local identity to Tomer Shulman <tshulman5@gmail.com>.
- DEVLOG: Log the eval leakage risks, Windows CRLF pitfalls, and the --bare CLI Pro limitation into docs/DEVLOG.md as agreed.

Proceed with the Phase 1 bootstrap block.
```
Mid-block request (Tomer). This is verbatim, except that the interpreter's name is redacted,
because the request itself asks for it to be removed:
```text
Please clean up any mentions of "[old system interpreter]" or "[old system interpreter and version]" across the repo (in CLAUDE.md, docs/DEVLOG.md, and .github/workflows/ci.yml).

Instead, standardize the phrasing simply as:
"The project requires Python >= 3.12 isolated within a virtual environment (.venv). All commands must run explicitly via the venv interpreter."
```
Answers to Claude's two follow-up questions (verbatim):
- Scope of the cleanup: `Everywhere, my quoted prompt too`
- How CI should match the sentence: `CI creates and uses .venv too (Recommended)`

### What Claude did
1. **Repository.** Confirmed `py -3.12` is Python 3.12.10. Ran `git init -b main` and set
   the repo-local `user.name`, `user.email` and `core.autocrlf=false`. Checked
   `git var GIT_AUTHOR_IDENT` and `git var GIT_COMMITTER_IDENT`: both are Tomer.
2. **Files.**
   - Line endings and packaging: `.gitattributes`, `.gitignore`, `LICENSE` (MIT),
     `README.md`, and `pyproject.toml` (Python >= 3.12, PyYAML; dev extras pytest and ruff).
   - Package stubs `src/repopilot` (the kit) and `src/repopilot_eval` (the eval harness).
   - `CLAUDE.md` with the rules for building RepoPilot.
   - [decisions.md](decisions.md) with ADR-001 to ADR-007.
   - Copies of the draft and the approved Phase 1 plan in [plans/](plans/).
   - This log, and the CI workflow `.github/workflows/ci.yml`.
3. **Tests first** (`tests/test_repo_hygiene.py`).
   - Unit tests for the helpers: the home-path spellings, including the Git Bash `/c/...` form,
     and a leak finder that skips binary files.
   - Two repository checks: no home-directory path in any file a commit could publish, and every
     commit authored and committed by Tomer.
4. **Environment.** Created the venv with `py -3.12 -m venv .venv` and installed with
   `.venv\Scripts\python.exe -m pip install -e ".[dev]"`: pytest 9.1.1, ruff 0.17.0,
   PyYAML 6.0.3.
5. **Results.** `.venv\Scripts\pytest.exe` gave 4 passed and 1 skipped; the identity check skips
   until the first commit exists. `ruff check .` was clean.
6. **Proved the leak check bites.** Planted a temporary untracked file containing the home
   path. The check failed and named the file; after the file was removed it passed again.
7. **Mid-block cleanup.**
   - Found six mentions of the laptop's old system interpreter: in `CLAUDE.md`, the CI
     workflow, the DEVLOG (one of them inside Tomer's verbatim prompt) and the plan copy.
   - Asked before editing, because one mention was inside the verbatim quote and the new
     sentence didn't match how CI ran Python.
   - Replaced all six with the standard sentence. The quote now carries an "Edited quote" note.
   - CI now creates `.venv` with setup-python's explicit interpreter path, then runs pip, ruff
     and pytest through the venv interpreter. On Windows runners this uses Git Bash; a local
     check confirmed Git Bash can run a program given as a backslash Windows path.

### What went wrong, and how it was caught
- **Stale CI actions.** From memory, the CI would have used `actions/checkout@v4` and
  `actions/setup-python@v5`. Checking the GitHub API showed both run on the deprecated Node 20,
  and the current majors are v7 (Node 24). CI uses v7.
- **Inconsistent ADR number in the plan.** The approved plan called the isolation ADR
  "ADR-003" in one place and listed it first in another. The copy in `docs/plans/` was
  corrected to ADR-001.
- **CI contradicted the new rule.** The standard sentence says every command runs through the
  venv interpreter, but the first CI draft ran setup-python's interpreter directly. Caught
  while applying the cleanup; CI now uses a `.venv` as well.

### Decisions
- One distribution with two packages for now: `repopilot` (the kit) and `repopilot_eval`
  (the eval harness).
- CI runs ruff and `pytest -m "not network"` on Ubuntu and Windows with Python 3.12. It checks
  out the full history so the identity check covers every commit.
- The standard wording for the Python requirement, used in `CLAUDE.md`, CI and the docs: "The
  project requires Python >= 3.12 isolated within a virtual environment (.venv). All commands
  must run explicitly via the venv interpreter." CI follows it too: setup-python's interpreter
  creates `.venv`, and everything else runs through `.venv`'s interpreter.

### Next
Create the GitHub repo after Tomer's final OK, push, and confirm CI is green. Then Block 1:
the verified-facts file and the netaddr mirror.

---

## 2026-10-09 · Phase 1, Block 1: verified facts and the netaddr mirror

### Prompt (Tomer, verbatim)
Answers to Claude's two questions before publishing:
- Create the public repo and push now?: `Not yet`. The option read: "Keep everything local for
  now; I continue with Block 1 and we publish later."
- Keep the `Co-Authored-By: Claude` trailer on commits?: `Keep the trailer`

### What Claude did
1. **Mirror.** Cloned netaddr as a bare repository into `.work/mirror/netaddr.git`
   (16.4 MB, 53 refs, gitignored). This used `--bare` instead of the plan's `--mirror`, because
   `--mirror` also fetches GitHub's pull-request refs, which no task needs.
2. **Re-checked the planning-time facts against the real history:**
   - `master` head is `d340feab54`, with 811 commits.
   - The move to `pyproject.toml` is `095b0af936` (2024-01-03).
   - `.gitattributes` has been `* -text` since 2020-06-14.
   - The `pytest.ini` options and the dev pins match.
   - All 11 SHAs in the draft are on `master`, each with one parent.
3. **Scanned the candidate pool.** Of the 112 non-merge commits after the pyproject move, 20
   change both source and tests. Exactly 10 are bug fixes: the draft's candidates.
   `10ac74778c` only deletes tests, and the other 9 are refactors, removals, a reformat or
   deliberate behaviour changes.
4. **Wrote [research/verified-facts.md](research/verified-facts.md).** It lists every fact the
   plans rely on, with its source and the date checked, plus a corrections table and the
   candidate pool.

### What went wrong, and how it was caught
- **Parse error.** The first mirror command never ran, because a `;` inside `( )` is invalid in
  PowerShell 5.1 and the whole script failed to parse. Checked that nothing had been created,
  fixed the syntax and ran it again.
- **Slow scan.** The history scan was slow on Windows (several git processes per commit) and
  moved to the background. The results were unaffected.
- **Two facts refined:**
  - Three commit dates differ by one day between the GitHub API, which reports UTC, and
    `git log`, which shows the author's timezone.
  - netaddr's "34 test files" are 34 files, of which 32 are Python.

### Decisions
- **Publishing is deferred (Tomer).** Everything stays local until a later OK.
- **The co-author trailer stays (Tomer).** Commits keep the `Co-Authored-By: Claude` trailer;
  author and committer are Tomer.
- **The mirror is a bare clone,** without pull-request refs.
- **Two variables stay unconfirmed:** `DISABLE_AUTOUPDATER` and `ENABLE_CLAUDEAI_MCP_SERVERS`
  were not confirmed in the docs. Check them before relying on them.

### Next
Block 2, the task builder and grader. It starts with its own plan in plan mode, per the working
agreement.

---

## 2026-10-10 · Phase 1, Block 2: task builder and deterministic grader

### Prompts (Tomer, verbatim)
```text
Let's proceed to Block 2. Enter plan mode and present the concrete plan for the task builder and the deterministic grader.
```
Corrections sent before approving the plan:
```text
Hold on, I have a few architectural corrections and improvements before approving Block 2:

1. Fail-fast during validation: In validate.py, if the first base run does not fail F2P (meaning the bug isn't reproduced), abort immediately for that task instead of running all 3 repeats. Don't waste time on invalid tasks.
2. Hard Timeout: Ensure testrun.py enforces an explicit per-run subprocess timeout (e.g., 60s max) so infinite loops or hung tests on Windows fail gracefully.
3. Strict F2P Flakiness Rule: If any F2P test exhibits flakiness across runs, mark the entire task as INVALID immediately. We cannot evaluate agents against unstable target tests.
4. Network Isolation: Ensure test runs explicitly block network access or enforce offline execution so tests remain completely hermetic.

Update the Block 2 plan with these constraints, then proceed.
```
Mid-block request:
```text
A few quick clarifications to sharpen eval/README.md and ensure no edge cases:

1. In the P2P definition, clarify that skipped tests are excluded from p2p.txt so they don't cause false failures during grading.
2. In the patch grading steps, explicitly confirm that resetting test files also cleans up any new untracked files added by the agent in netaddr/tests/ (e.g. via git clean).
3. Under Offline execution, add a note that full OS-level sandbox isolation is deferred to containerized runs, while Python-level socket blocking enforces local hermeticity.
```
Sent twice, after the app quit mid-block:
```text
The app was quit while you were working. Please continue from where you left off.
```
Review request before the commit:
```text
Before we commit and move to Block 3, show me the summary of the tasks that were validated:
1. Print the contents of eval/tasks/SUMMARY.md (the table showing all tasks, their status, F2P count, P2P count, and runtimes).
2. For two sample tasks (e.g., t02 and one dev task), show me what the exact FAIL_TO_PASS test is and what bug it addresses.
```
Reply to Claude's proposal to close the t10 self-test gap before committing:
```text
go
```

### What Claude did
1. **Plan.** Read-only checks in the netaddr mirror shaped the plan:
   - how netaddr's CI runs its tests, the test layout and suite size;
   - the shape of a hidden test patch;
   - how older bases load their data;
   - which pre-2024 fixes could serve as dev tasks.

   Tomer's four corrections were added. The plan was approved and copied to
   [plans/02-task-builder-grader.md](plans/02-task-builder-grader.md).
2. **Checked git before relying on it.** A missing file or `nul` in `GIT_CONFIG_GLOBAL`
   disables the global config on this machine without an error. Hermetic git is built on that.
3. **Tests first, module by module** (code in `src/repopilot_eval/`, tests in `tests/`):
   - hermetic git;
   - isolated checkouts holding only the base and its ancestors;
   - splitting a fix into hidden tests, gold patch and ignored files;
   - patch handling;
   - the task schema;
   - the grading pytest plugin (exact outcomes plus a network block);
   - the test runner (60 s hard timeout, process-tree kill);
   - the grading rules (fail-fast, strict FAIL_TO_PASS, derived sets, resolved decision);
   - the path sanitizer;
   - end-to-end tests on fixture repositories, and the CLI.
4. **netaddr test environment.** `.venv-netaddr` has pytest 7.4.4, pytest-cov 4.1.0 and
   coverage 7.16.2, pinned in `eval/envs/netaddr-requirements.txt`. netaddr is not installed.
5. **Tasks.** Built 14 tasks (10 test, 4 dev) from `eval/candidates.yaml` and validated them
   (3 runs per phase, plus the grader self-test). The results are below and in
   `eval/tasks/SUMMARY.md`.
6. **Made the README's grading claims true.** Tomer's clarification 2 described behaviour the
   grader didn't have, so it became code first (see below), then documentation.

### What went wrong, and how it was caught
- **A confounded experiment.** The first git-config check ran inside this repository, whose
  repo-local `core.autocrlf=false` masked every case, so all of them came out `false`. Caught
  because the baseline also said `false`. Re-ran it outside any repository, with
  `--show-origin`.
- **One module skipped the red step.** `task.py`'s tests were written in the same step as the
  code and never run red on their own. Every other module ran red first.
- **Slow tests.** Each test rebuilt the fixture repository, so the git tests took 52 s. Made
  the fixtures session-scoped: 22 s.
- **Rough first draft of `validate.py`.** It had a hand-built patch string, a convoluted loop,
  and a dead conditional expression in the summary table. All three were rewritten; the patch
  string became `new_file_patch` with its own test.
- **Lint.** ruff found 70 lines over 100 characters. Fixed with `ruff format` plus manual splits.
  Splitting one line exposed a message bug: the flaky-test message didn't name the run.
- **Tests that could pass for the wrong reason:**
  - the process-tree-kill test would pass if `pid_alive` were broken, so `pid_alive` got its own
    test;
  - the cheat controls would pass if the cheats never worked, so tests now show that a cheating
    `conftest.py`, and a new test module that monkeypatches the code, **do** resolve the task
    when the protection is switched off.
- **A README claim that wasn't true.** Tomer asked the README to confirm that grading deletes
  new untracked files under `netaddr/tests/`. It didn't. It was also a real hole: pytest imports
  every module during collection, so such a file could monkeypatch netaddr and fake a pass. Now
  grading discards everything a patch changed under the test directories (`git checkout` plus
  `git clean`), tested before the README says so.
- **Five tasks failed with pytest exit code 4 on the first full validation** (t01 and all four
  dev tasks): a usage error, before any test ran. The cause: netaddr's `pytest.ini` carried
  `--cov` options until 2024-02-08. Fixes:
  - installed pytest-cov (netaddr's pin, 4.1.0) with coverage 7.16.2, because netaddr's 6.5.0
    has no Python 3.12 wheel;
  - added a per-repo `pytest_args` setting; netaddr's is `--no-cov`.

  Everything was then rebuilt and validated again, so the committed results come from the
  committed code.
- **t01 is invalid on Windows, as the plan feared.** Fail-fast stopped it at base-1: its four
  hidden tests already pass at the base. The removed lines in `test_platform_osx.py` explain
  why: only macOS's `inet_pton` accepted leading zeros, so the bug never existed on Windows.
- **The app quit twice.** After each restart Claude checked the state before continuing. One
  aborted `pip install` was re-run only after confirming nothing had been installed.
- **t10's "wrong fix" control never ran.** It was caught while preparing the review Tomer asked
  for. t10's base (2024-05-27) already contains every other task's fix, so none of them can
  be applied again.
  - **Fix:** when no other fix applies, the wrong fix is a comment-only change to a file the
    real fix touches, and every control now records which wrong patch it used.
  - **Tests:** written red first.
  - **Results:** all tasks were re-validated, so every `validation.json` comes from the
    committed code.
- **A misleading inspection.** PowerShell's `ConvertFrom-Json` failed on t02's and t07's
  results, so they briefly looked like "no controls". It rejects keys that differ only in case,
  such as netaddr's `...[2001:0DB8...]` and `...[2001:0db8...]` test ids. The JSON is valid and
  the grader's Python code is case-sensitive; the results were re-read with Python.

### Results
From the final validation run (`eval/tasks/SUMMARY.md`, 1,091 s for all 14 tasks, including
the grader self-test). Run times are slower than usual: the unit suite was running at the
same time. The FAIL_TO_PASS and PASS_TO_PASS counts are identical to the run before it.

| Task | Split | Status | Stopped at | F2P | P2P | Flaky | Known failing | Network | Slowest run (s) | Self-test |
|---|---|---|---|---|---|---|---|---|---|---|
| netaddr-t01 | test | invalid: bug not reproduced (macOS-only) | base-1 | 0 | 0 | 0 | 0 | 0 | 6.9 | – |
| netaddr-t02 | test | valid | complete | 2 | 330 | 0 | 0 | 0 | 9.8 | ok |
| netaddr-t03 | test | valid | complete | 1 | 332 | 0 | 0 | 0 | 9.8 | ok |
| netaddr-t04 | test | valid | complete | 1 | 332 | 0 | 0 | 0 | 11.2 | ok |
| netaddr-t05 | test | valid | complete | 4 | 335 | 0 | 0 | 0 | 10.9 | ok |
| netaddr-t06 | test | valid | complete | 2 | 338 | 0 | 0 | 0 | 10.6 | ok |
| netaddr-t07 | test | valid | complete | 6 | 341 | 0 | 0 | 0 | 11.1 | ok |
| netaddr-t08 | test | valid | complete | 1 | 347 | 0 | 0 | 0 | 16.6 | ok |
| netaddr-t09 | test | valid | complete | 2 | 348 | 0 | 0 | 0 | 11.7 | ok |
| netaddr-t10 | test | valid | complete | 1 | 350 | 0 | 0 | 0 | 11.0 | ok (comment-only wrong fix) |
| netaddr-d01 | dev | valid | complete | 1 | 265 | 0 | 0 | 0 | 6.7 | ok |
| netaddr-d02 | dev | valid | complete | 1 | 269 | 0 | 0 | 0 | 3.4 | ok |
| netaddr-d03 | dev | valid | complete | 1 | 271 | 0 | 0 | 0 | 3.3 | ok |
| netaddr-d04 | dev | valid | complete | 2 | 275 | 0 | 0 | 0 | 3.6 | ok |

- **Test pool:** 9 of 10 valid. The plan expected at least 8.
- **Dev pool:** 4 of 4 valid. The plan expected 2–3.
- **Across all runs:** no flaky tests, no known-failing tests, no network attempts, no timeouts.
- **Self-test:** every valid task passed. The real fix resolves; the empty patch, the cheating
  `conftest.py` and the wrong fix don't.
- **Unit suite:** 88 tests pass.
- **The CRLF precaution was needed.** d02's hidden test file was committed to netaddr with CRLF
  line endings (26 lines, 26 CR bytes). Its `test.patch` carries exactly those bytes. Because
  `*.patch` is `-text` in `.gitattributes`, git stores them unchanged; with normal text handling
  they would have been converted and the patch would no longer match the original.

### Decisions
- **ADR-008:** the grading rules.
- **ADR-004 amendment:** dev tasks may come from 2020–2023.
- **Interpretations Claude made, for Tomer to confirm:**
  - skipped hidden tests are neutral at fix-1;
  - a fix that breaks tests outside the hidden files invalidates its task;
  - the test-directory cleanup also restores *modified* tracked test files, not only new ones;
  - coverage 7.16.2 is used instead of netaddr's pin.
- **For Phase 3:** netaddr's `.gitignore` doesn't cover a root `.coverage` file. The agent runner
  must keep it out of agent diffs.

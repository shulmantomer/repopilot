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

---

## 2026-10-10 · Phase 1, Block 3: issue texts, leak check, PROTOCOL.md, tasks-v1 freeze

### Prompt (Tomer, verbatim)
```text
Confirmed on all four decisions:
1. Skipped hidden tests are neutral.
2. Regression on external tests invalidates the task.
3. Reverting edits to existing test files during grading is the right anti-cheat policy.
4. Using coverage 7.16.2 on Python 3.12 is fully approved.


Proceed to Block 3 in plan mode. In your plan, make sure to cover:
1. Issue text formulation: ensure issues clearly specify expected behavior (especially for tasks with spec risk like t02) without leaking the exact code diff or solution hints.
2. The leak-checking mechanism: automated linting against solution tokens.
3. Writing eval/PROTOCOL.md and the formal freeze to tasks-v1.
```
The four Block 2 interpretations are therefore confirmed decisions, recorded in ADR-008. The
plan was approved as written and copied to
[plans/03-issues-protocol-freeze.md](plans/03-issues-protocol-freeze.md).

### What Claude did (up to Tomer's review)
1. **Schema.** `task.yaml` has a new `issue` group: `file`, `specified`, `acknowledged`,
   `reviewed_by`, `reviewed_on`. The plan named these `issue_file` and `issue_review`; one
   group turned out simpler. All 14 tasks were migrated.
2. **Leak check** (`leaklint.py`, the `lint` command), tests first. It compares each issue with
   the task's own solution, read from the mirror. A *solution token* is a token on a line the
   fix changes (a line diff of each changed file); comments and docstrings don't count.
   - **Errors, never waivable:** a commit SHA prefix, a GitHub reference, a copied line of the
     fix, the fix commit's subject.
   - **Warnings, fixed or acknowledged with a reason:** distinctive non-public solution
     identifiers, new string literals, file and module names, hidden test names and lines, and
     a copied assignment value (`fix-expression`, new, see below).
   - **Info:** plain lowercase words from the fix.
3. **Verified reproductions** (`repro.py`, `check-repro`), tests first. Each issue's first Python
   block runs at the base and with the real fix, offline and with a 60 s limit, in isolated
   checkouts. The sanitized outputs go to `repro.json` and must differ.
4. **Review and freeze tooling** (`review.py`, `freeze.py`; the `acknowledge`, `record-review`,
   `review` and `freeze` commands), tests first. `freeze` refuses until every precondition
   holds, then writes `eval/tasks/MANIFEST.sha256`; `tests/test_frozen_tasks.py` checks the
   manifest whenever it exists. Supporting changes:
   - `testrun.run_with_timeout`: the timeout and process-tree kill, now shared with
     `check-repro`;
   - `gitenv.read_blobs`: reads many files from the mirror with one `git cat-file --batch`.
5. **Issue texts.** Wrote `issue.md` for the 13 valid tasks. Every "Actual behaviour" section is
   the real output at the base, and every reproduction's output changes with the real fix. The
   lint reports no errors and no unacknowledged warnings.
6. **Acknowledgements proposed for Tomer's approval:**
   - t06 names `netaddr.fbsocket`, and t09 names `netaddr.strategy.ipv4`: the hidden tests
     call these modules directly;
   - d02 shows `IPNetwork('::1/128')`, the only IPv6 loopback network. It is also the value the
     fix assigns, and part of a hidden-test line.
7. Generated `eval/tasks/REVIEW.md` and stopped for Tomer's review.

### What went wrong so far, and how it was caught
- **The plan described t07's bug wrongly.** It said `valid_ipv4` doesn't raise for non-string
  input. Running the reproduction at the base showed that it raises `AttributeError` (while
  `valid_ipv6` raises `TypeError`); the issue is written around that. Caught by the rule that
  "Actual behaviour" comes from a real run.
- **The first leak-check design missed a solution identifier.** It compared how often each
  token occurs before and after the fix. `IPV6_LOOPBACK` appears equally often in both, on a
  line d02's fix rewrites, so it was invisible. Now every token on a changed line counts.
- **A false error on real data.** The copied-fix-code check flagged d02's issue for
  `IPNetwork('::1/128')`, the right-hand side of the fix's new constant, which is exactly the
  input a user would report. A copied assignment value on its own is now a warning
  (`fix-expression`); copying a whole statement stays an error. Tests first.
- **A real catch.** t10's first draft repeated a line that the fix adds to a docstring. The
  lint flagged it, and the text now says "abbreviated" addresses.
- **Noise from old netaddr source.** Python 3.12 prints SyntaxWarnings (invalid escapes in
  docstrings) when it compiles that code. The lint's parser now suppresses them, with a test.
  d04's stored reproduction output still contains one, because Python prints it when a fresh
  checkout first compiles `nmap.py`. It is not part of the issue text.
- **ruff 0.17 formats Python blocks inside Markdown.** `ruff format --check .` wanted to
  rewrite two issue texts and the review sheet, whose quotes of the hidden tests must stay
  verbatim. `eval/tasks` is now excluded from ruff. CI runs only `ruff check`, so this would
  have surfaced later, as a frozen file silently changed by a local `ruff format .`.
- **The review sheet asked Tomer to review the dev tasks,** although the plan makes that
  optional. Fixed, test first. The first version of the test failed for the wrong reason (a
  task's id must match its split) and was reworked to fail at the intended assertion.

### Tomer's review (verbatim)
His approval arrived as pasted text:
```text
Approved on all counts:

1. I approve all 9 issue texts as presented.
2. Mark specified: true for all 9 test tasks.
3. Approved on the 4 acknowledged warnings (t06, t09, d02). The threats section in eval/PROTOCOL.md noting that these are slightly easier tasks is the right way to document it.
4. Concur on keeping t02 and t07 naming as-is at the package level to avoid pointing directly to strategy modules. Good decisions on excluding eval/tasks from ruff formatting and making dev task reviews optional.

Please proceed with:
1. Recording the reviews and writing eval/PROTOCOL.md v1.
2. Freezing the task set (writing the manifest and verifying the manifest hash tamper test).
3. Committing the changes and creating the local annotated tasks-v1 tag.
```
Pasted text may come from somewhere else, so Claude asked him to confirm it before recording a
sign-off in his name. In the same round Claude asked for three values the plan fixes in
PROTOCOL v1 without naming them. His answers:
- **Approval:** "Yes, it's mine: proceed (Recommended)".
- **Max turns:** "50 (Recommended)".
- **Effort:** "medium (Recommended)".
- **Prompt:** "Instruction + issue (Recommended)". This is the prompt that states the rules the
  grader and the audit enforce (section 4 of PROTOCOL.md).

### What Claude did after the review
1. Recorded the sign-off for t02–t10 (`record-review`: Tomer Shulman, 2026-10-10,
   `specified: true`) and regenerated `REVIEW.md`.
2. **Checked the facts PROTOCOL v1 relies on** in the Claude Code docs: the effort levels and
   defaults, the effort precedence, `--max-turns`, and pinning a model by its full ID. They are
   in `verified-facts.md`.
3. **Checked byte-exactness before freezing.** For all 99 files the manifest covers, git's
   filtered hash (after `.gitattributes`) equals the raw hash. A fresh checkout therefore
   reproduces every hashed byte. The only file with CR bytes is d02's `-text` test patch, as
   intended.
4. **Froze the task set:** `freeze` passed every precondition and wrote
   `eval/tasks/MANIFEST.sha256`: 99 files, SHA-256
   `c65a4281992505589eed23449824ca103c23004c91465d735dad69e49785d36c`, also checked with
   `Get-FileHash`.
5. **Tamper demo.** Flipping one byte of t02's `issue.md` (`v` to `V`) made
   `tests/test_frozen_tasks.py` fail with `changed: eval/tasks/netaddr-t02/issue.md`. After a
   byte-exact restore, the hash matched again and the test passed.
6. Wrote `eval/PROTOCOL.md` v1 (plan section 4, with Tomer's three values), ADR-009 and ADR-010,
   and updated both READMEs. While proofreading, Claude made one rule explicit that the plan
   only implied: the kit's skills and subagents may not set their own `model` or `effort`.
   Otherwise part of the kit arm's work could run on a different model, and the arms would
   differ by more than the kit.

### What went wrong after the review, and how it was caught
- **An unbalanced run order.** The plan's "randomized with a fixed seed" first drew the arm order
  independently for each task, and the kit came first in 7 of the 9 tasks. Order can matter,
  because the second run of a pair may meet a usage limit or a warmer prompt cache. Before
  anything was fixed, the draw was changed to a counterbalanced one: each arm goes first in 4 or
  5 tasks, and the seeded generator decides which (PROTOCOL section 6). The first draw is
  recorded here so the switch is visible.

### Results
- **Issue texts:** 13 written. The lint reports no errors and no unacknowledged warnings, and
  every reproduction's output differs between the base and the real fix.
- **Freeze:** 99 files. The SHA-256 of `eval/tasks/MANIFEST.sha256` is
  `c65a4281992505589eed23449824ca103c23004c91465d735dad69e49785d36c`. A one-byte edit fails the
  manifest test, and a byte-exact restore passes it again.
- **Unit suite:** 124 tests pass, the manifest test included, with nothing skipped. ruff check
  and the format check are clean.
- **Tag:** `tasks-v1`, an annotated tag on the Block 3 commit, with the manifest hash in its
  message. It is local only; nothing is pushed.

### Decisions
- **ADR-009:** issue texts, verified reproductions and the leak check.
- **ADR-010:** pre-registration, the manifest, the `tasks-v1` tag and the amendment rule.
- **Approved by Tomer:**
  - all 9 test-task issue texts, each `specified: true`;
  - the 4 acknowledged warnings;
  - t02 and t07 keep naming only the package-level functions;
  - `eval/tasks` is excluded from ruff;
  - reviewing dev tasks is optional.
- **Run parameters chosen by Tomer:** `--max-turns 50`, effort `medium`, and the
  "instruction + issue" prompt.

### Next
- **Block 4, the isolation smoke test,** finishes Phase 1. It needs its own plan, and per
  `CLAUDE.md` no agent run starts without Tomer's explicit OK.
- **PROTOCOL amendment v2,** before the first test-task run: the Claude Code version, the model,
  the command line and the kit's tag.
- **Publishing** the repository to GitHub waits for Tomer's OK.

---

## 2026-10-10 · Phase 1, Block 4: isolation smoke test

### Prompt (Tomer, verbatim)
```text
Confirmed on the three additions: the counterbalanced run order, the kit model/effort pinning constraint, and the run procedure details are all approved.

Let's complete Phase 1 with Block 4 (the isolation smoke test). Please present your plan for the smoke test first before making any agent calls. Keep the repo strictly local (no pushing to remote).
```
The three Block 3 additions are therefore approved decisions (PROTOCOL v1, sections 3 and 6).
The plan was approved as written and copied to
[plans/04-isolation-smoke-test.md](plans/04-isolation-smoke-test.md). Approving it was also the
explicit OK for at most 7 Haiku sessions.

Planning was interrupted once, when Tomer hit his usage limit. His message after the reset:
```text
I hit my usage limit while you were working, but it has reset now. Please continue from where you left off.
```

### What Claude did
1. **Checked the facts first** (docs and this laptop): restricted mode, the hook payloads, the
   init event, the environment variables, the Windows shells, the subagent model and the effort
   settings. The findings are in `verified-facts.md`. The most important one: the shell the
   desktop app starts carries about 30 Claude variables. A runner must therefore build Claude
   Code's environment from an allowlist.
2. **Wrote code, tests first:**
   - `agentenv.py`: the allowlist, the recipe variables, PATH, `.venv-agent`;
   - `agent_guard/sitecustomize.py`: the agent's network guard;
   - `hook_log.py`: the logging hook;
   - `claude_cli.py`: settings, command lines, `run_claude`, a stream-json parser;
   - `smoke.py`: workspace and canaries, probes, deterministic verdicts, the variant decision,
     sanitized reports, and judging any run again from its saved logs;
   - the `agent-env` and `smoke` CLI commands;
   - the hello plugin `eval/smoke/rp-hello` (a skill, two hooks and a stdlib MCP server);
   - `testrun.run_with_timeout` gained optional stdin and stderr files, backward compatible.
3. **Built `.venv-agent`** from pip's cache: Python 3.12.10, pytest 7.4.4, no pip, guard on.
4. **Ran the free checks:** the preflight (version, login with the allowlisted environment,
   `claude plugin validate --strict`) and a dry run. Neither makes a model call.
5. **Ran 7 Haiku sessions,** the most the plan allowed. 5 are in the report and 2 were set aside;
   results are in [research/harness-smoke.md](research/harness-smoke.md) and
   `eval/smoke/results/`.
6. **Filled in ADR-005, accepted ADR-001** with an amendment, and added the facts and the eval
   README section.

### What went wrong, and how it was caught
- **The first recipe session denied every `python -c "…"`.** The agent couldn't have run a
  reproduction inline. Caught by the python check. The denial reason didn't name a cause, so one
  diagnostic session (r1 without `blockReadsOutsideWorkingDirectories`, plus three inline forms)
  isolated it to that setting. It is now off; the read fence holds without it. Cost: 1 session.
- **The first kit session couldn't call the kit's MCP tool.** dontAsk mode denies MCP tools that
  have no allow rule. The same session showed that an exec-form hook doesn't expand
  `${REPOPILOT_PYTHON}`. Fixes: allow rules for `Skill` and the kit's server, in both arms; hooks
  in shell form. Cost: 1 session.
- **The first verdicts misread the baseline.**
  - Claude Code's built-in plugins counted as a leak.
  - Two channels had no check: auto memory and cross-session messaging.

  The checks were refined with tests first. The baseline was then judged again from its saved
  logs instead of being rerun, which cost no session.
- **A test file written through a shell heredoc lost its backslashes,** so `"C:\r\…"` became a
  carriage return. ruff (W605) and the failing test caught it.
- **One new test passed for the wrong reason at first.** The plugin-leak test passed because
  built-in plugins were counted too. It passes for the right reason after the fix.
- **`claude plugin validate --strict` failed on a missing author.** The free preflight caught it
  before any session ran.
- **One check stayed unconfirmed.** k2 (`--setting-sources` plus the kit) ran before the
  allow-rule fix, so that variant's kit route is unconfirmed. It wasn't rerun: all 7 sessions
  were used, and `--restricted` passes everything anyway.

### Results
- **Isolation:** the recipe closes every leak in all four recipe sessions (r1, r2, k1, k2),
  including the 8 leaks the baseline reproduced:
  - the `CLAUDE.md` files;
  - the canary word and the user's name in the answer;
  - effort;
  - cross-session messaging;
  - the PowerShell tool;
  - the saved transcript;
  - auto memory.
- **The kit stand-in:** the plugin, its skill, its `SessionStart` context hook and its
  `PreToolUse` guard all work under `--restricted`, and so does the MCP server passed with
  `--mcp-config`.
- **Not reproducible on this laptop:** claude.ai connectors, extra plugins, and the read, write,
  pip and network leaks. The reasons are in the research note: for example, plain `-p` starts in
  default mode here, which denies them anyway.
- **Cost:** 7 sessions of 11–17 turns. Claude Code's own estimate is about $1.32 in total, but
  it logs `unrecognized_model` for `claude-haiku-5-5`, so the estimate may be off.
- **Unit suite:** all tests pass, ruff is clean, and the results contain no machine paths.

### Decisions
- **ADR-005:** the exact command line, with `--restricted`. Variables, settings and tools are as
  recorded there.
- **ADR-001:** accepted, with the Block 4 amendment.
- **D2, the portable launcher:**
  - hooks use the shell form `"$REPOPILOT_PYTHON" "${CLAUDE_PLUGIN_ROOT}/…"`;
  - in the eval, the kit's MCP server goes through `--mcp-config` with an absolute command;
  - the plugin's own `.mcp.json` route stays a Phase 2 question for the kit as a product.
- **Before amendment v2:** check that the chosen model ID is one the pinned Claude Code
  recognizes.

### Next
- **Tomer's rerun from a plain terminal** (5 Haiku sessions, his call):
  `.venv\Scripts\python.exe -m repopilot_eval smoke --allow-agent-runs --budget 1.5`. The
  isolation verdicts must match; the baseline may differ, and any difference is a finding.
- **A leftover transcript.** Session b left its transcript in `~/.claude/projects` (the entry
  ending `-b-ws`), as any normal session does. Tomer can delete it.
- **The Phase 2 plan,** in plan mode. The repository stays local until Tomer says otherwise.

### Tomer's rerun from a standalone terminal
Tomer reran the smoke test outside the desktop app (run `20261010-194746-a6dd4c`). Claude
checked his report against the saved results rather than taking it on trust:
- **Both variants pass every check.** That includes k2, so `--setting-sources` is confirmed for
  the kit arm as well.
- **One more leak reproduced.** From a plain terminal the baseline loaded 5 claude.ai connectors
  (49 MCP tools); inside the app none loaded. The recipe closed them in every recipe session.
  This was the effect of running inside the app that the rerun was meant to catch.
- **The research note, ADR-005 and the verified facts were updated.** The rerun's results are
  committed.

---

## 2026-10-10 · Phase 2: building the kit

### Prompt (Tomer, verbatim)
It arrived as pasted text:
```text
The standalone terminal rerun finished and matches your findings completely:
- Baseline (b) showed all leaks as expected.
- All 4 recipe sessions (r1, r2, k1, k2) closed every leak.
- edit_inside, python_inline, plugin, hooks, and mcp_flag_route all report OK.
- Both variants (restricted and setting-sources) pass.
Results written to: eval/smoke/results/20261010-194746-a6dd4c.json and .md.

Phase 1 is 100% complete and fully verified. 
Please switch to plan mode and present the detailed plan for Phase 2 (Kit construction: MCP code search server, prompts, and skills).
```
During planning, Tomer answered four questions:
- **MCP server:** "Standard library (Recommended)".
- **Embeddings:** "bge-small only (Recommended)". This approves the `fastembed` and
  `bge-small-en-v1.5` downloads.
- **Guard (D1):** "Claude Code hook only (Recommended)".
- **Tool loading:** "Load up front (Recommended)".

The plan was approved and copied to [plans/05-phase2-kit.md](plans/05-phase2-kit.md). Approving it
was also the OK for at most 2 Haiku sessions, for the kit smoke test.

### Step 1: the golden set (draft, waiting for Tomer's review)
- **The checker** (`src/repopilot_eval/rag.py`, CLI `golden-check`), tests first. It validates
  each target against the mirror:
  - the path exists, the lines are in range, and the symbol or heading lies within them;
  - a commit target is an ancestor of the golden commit and is not a test-task fix;
  - `git blame` flags lines that a test-task fix last changed;
  - every question goes through the Block 3 leak lint against all 10 test tasks.

  It writes the review sheet `eval/rag/REVIEW.md`.
- **The draft:** `eval/rag/golden-v1.yaml`, 25 questions about netaddr at `d340feab54`: 10 code,
  4 tests, 5 docs, 4 history, 2 conventions. It now checks clean.
- **What the checker caught:**
  - **Changelog lines written by test-task fixes.** g19 first asked about the 1.0.0 changelog,
    whose lines were written by the fixes of t01, t02 and t03. It now asks about 0.10.0.
  - **An unquoted comma in a YAML flow mapping** cut g16's symbol to "Unions". The rest became
    a stray key that nothing read, and the check still passed because "Unions" is in the
    heading. The loader now rejects unknown target keys, test first, and the value is quoted.
- **For Tomer's decision:** one of g22's targets, `9062109` (removing `is_private`), is t03's
  base commit. It isn't a fix and has nothing to do with t03's bug, so the checker doesn't flag
  it.

Tomer's review (verbatim; pasted text, confirmed as his):
```text
1. Approved: The 25-question golden set in eval/rag/golden-v1.yaml is approved.
2. Regarding g22: To maintain absolute experimental purity and avoid any overlap with test-task base commits, please drop commit 9062109 and keep only the 2023 deprecation commit as the target.

Please freeze the golden set with its hash pinned in tests, commit, and proceed to Step 2 (indexers, BM25, dense retrieval, and the retrieval eval harness).
```
- **g22** now targets only the 2023 deprecation commit, `6790fa7`.
- **His rule is enforced, not just applied once.** `golden-check` now rejects a test task's base
  commit as well as its fix, tested first.
- **Frozen:** `golden-v1` has SHA-256
  `f89d833de574880242fb20701f5fb1ce09f2abf64fedb8165966c9c91b64638a`, pinned in
  `tests/test_frozen_golden.py`. It was frozen before any retriever ran on it.
- **Decisions:** ADR-011 (the kit's architecture) and ADR-012 (the golden set's rules and
  freeze).

### Step 2: indexers, BM25 and the retrieval eval
**The selection rule, fixed before the first run on the golden set:**
- **The candidates, with parameters from the plan, not tuned on the set:**
  - `bm25`: k1 = 1.2, b = 0.75, the code-aware tokenizer with its light stem;
  - `dense`: bge-small, cosine similarity;
  - `hybrid`: RRF, k = 60, 50 candidates per ranker;
  - `hybrid-mmr`: hybrid followed by MMR, λ = 0.7.
- **The winner:** the highest recall@5; on a tie, the higher MRR@10.
- **The bar for embeddings:** a mode that needs them must beat `bm25` by at least 2 questions
  (8 points of recall@5) to justify the dependency. Otherwise `bm25` stays the default.
- **What may change after seeing results:** bug fixes, documented here. Tuning a parameter to the
  set is not allowed.

**Built, tests first,** in `src/repopilot/`, the package the MCP server will use:
- **Indexers:**
  - AST chunks per function, method and class, with decorators included;
  - `<module>` chunks for runs of top-level statements;
  - line windows for a file that won't parse;
  - `.rst` and `.md` sections, Makefile targets and config tables;
  - one chunk per commit reachable from HEAD: subject, body, date and up to 30 paths, with no
    authors.

  Files over 256 KB and binary files are skipped.
- **Search:** the code-aware tokenizer, Okapi BM25, RRF, MMR, a per-file cap, and a
  `SearchEngine` with the four modes.
- **The harness:** `rag-eval` indexes an isolated checkout at the golden commit and scores each
  mode. It reports recall@5 and MRR@10, overall and per category, plus each question's
  first-hit rank.
- **What went wrong:** one of my own test expectations. The calc fixture has a README and a
  CHANGELOG, so the index round trip must include `doc` chunks. I caught it by re-reading the
  fixture before the first test run.

**BM25 on golden-v1** ([results](../eval/rag/results/bm25.md)):
- **Scores:** recall@5 0.80, MRR@10 0.555.
- **The index:** 427 code, 238 test, 223 doc, 60 config and 811 commit chunks.
- **The misses:**
  - g06: the question's words aren't the code's;
  - g19: it hinges on a version number;
  - g21: a commit with a long file list.

  None is a bug, and nothing was tuned.

### Step 3: dense retrieval and the chosen configuration
- **Installed:** `fastembed` 0.8.1, uploaded 2026-09-22, the newest release at least two weeks
  old.
- **The two-week rule:** pip 25.0.1 can't filter by upload date, so I did a dry-run resolve,
  then checked each resolved version's upload date on PyPI.
- **Held back:** six dependencies were newer than 2026-09-26: mmh3, onnxruntime, tokenizers,
  charset-normalizer, filelock and hf-xet.
  - Each is pinned to its newest earlier stable release in
    `requirements/dense-constraints.txt`.
  - With that file, all 27 packages predate the cutoff.
- **An optional extra:** `fastembed` is the `dense` extra. BM25 needs only the standard library.
- **What went wrong:** I first wrote the constraints file into `eval/envs/`, which holds the
  grader's pinned environment. I moved it to `requirements/` before anything used it.

**Decided before the first dense run:**
- **The query instruction.**
  - fastembed 0.8.1 embeds a bge-small query exactly like a passage.
  - My docstring said it added the model's query instruction. Checking fastembed's source before
    the run caught that.
  - The model card recommends the instruction for short queries against longer passages, which
    is what the golden questions are. So queries get "Represent this sentence for searching
    relevant passages: ", and passages get none.
  - The choice comes from the card, not from results: dense runs once, with the instruction.
- **The vectors** are computed once and cached with the index, keyed by model. Before this
  change, each mode would have re-embedded every chunk.
- **A bug in `hybrid-mmr`, fixed before its first run.**
  - **The bug:** MMR weighs relevance against cosine similarity, but the engine passed it raw
    RRF scores, which are at most 2/61 ≈ 0.033. Similarity lives on a 0-to-1 scale.
  - **Its effect:** with λ = 0.7, the redundancy term would have swamped relevance. After the
    first pick, MMR would have chosen whatever was least like it.
  - **The fix:** RRF scores are divided by their maximum, rankers / (k + 1), so both terms lie
    in [0, 1]. It's a fixed rescaling, not a tuned value.
  - **The test:** I ran it against the unscaled version first. That version put a weak
    candidate second.
- **Batch size 32 for passages.**
  - **Why:** the first run used fastembed's default of 256 sequences of up to 512 tokens. It held
    4.6 GB on a 16 GB laptop that had 1.4 GB free.
  - **No result was seen:** I stopped that run while it was still embedding, before it wrote
    anything.
  - **With 32,** the peak is about 1.2 GB.
  - **The vectors shouldn't change** beyond float rounding: bge pools the CLS token and padding
    is masked. I first thought the "quantized" model scaled activations per batch, but a check
    of its graph found no quantization operators.
  - **Still,** the evaluated run uses the batch size the kit ships with.
- **Hugging Face's caches and token lookup** stay inside `.work/` (`HF_HOME`), with telemetry
  off. The first run had written its xet cache there, not to the user profile.

**The run** ([report](../eval/rag/results/bm25-dense-hybrid-hybrid-mmr.md)):
- **The model:** `Qdrant/bge-small-en-v1.5-onnx-Q` at revision `aa8f8b06`.
- **Embedding:** 1,759 chunks in 691 s, about 2.5 per second, at up to 1.25 GB. The plan had
  guessed 10 to 60 s, an order of magnitude short.

| Mode | recall@5 | MRR@10 |
|---|---|---|
| bm25 | 0.80 (20) | 0.555 |
| dense | 0.80 (20) | 0.639 |
| hybrid | 0.84 (21) | 0.623 |
| hybrid-mmr | 0.84 (21) | 0.587 |

**The rule, applied:**
- **The winner:** `hybrid`. It ties `hybrid-mmr` on recall@5 and has the higher MRR.
- **The bar:** `hybrid` beats `bm25` by one question, and the bar was two. So **`bm25` stays the
  default** (ADR-013).
- **Dense on its own:** it ranked first hits higher. In the top 5 it gained g04, g11 and g21
  and lost g03, g09 and g25.
- **g09:** `bm25` ranks it first, but `hybrid` loses it from the top 10. RRF rewards chunks that
  both rankers place moderately, over a chunk that only one ranks first. That's the method, not a
  bug, and nothing was tuned.
- **Dense retrieval stays an opt-in.** The eval's kit arm uses BM25: no model, no `fastembed`, and
  an index built in seconds.

Committed as `ef198bd`.

### Step 4: the repo-knowledge server and its tools
**Checked first, in the docs:**
- **MCP has a new revision, 2026-07-28,** with no `initialize` handshake: the version travels in
  every request.
- **A legacy server still works with a dual-era client.** The client probes with
  `server/discover` and falls back to `initialize` on a "method not found" error.
- **Claude Code's limits:** it truncates descriptions and instructions at 2,048 characters, and
  waits for an `alwaysLoad` server for 5 s at most.

All of it is in `verified-facts.md`, and it shaped ADR-014.

**Built, tests first,** in `src/repopilot/`:
- **`mcp_server.py`:** the protocol. It covers:
  - the handshake, negotiating the revisions from 2024-11-05 to 2025-11-25;
  - `tools/list`, with every tool marked `alwaysLoad`, `readOnlyHint` and `openWorldHint: false`;
  - `tools/call` (a tool's failure goes in the result, with `isError`) and `ping`;
  - JSON-RPC errors, and an optional JSON-lines log of requests.
- **`tools.py`:** the texts Claude reads (server instructions and tool descriptions), argument
  checks, and the rendering of search hits.
- **`symbols.py` (`find_symbol`), `related.py` (`related_tests`) and `conventions.py`
  (`get_conventions`):** these read the working tree at call time.
- **`cli.py`:** `python -m repopilot index | search | serve`.

**On a real base** (dev task d01, `54fd603b24`):
- **The index:** 1,461 chunks in 1.2 s.
- **The server:**
  - it answers `initialize` 0.3 s after starting;
  - the first search takes 0.8 s, or 0.4 s with a prebuilt index, and later ones about 10 ms;
  - each tool answers in 0.1 to 0.4 s, with outputs under 5 KB.
- **The stdio integration test** runs `serve` as a subprocess on a calc clone and calls every
  tool. It checks that every `path:line` and commit citation resolves. It also runs the
  `related_tests` command for real: 3 tests plus the module's doctest pass.

**What went wrong, and how it was caught:**
- **Two bugs found by re-reading before the first test run:**
  - a no-op set expression in `references()`;
  - a stray line in `_is_test_class` that used an undefined name.
- **Noisy references on real code.** `find_symbol("IPNetwork.prefixlen")` listed 46 references,
  most of them local variables called `prefixlen`. A class member now matches attribute uses
  only, which gives 30 references. Fixed test first.
- **Makefile summaries showed `@echo` lines.** They now show the commands and the target's
  prerequisites. On netaddr, that surfaces that `make test` also runs the tutorials' doctests.
- **A dead end.** `related_tests` for a symbol with no tests now says where the symbol is
  defined, and points to its module's tests.
- **Symlinks can't be made on this laptop** (no Developer Mode), so the symlink test skips here.
  The containment logic is tested through `inside()` instead.

**Decisions:** ADR-014: the protocol era, the handshake before the index, live tools,
confinement.

Committed as `931756d`.

### Step 5: the plugin, the kit lint and the kit smoke test
**Checked first, in the docs** (all in `verified-facts.md`):
- skill frontmatter, and the 1,536-character skill listing;
- subagent `tools` patterns such as `mcp__<server>`;
- plugin agents ignore `hooks`, `mcpServers` and `permissionMode`;
- the hook `timeout` field;
- `SessionStart` stdout becomes context;
- the `PreToolUse` input.

**Built, tests first:**
- **`plugin/`:**
  - the manifest;
  - the `fix-issue`, `onboard` and `review` skills;
  - the read-only `reviewer` agent;
  - the `SessionStart` context hook and the commit guard;
  - the product route's `.mcp.json`.

  It passes `claude plugin validate --strict`.
- **`related.py`** now returns structured results, which the tool and the guard share.
- **The kit lint** (`kit-lint`): 19 kit texts against the 10 test tasks, 0 problems.
  - **A positive control.** I planted dev task d01's fix subject and SHA in two kit texts, and
    both were flagged as errors.
  - **No test-task material was used.**
- **`serve` without `--root`** now finds the repository's top level, as the product route needs.
- **`kit-smoke`:**
  - `--dry-run` prepares a whole run without starting Claude.
  - I used it to try the server, the guard and the session context against the exact setup
    before spending a session.

**The kit smoke test** ([results](../eval/kitsmoke/results/20261010-232255-e7e636.md)):
- **The run:** one Haiku session of the two approved: 16 s, 6 turns.
- **Every required check passed:**
  - the plugin, its skills and the reviewer loaded;
  - the server connected, and the session context arrived;
  - all four tools were called with no ToolSearch first, so `alwaysLoad` works;
  - each tool answered;
  - the guard blocked the planted key without repeating it.
- **The handshake:** Claude Code 2.1.283 opened the server with the 2025-11-25 handshake, and
  sent no `server/discover`.

**What went wrong, and how it was caught:**
- **The guard's interpreter, caught while designing.** The first guard design would have run
  the project's tests with the hook's own interpreter: the project's `.venv`, which has no
  pytest-cov. netaddr's `pytest.ini` passes `--cov` options, so every commit would have been
  blocked. Checking the agent environment's pins caught it. The guard now runs the tests with
  the `python` on `PATH`.
- **`git add -A && git commit` in one command.** The hook runs before `git add`, so scanning
  only staged changes would miss the new files. When a command adds first, the guard scans
  unstaged and untracked files too. Tested first.
- **The smoke run's index, caught while writing the harness.** The kit's index includes staged
  files, so indexing after the key was planted would have put the key in the search index. The
  index is built first.
- **A missing key in the report.** A results test caught `render_report` failing on a partial
  report.

**Decisions:** ADR-015: the plugin, and the commit guard's rules.

**For Phase 3:**
- **PROTOCOL amendment v2** must record the kit arm's setup:
  - the index, built outside the workspace in about 1 s;
  - `--plugin-dir plugin`;
  - `--mcp-config`, with `alwaysLoad` on the server.
- **The model ID.** `claude-haiku-5-5` still logs `unrecognized_model` in 2.1.283, so this
  run's cost figure ($0.29) may be mispriced.
- **The product route** (the plugin's own `.mcp.json`) hasn't been exercised in a session.

### Phase 2 wrap-up
- **Commits:** steps 2 and 3 in `ef198bd`, step 4 in `931756d`, and step 5 with this entry.
  There is no remote.
- **The kit:**
  - the BM25 `repo-knowledge` server with four tools;
  - the plugin, with three skills, the reviewer and two hooks.
- **Checks:** all of it is tested, kit-linted, validated and smoke-tested.
- **Decisions:** ADR-013 (BM25), ADR-014 (the server) and ADR-015 (the plugin).

---

## 2026-10-10 · Phase 3: the eval runner and the dev pilot

### Prompt (Tomer, verbatim)
It arrived as pasted text, and Tomer confirmed it as his:
```text
Confirmed. I approve keeping BM25 as the retrieval default based on ADR-013, the pre-registered decision rules, and the operational trade-offs on CPU indexing time.

Please switch to plan mode and present the detailed plan for Phase 3:
1. Building the evaluation runner harness (comparing vanilla vs. kit arms).
2. The dev pilot dry-run on tasks d01–d04.
3. Drafting PROTOCOL amendment v2 (recording kit setup, MCP config, and resolving the unrecognized model ID for accurate cost tracking).
```
- **ADR-013 is approved:** BM25 stays the retrieval default.

**During planning:**
- **Checks before planning:**
  - **The cost estimate is unpriced.** Claude Code 2.1.283 doesn't recognize
    `claude-haiku-5-5`: stderr logs `unrecognized_model`, and `modelUsage` reports
    `costBasis: "unknown"`. Its $0.29 estimate for the kit smoke run compares with about $0.008 at
    list prices.
  - **What later releases change.** Haiku 5.5 support arrived in 2.1.293. stdio MCP servers
    negotiate the 2026-07-28 protocol from 2.1.292. Two isolation gaps were fixed in 2.1.290 and
    2.1.295.
- **Tomer asked, verbatim:** "and if we will use Local LLM?"
- **My answer:** I advised against it. Anthropic doesn't support non-Claude models behind Claude
  Code. This laptop has no GPU. And a small model resolving almost nothing in either arm would
  show no difference between them.
- **Tomer's decisions** (verbatim; pasted text, confirmed as his):
  ```text
  Regarding Local LLM: Keep it out of scope for the current benchmark run. We will stick with the cloud API model (Haiku / Sonnet) to preserve reasoning capability, avoid CPU inference bottlenecks, and keep the focus purely on the Kit vs. Vanilla delta. 

  Regarding the findings:
  1. Lock down updates using DISABLE_UPDATES to prevent drift and avoid breaking the MCP handshake on newer Claude Code releases.
  2. Compute model costs directly from the exact token counts rather than relying on Claude Code's unpriced client estimate.
  3. Keep the current Claude Code 2.1.283 environment pinned.

  Please proceed with finalizing the Phase 3 plan in plan mode.
  ```
- **Pilot model:** Tomer answered "Haiku first, Sonnet if needed (Recommended)":
  - 8 runs on `claude-haiku-5-5`;
  - 8 runs on `claude-sonnet-5-5` only if Haiku shows no headroom, and only with his OK then.

**The plan** was approved and copied to
[plans/06-phase3-eval-runner.md](plans/06-phase3-eval-runner.md).
- **It approves:** 8 Haiku runs on the dev tasks, plus at most 2 infrastructure reruns.
- **It doesn't approve:** test-task runs, Sonnet runs, or the user-settings change.

### Step 0: pinning the environment (2026-10-11)
- **The recipe environment** sets `DISABLE_UPDATES=1` in both arms. Tested first.
- **Tomer's user settings.** He answered "Yes, add it (Recommended)", so his user settings now
  carry `"env": {"DISABLE_UPDATES": "1"}`. Nothing else in the file changed.
  - `claude doctor`, run with an allowlisted environment, reports
    `Auto-updates: disabled (set by env: DISABLE_UPDATES)`.
  - The last update was to 2.1.283, on 2026-09-28.
- **Records:** the Phase 3 section of `verified-facts.md`, and ADR-016.

### Step 1: the eval runner
**Built, tests first,** in `src/repopilot_eval/`:
- **`runner.py`:**
  - prepares a run: a fresh checkout, the recipe environment and settings, and, for the kit arm
    only, the prebuilt index, the plugin and the MCP config;
  - holds the version gate;
  - after the session: records the patch, grades it once with the frozen grader, audits the
    run, computes the metrics, and saves the results sanitized.
- **`metrics.py`:** tokens and cost per request (ADR-016, ADR-017), the first edit, the end
  state, and kit usage.
- **`audit.py`:** the ADR-001 audit, with checks for the two 2.1.283 gaps.
- **`runset.py`:** the manifest and order draw, resuming, and the one rerun for an
  infrastructure error. The draw reproduces PROTOCOL v1's test order, call for call.
- **`report.py`:** the PROTOCOL section 8 report, built from the saved files.
- **The CLI:** `eval-run` and `eval-report`. They refuse test tasks until amendment v2, refuse
  uncommitted kit changes, and refuse a kit that changed during a run set.
- **Shared with the smoke harnesses:** `kitarm.py` (the kit arm's setup) and
  `agentenv.recipe_environment`.
- **The end-to-end test:** a scripted stand-in for `claude` (`tests/fake_claude.py`) runs both
  arms on the calc fixture. It checks the real grading, the audit, the metrics and the
  sanitized results, with no agent run.

**Checked against real data:**
- The audit on Block 4's saved sessions:
  - the denied reads outside the workspace come out as blocked attempts;
  - the deliberate socket probe comes out as a network violation.
- The metrics on the kit smoke transcript.

**What went wrong, and how it was caught:**
- **Output tokens from stream-json were undercounted.**
  - Running the new metrics on the real kit smoke transcript gave 19 output tokens. The result
    event says 1,658.
  - The cause: `assistant` events carry each message's starting usage.
  - The fix: eval runs pass `--include-partial-messages`, and each request takes its final
    output count from its last `message_delta` (ADR-017). Subagents stay inexact, and are
    counted as such.
- **A name collision.** `smoke.py` defined its own `recipe_environment`, which shadowed the new
  shared one. ruff's F811 caught it; no test covered that function, so I added one.
- **My own test expectation was wrong.** A 1,000,000-token prompt is over Haiku's 100K tier, so
  it's priced at $0.50, not $0.10. The code was right.
- **The fake would have rewritten line endings.** `write_text` in the stand-in would have turned
  LF into CRLF and changed every line. Caught by re-reading it before the first run; it writes
  bytes now.
- **One unexplained slow run.**
  - The first runner test run took 27 minutes. A rerun took 21 s, and each step timed alone
    took seconds.
  - Nothing in the code explains it. I'm watching the suite's durations.

**Decisions:** ADR-017: partial messages, and the definitions of the requests, the first edit,
the end states and the audit.

### Step 2: the dev pilot
**Pre-declared before the first run:**
- **The run set:** `pilot-haiku`, tasks `netaddr-d01` to `netaddr-d04`, model
  `claude-haiku-5-5`.
- **Everything else:**
  - PROTOCOL v1's fixed parameters: 15 minutes, `--max-turns 50`, effort `medium`;
  - Claude Code 2.1.283;
  - the runner's command line (ADR-016, ADR-017).
- **The arm order:** seed 20261011, from the same draw as PROTOCOL v1, section 6.

  | Task | First | Second |
  |---|---|---|
  | netaddr-d01 | vanilla | kit |
  | netaddr-d02 | kit | vanilla |
  | netaddr-d03 | vanilla | kit |
  | netaddr-d04 | kit | vanilla |
- **The headroom rule:** if both arms resolve 0 of 4, or both resolve 4 of 4, I ask Tomer to
  approve a `claude-sonnet-5-5` run set (8 runs) before he picks the model.
- **What's approved:** the 8 runs, plus at most 2 infrastructure reruns.
- **The results are dev results.** They go to Tomer's model choice and to the harness check, and
  they're never pooled with test results.

**The dry run** (`eval-run --dry-run`, no agent run):
- **The run set:** `eval/runs/pilot-haiku/run-set.json`, with the order above and the kit's
  trees at `708fd19`.
- **The commands:** all 8 were prepared.
  - The arms differ only by `--plugin-dir` and `--mcp-config`.
  - Each has `--include-partial-messages` and no budget cap.
- **The environment** carries `DISABLE_UPDATES` and none of the desktop app's variables.
- **d01's prompt** is the section 4 template with its issue.
- **The workspace** sits at the base, with no remote and `autocrlf=false`.
- **The kit's index** is outside the workspace.

**The runs.**
- **One run first, then the other seven.** Run 1 (d01 vanilla) went alone to check the harness on
  real data. Its computed tokens matched Claude Code's own `modelUsage` totals exactly: output
  1,170, cache read 44,288, cache write 23,867.
- **All 8 runs ended normally,** in 28 to 65 s each, well inside the 15 minutes. No
  infrastructure errors, so no reruns.
- **The report:** [runs/pilot-haiku/REPORT.md](../eval/runs/pilot-haiku/REPORT.md).

| | kit | vanilla |
|---|---|---|
| Resolved | 4 of 4 | 4 of 4 |
| Median turns | 18.5 | 10 |
| Median API requests | 13 | 7 |
| Median tokens | 412K | 180K |
| Median cost (computed) | $0.0118 | $0.0058 |
| Median wall time | 51 s | 37 s |

- **The kit was used in every kit run:**
  - the `repopilot:fix-issue` skill, 4 of 4;
  - `find_symbol`, 4 of 4;
  - `related_tests`, 3 of 4;
  - `search`, 3 of 4;
  - `get_conventions`, 1 of 4.
- **In both arms,** every first edit landed in a file the real fix changes.
- **The cost of the whole pilot:** about $0.07 at list prices. Claude Code's unpriced estimates
  were around 38 times higher.
- **The headroom rule triggers:** both arms resolved 4 of 4.
- **What the overhead is.** In d04 the kit arm:
  - ran the skill and three kit tools first;
  - beyond the fix, wrote a new test and a CHANGELOG entry;
  - ran the whole suite.

  That came to 19 tool calls. The vanilla arm made 9: it grepped, read, edited, and checked the
  fix with one `python -c` line. The grader discards test changes, so on easy tasks the
  workflow's thoroughness costs turns and doesn't change the outcome.

**What went wrong, and how it was caught:**
- **Skill text was flagged as an inbound message.** The audit's review list marked it in the
  first kit run. Claude Code injects a skill's text as a synthetic user message
  (`isSynthetic: true`, starting `Base directory for this skill:`).
  - The audit now recognizes it, tested first.
  - The saved runs were audited again from their raw logs (`eval-report --reaudit`). All 8 are
    clean, and `run.json` records when the audit was redone.
- **A verified fact was wrong.** I had recorded that invoking a skill adds no message, but that
  session never invoked one. The fact is corrected.

**STOP: Tomer's decisions** (2026-10-11, his answers verbatim):
- **The headroom rule:** "No Sonnet set (Recommended)". At the ceiling, a stronger model can only
  also resolve all four, so it can't show headroom.
- **The model:** "claude-haiku-5-5 (Recommended)". The reason recorded with it: it resolved every
  dev task at the lowest cost, and it leaves the most headroom.
- **The kit:** "Tag it as is (Recommended)". The local annotated tag `kit-v1` goes on the kit the
  pilot ran.

### Step 3: PROTOCOL amendment v2 (draft)
- **Where:** PROTOCOL.md, section 10, marked DRAFT.
- **What it records:**
  - the pinned version and its limits;
  - the command lines from the dry run, the environment, settings and MCP config;
  - the kit's setup step, the cost method with its price table, and the metric definitions.
- **Blanks:** the model ID with Tomer's reason, and the `kit-v1` commit. Both are filled in
  before any test run.
- **Filled in after Tomer's decisions:**
  - **The model:** `claude-haiku-5-5`, with his reason.
  - **No Sonnet set.**
  - **The kit:** `kit-v1`, a local annotated tag at `535c3ebd06` with Tomer as tagger. Its kit
    trees equal the pilot's.
- **Status:** complete, and waiting for Tomer to approve it as final.
- **Decisions:** ADR-018.

### Phase 3 wrap-up
- **Commits:**
  - `708fd19`: the runner and the pinned environment;
  - `535c3eb`: the pilot and the v2 draft;
  - the v2 blanks, ADR-018 and this entry, with this commit.

  There is no remote.
- **Tags:** `tasks-v1` and `kit-v1`.
- **Before the test runs:**
  - Tomer approves amendment v2 as final;
  - the runner gains the test-run checks: `kit-v1`'s trees, and the model named in v2;
  - Tomer gives his OK for the 18 test runs.
- **Still to do later:** the `claude plugin eval` Q&A smoke test, and the plugin's own `.mcp.json`
  route.

---

## 2026-10-11 · The test runs

### Prompt (Tomer, verbatim)
It arrived as pasted text, and Tomer confirmed it as his:
```text
1. Approved: PROTOCOL amendment v2 is approved as final.
2. Approved: Proceed with wiring the runner's test-run verification checks (enforcing kit-v1 trees and the model pinned in amendment v2).
3. Approved: You have full sign-off to execute the 18 test runs (9 tasks x 2 arms) using claude-haiku-5-5.

Please run the test suite and report back the execution progress and final benchmark results.
```
- **Amendment v2 is final** from 2026-10-11. ADR-018 is accepted.
- **The 18 test runs are approved:** 9 tasks × 2 arms, on `claude-haiku-5-5`.

### The test-run checks (tests first)
- **`eval-run` no longer refuses every test run set.** A test run set must pass these checks
  (`repopilot_eval/protocol.py`), both when it's created and each time it resumes:
  - amendment v2 is in force: its heading isn't marked DRAFT;
  - the run set's model is the one v2 names;
  - the kit trees at HEAD and at the run set's start equal those at the `kit-v1` tag;
  - its tasks are exactly the valid test tasks, in id order;
  - its seed is PROTOCOL v1's, 20261010.

  A failing check stops the run set before it's created, so it leaves no `run-set.json`.
- **An infrastructure error now stops the queue.** It prints the `--rerun TASK ARM` command,
  because the cause (a usage limit, an outage) would probably hit the next runs too.
  Before, the loop went on to the next run.
- **Checked on the real repository:** the kit trees at `kit-v1` and at HEAD are equal: `plugin`
  `22abc7b346`, `src/repopilot` `6ead016a76`.
- **Tests:** 364 passed and 1 skipped (symlinks). Ruff is clean.

**What went wrong, and how it was caught:**
- **The full suite downloaded a model.** I ran pytest without `-m "not network"`, so the
  network-marked dense test fetched the `bge-small-en-v1.5` embedding model from Hugging Face
  into a pytest temp folder. I saw it in the warnings. It's the model already used in phase 2, and
  nothing in the repo changed, but the download wasn't approved. From now on the suite runs
  with `-m "not network"`.

### The test run set (declared before the first run)
- **The run set:** `test-haiku` ([run-set.json](../eval/runs/test-haiku/run-set.json)).
  - Tasks t02–t10, `claude-haiku-5-5`, seed 20261010.
  - Claude Code 2.1.283, and the kit trees of `kit-v1`.
  - It's committed before the first run, so its order is fixed in git ahead of any result.
- **The guard was checked on the real repository:** a dry run with `claude-sonnet-5-5` was
  refused, and it left no run set.
- **The dry run** (no agent run):
  - all 18 runs were prepared;
  - the order equals PROTOCOL v1's table (section 6, item 7), task by task;
  - the commands are the pilot's, apart from the run set's name. The arms differ only by
    `--plugin-dir` and `--mcp-config`.
- **What's approved:** the 18 runs, plus one rerun per infrastructure error (PROTOCOL section 6,
  item 6).
- **How they run:**
  - in the background, in the set's order, with nothing heavy alongside them, because wall time
    is a metric;
  - an infrastructure error stops the queue.

### The 18 test runs
- **All 18 ran in one go,** from about 10:47 to 11:02 including grading.
  - No infrastructure errors, so no reruns.
  - Every run ended normally, in 19 to 69 s of agent time, far inside the 15 minutes.
- **The report:** [runs/test-haiku/REPORT.md](../eval/runs/test-haiku/REPORT.md).
- **Checked before believing it:**
  - **The audits:** all 18 are clean, with no violations, no blocked calls and nothing to
    review.
  - **The model:** `claude-haiku-5-5` is the only model in any run. No subagent requests, no
    unpriced requests.
  - **Tokens:** the per-request sums equal Claude Code's own totals in all 18 runs, and in the 8
    pilot runs too. That's recorded in `verified-facts.md`.
  - **The session context** arrived in all 9 kit runs, and in no vanilla run.
  - **stderr** holds only the expected `unrecognized_model` notice.
  - **The saved metrics recompute from the saved transcripts** (`test_eval_results`).
  - **No profile paths** in any saved file, including inside the gzipped transcripts.

**The results (PROTOCOL section 8):**
- **H1, resolved:** kit 9 of 9, vanilla 8 of 9. **H1 holds in this sample, by one task.**
- **The paired breakdown:**
  - both arms resolved t03–t10 (8 tasks);
  - the kit alone resolved t02;
  - vanilla alone, none; neither, none.
- **H2, efficiency:**

  | Metric | kit median | vanilla median | Median difference (kit − vanilla) | Higher with the kit | On the 8 both resolved |
  |---|---|---|---|---|---|
  | Turns | 14 | 7 | +7 | 9 of 9 tasks | +6.5 |
  | API requests | 10 | 6 | +4 | 8 of 9 tasks | +4 |
  | Tokens | 295K | 164K | +127K | 8 of 9 tasks | +138K |
  | Cost (computed) | $0.0080 | $0.0042 | +$0.0031 | 9 of 9 tasks | +$0.0034 |
  | Wall time | 40.7 s | 24.9 s | +11.8 s | 9 of 9 tasks | +12.6 s |
  | Files read before the first edit | 2 | 1 | 0 | 4 of 9 tasks (1 lower, 4 equal) | 0 |

  First edit in a file the real fix changes: kit 9 of 9, vanilla 8 of 9, which is t02 again.

  **H2 isn't supported.** Kit runs cost more turns, tokens, money and time in nearly every task.
  They're better aimed only on the first-edit measure, and only by t02.
- **Kit usage:**
  - every kit run used the kit;
  - `find_symbol`, 8 of 9;
  - the `repopilot:fix-issue` skill, 7 of 9;
  - `search`, 6 of 9;
  - `related_tests`, 6 of 9;
  - `get_conventions`, 0 of 9;
  - the reviewer agent, 0 of 9.

  So "the kit wasn't used" isn't the explanation for any result.
- **Cost of the whole set:** $0.1195 at list prices (kit $0.0740, vanilla $0.0454). Claude Code's
  unpriced estimates add up to $4.02.

**What decides H1: t02.**
- **The issue** names only `netaddr.valid_ipv4()` and `netaddr.valid_ipv6()`.
- **What the vanilla run did:**
  - Its greps showed it three things:
    - both names are the strategy modules' `valid_str`, re-exported in `netaddr/__init__.py`;
    - the two `raise` lines;
    - an existing test, `test_strategy_ipv6_valid_str_exception_on_empty_string`, which
      asserts that `ipv6.valid_str('')` raises.
  - It wrapped the two names in `netaddr/__init__.py`, returning `False` for `''`. That leaves
    the strategy functions, and so that test, as they were.
  - It checked the result with the issue's reproduction and the whole suite: 322 passed.
- **The hidden tests** call `netaddr.strategy.ipv4.valid_str('')` and `ipv6.valid_str('')`
  directly. Those still raise, so 2 FAIL_TO_PASS tests fail.
- **What the kit run did:**
  - It took the skill, then ran `search` and `find_symbol` on both names.
  - It edited the two `valid_str` functions, as the upstream fix does.
  - It updated the old test that expected the exception, and ran the suite.
- **How to read it:**
  - The grade stands: the frozen grader decides, and nothing is regraded.
  - It's an instance of section 9's "narrow hidden tests" threat. Section 9 names t07 as its
    example, but t02 has the same shape.
  - Vanilla's patch is a defensible reading of the issue: the repository's own test said the
    strategy function raises. The upstream fix, and the kit run, changed that test instead.
  - With one run per arm, a one-task difference can't be told apart from sampling noise
    (section 9, "Small sample").
  - The upside: the kit's workflow did aim at the definition, not the alias.
- **The ceiling:** 17 of 18 runs resolved. Like the dev pilot, the test tasks are mostly within
  Haiku's reach without help, which leaves H1 little room.

**What went wrong, and how it was caught:**
- **A wrong claim in my first draft of this entry.** I wrote that the vanilla t02 run didn't run
  the suite. I had listed only the first 160 characters of each tool call, and the suite command
  came later in the same Bash call. Printing the tool results showed it (322 passed), and the
  entry was corrected before the commit.

### Wrap-up
- **Commits:**
  - `c94c671`: v2 final, and the test-run checks;
  - `db00fec`: the run set, before the first run;
  - the 18 runs, the report and this entry, with this commit.

  There is no remote.
- **No new ADR.** Everything ran under PROTOCOL v1 with amendment v2.
- **Open for Tomer:**
  - how to present the result: H1 holds by one task, and H2 doesn't hold;
  - whether anything follows on the kit's overhead. A kit change would mean a `kit-v2` and new
    runs; the test tasks have now been seen, so those runs would be exploratory, not a new
    confirmatory result;
  - the remaining Phase 3 items: the `claude plugin eval` Q&A smoke test, and the plugin's own
    `.mcp.json` route.

---

## 2026-10-11 · Closing Phase 3: Tomer's decisions on the results

### Prompt (Tomer, verbatim)
It arrived as pasted text, and Tomer confirmed it as his:
```text
Outstanding execution. Getting 18 clean benchmark runs in 15 minutes with complete audit hygiene is a tremendous milestone.

Here are the decisions to finalize Phase 3 and move to Phase 4:
1. Presentation: Report the raw, honest findings. H1 holds (9/9 vs 8/9) driven by t02's deep upstream fix vs vanilla's surface patch, while H2 is rejected due to the structural workflow overhead of the kit. The narrative is: the kit trades turns and tokens for architectural correctness and regression avoidance.
2. Kit iterations: Do not iterate on kit-v2 now. The confirmatory phase is locked and finished; we will document kit-v2 optimizations (reducing workflow overhead on simple tasks) under Future Work.
3. Open items: Complete the remaining two Phase 3 items (the claude plugin eval Q&A smoke test and verifying the plugin's own .mcp.json route).
4. Transition to Phase 4: Once the open items are wrapped up, please switch to plan mode for Phase 4 (final analysis, charts, write-up, and creating the private summary share page).
```

### What I flagged before acting
- **Two claims in the narrative go beyond the data:**
  - **"Regression avoidance":** none of the 18 runs failed a PASS_TO_PASS test. On t02 it's the
    reverse: vanilla's patch kept the repository's existing test passing (it asserts that
    `ipv6.valid_str('')` raises), while the kit run, like the upstream fix, rewrote that test.
  - **"Trades turns and tokens for architectural correctness"** rests on one task.
- **The open items run Claude Code, and three design questions came up:**
  - `claude plugin eval` reads its cases only from below the plugin folder. Adding them there
    would change the plugin's tree away from `kit-v1`'s.
  - The plugin's `.mcp.json` starts `${REPOPILOT_PYTHON:-python3}`. On this laptop `python3` is
    the Microsoft Store stub (`WindowsApps\python3.exe`), so without `REPOPILOT_PYTHON` the
    product route probably fails.
  - `plugin eval` defaults to 3 runs per arm per case, plus judge calls.

### Tomer's answers (verbatim)
- The paste: "Yes, it's mine: proceed (Recommended)".
- The write-up: "Stick to what the data shows (Recommended)".
  - H1 holds by one task, t02: the kit fixed the functions themselves, as upstream did, and
    vanilla wrapped their aliases.
  - H2 is rejected: the kit roughly doubles turns, tokens and cost.
  - There is no regression claim, and the one-task caveat sits next to H1.
- The open items: "Short plan first (Recommended)". Plan mode for both, with the exact number of
  agent runs for his OK. Then they run, then Phase 4 is planned.
- **The kit:** no `kit-v2` now. The confirmatory phase is finished, and cutting the workflow's
  overhead on simple tasks goes under Future Work in the write-up.

### The plan (approved by Tomer)
- **The plan:** [plans/07-phase3-open-items.md](plans/07-phase3-open-items.md). Approving it
  approved these agent runs, all on Haiku 5.5:
  - 1 session for the product route, at most 2;
  - 2 `plugin eval` sessions plus their judge calls, at most 4 sessions.

### Step 1: the plugin's own MCP route (tests first)
- **The kit smoke test gained a route.**
  - `--route plugin` drops `--mcp-config` and `--strict-mcp-config`. The server then comes from
    `plugin/.mcp.json`, and the names it expects change with it.
  - It has a new required check, `server_root`: the `search` answer must cite the workspace's
    `netaddr/` files. The server's log doesn't name its root, so a server that indexed the
    wrong repository would otherwise pass.
  - `RunOptions.strict_mcp` defaults to true, so eval runs don't change.
- **The run:** kit smoke `20261011-150016-f1ae4a`, 1 session, 19 s, with the budget cap raised to
  $2. 2.1.283's estimate for Haiku 5.5 is about 35 times too high, and it came to $0.30.
  **Every check passed:**
  - the server was `plugin:repopilot:repo-knowledge`, `connected`, from the plugin;
  - all 4 tools were up front, with no ToolSearch first;
  - the server answered with `netaddr/` paths;
  - the session context arrived, and the commit guard blocked the planted key;
  - no other MCP server loaded.
- **The condition:** `REPOPILOT_PYTHON` was set, as the kit requires.
- **Without it,** the fallback `python3` is only the Microsoft Store alias on this laptop: there's
  no Store Python and no `python3.exe`. That wasn't run as a session, because it could open the
  Store on the screen. It's recorded as a known limitation.

### Step 2: the Q&A smoke test on `claude plugin eval` (tests first)
- **The case:** `eval/qa/cases/g10-is-global`, from golden question g10 at `d340feab54`.
  - A Bash scaffold clones the local mirror into each run's empty workspace. The committed file
    is a template, with no local path.
  - Two graders are scored: the answer (`llm`, its rubric written from the source) and the
    file cited (`regex`).
  - Two are indicators (`arm: with-only`):
    - the kit's `search` was used;
    - `server-root`, a regex over the trace for the kit's `path:lines [kind]` answers on
      `netaddr/` files. It wasn't in the plan's grader list; it carries the plan's `server_root`
      check into `plugin eval`, where no other evidence shows the server's root.
- **The harness:** `repopilot_eval/qasmoke.py` and `qa-smoke`.
  - It stages a copy of `plugin/` under `.work/` with the case in its `evals/`, so `plugin/`
    keeps `kit-v1`'s tree.
  - The copy's one deviation: its `.mcp.json` and hooks name this Python, because a run can't
    receive `REPOPILOT_PYTHON`. The server also gets `--log`. A test checks that every other
    file is byte-identical.
  - It sets an allowlisted environment, with Git Bash first on PATH and updates locked.
- **Gates, all passed with no model call:**
  - the version is 2.1.283;
  - `plugin validate --strict` passes on the copy;
  - the scaffold under Git Bash checked out `d340feab54`, with no remote.
- **The run:** `20261011-152153-b5e531`, 42 s, exit 0, with the version unchanged after it
  ([results](../eval/qa/smoke/results/20261011-152153-b5e531.md)).

  | Arm | Score | Answer | File cited | Indicators |
  |---|---|---|---|---|
  | with the plugin | 1.0 | pass | pass | kit `search` used; server root `netaddr/` |
  | without | 1.0 | pass | pass | — |

  - Δ is 0: both arms answer this question.
  - The real server logged 1 `search` and 1 `find_symbol` call.
- **ADR-006's open question is answered:** `plugin eval` works on native Windows for a Q&A case
  against the real server, given the staged launcher. That's a dated status note on ADR-006;
  no new ADR.

**What went wrong, and how it was caught:**
- **A missing-file crash.** In my first draft of the result step, the server log was read before
  checking that it existed. I saw it on review before any run, and fixed it.
- **Two deviations from the plan:**
  - `server-root` was added as a grader;
  - the kit smoke's budget cap was raised to $2 for this run.

  Both are recorded above.

### Wrap-up
- **Agent runs used:** 3 sessions (1 kit smoke, 2 `plugin eval`) plus the judge calls, within
  what the plan approved. No reruns.
- **`kit-v1` is untouched:** `plugin/` and `src/repopilot/` are unchanged. The harness is
  `src/repopilot_eval/`.
- **Next:** plan mode for Phase 4.

---

## 2026-10-11 · Phase 4: the final analysis, the write-up, the share page

### Prompt (Tomer)
Phase 4's scope comes from his earlier message (verbatim in the previous section): "Once the open
items are wrapped up, please switch to plan mode for Phase 4 (final analysis, charts, write-up, and
creating the private summary share page)."

### Tomer's answers while planning (verbatim)
- **How much of the write-up I draft:** "i want the first option but make it in a word file not
  pdf".
  - The first option was "Full draft, you edit (Recommended)": I draft every section, the
    results section is generated from data, Tomer rewrites what he wants in his own voice, and
    the document says how it was produced.
  - So the deliverable is a `.docx`, not a PDF.
- **The demo:** "A runbook for your recording (Recommended)". It's a script for his own
  recording; I start no runs.

### The plan
- **Approved:** [plans/08-phase4-writeup.md](plans/08-phase4-writeup.md).
- **No agent runs and no downloads.** The Word file comes from pandoc 1.19 and a Word 365 pass
  (both installed).
- **Found while planning:** the arm-equivalence check that the initial plan listed as "never
  cut" was never built. It's Step 1 now, run from the committed transcripts.

### Step 1: the final analysis (tests first)
- **The arm-equivalence check** (`repopilot_eval/analysis.py`).
  - It reads each run's `init` event from its committed transcript, and sets aside four per-run
    fields: `cwd`, `session_id`, `uuid` and `messaging_socket_path`.
  - It diffs the kit run against the vanilla run of each task. Six fields may differ, and only
    by kit items: `agents`, `skills`, `slash_commands`, `tools`, `mcp_servers` and `plugins`.
    Every other field must be equal.
  - **Result:** 9 test pairs and 4 pilot pairs, with no unexpected difference. Every run shows
    2.1.283 and `claude-haiku-5-5`. Every kit run shows the plugin, its 3 skills, the reviewer,
    the connected server and its 4 tools.
  - A test runs the check on both committed run sets.
- **`docs/results/results.json`:** every number the write-up and the share page use. Each
  section names its sources, and a test checks that they exist. It includes:
  - the protocol's limits, read from the code that enforced them;
  - the task set;
  - the counts of records (ADRs and plans).
- **`final-report`** rebuilds `docs/results/` from committed data alone. A test compares a
  rebuild with the committed files, byte for byte.

### Step 2: charts (tests first)
- **Six SVG charts** (`repopilot_eval/charts.py`, standard library), from `results.json`:
  - the outcome grid;
  - turns, cost and wall time per task;
  - kit usage;
  - retrieval.

  Tests check the axis rule, that every shape is filled, and that a rebuild gives the same
  bytes.
- **PNGs for Word** come from headless Edge.

### Step 3: the Word write-up
- **The source:** `docs/writeup/WRITEUP.md`.
  - It's my draft from the DEVLOG, ADRs and plans.
  - Every result is a placeholder into `results.json`, with a format.
  - The tables and figures are generated.
  - Tests check that every placeholder fills, that an unknown key fails, and that no wrapped
    line turns into a numbered list.
- **The build** (`writeup`):
  - pandoc 1.19 makes the `.docx`;
  - a Word pass (`word_finish.ps1`, Word over COM) sets an A4 page, the fonts and the table
    style, fits the figures, updates the table of contents, saves the draft and exports a PDF
    to `.work`;
  - a check confirms the `.docx` holds no profile path and no placeholder.
- **The draft:** `docs/writeup/RepoPilot-writeup-draft.docx`, 12 pages. I checked its layout
  page by page in the exported PDF.

### Step 4: the share page
- **The page:** a private Artifact from the Dashboard type, "RepoPilot Eval Results".
- **Its data:** three datasets, built by `final-report` into `docs/results/share/` and uploaded
  as files:
  - the 18 test runs;
  - retrieval by mode;
  - the checks.
- **Every figure on it** is a marked dataset value or a named calculation (medians, differences,
  totals), so Sources shows where each number comes from.
- **Not rendered by me.** The type's rules forbid render checks unless asked. Its source is
  committed as `docs/results/share/index.html`, and I read it against the type's rules instead.

### Step 5 and 6: the demo runbook and the README
- **`docs/DEMO.md`:** setup and a 2–3 minute script on dev task d01. It runs in a checkout outside
  the repository, so this repository's `CLAUDE.md` can't reach the session. The planted key is
  AWS's documented example.
- **The README** says the project is complete, and summarizes the results with their caveats.

**What went wrong, and how it was caught:**
- **Edge wrote no screenshot** for relative paths: it resolves them against its own folder. The
  first chart failed loudly, and absolute paths fixed it.
- **Word over COM.**
  - Word's methods take by-reference arguments, which PowerShell passes only as `[ref]`. So
    `Documents.Open` failed.
  - The same error hit `Quit` in the cleanup, which left the hidden Word that the pass had
    started running. I stopped that process only, after checking it had no window and had
    started with the run. Tomer's open Word was never touched.
  - The pass now:
    - proves it started its own Word, and refuses otherwise;
    - passes `[ref]`;
    - stops its own process if `Quit` fails.
- **Word disconnects right after the PDF export** (`RPC_E_DISCONNECTED`). Step logging found
  where. Both files are complete by then, so a failed close is reported, not fatal.
- **pandoc 1.19's older Markdown** needs 4-space nesting. And a wrapped line that starts with a
  number and a period ("8. The difference…") becomes a numbered list. The PDF check showed both;
  the source follows the rules now, and a test guards the second.
- **Normal wasn't styled.** Addressing it by built-in id failed silently inside a `try`. The XML
  showed Normal without a font. Styles are set by name now, and a failure is logged.
- **My draft was looser than the records in four places,** caught by checking it against the
  sources before the build:
  - ADR-013's reason for BM25 (the pre-registered two-question rule, not slow embedding);
  - "each leak" in the isolation baseline (some channels never leaked);
  - how the guard's `git add -A` case was found (designed test first, not caught by a failing
    test);
  - hand-typed numbers on the share page.
- **Word stamped the wrong name into the draft.** `cp:lastModifiedBy` was the laptop's Office
  user name, not Tomer's. A metadata check before the commit caught it.
  - Changing Word's user name would change Tomer's Office settings, so `set_authors` rewrites the
    saved file's creator and last author instead.
  - The build check now fails on any other author, tested first.
- **A Word lock file was staged** (`~$…docx`). It was left by the hidden Word I had stopped after
  the first failed pass, and it holds a user name. It was unstaged and deleted, after checking
  that no open Word had the draft. `.gitignore` now excludes `~$*`.

### Wrap-up
- **No agent runs and no downloads** in phase 4.
- **No new ADR.**
- **The deliverables:**
  - the Word draft;
  - the share page (private until Tomer shares it);
  - `docs/DEMO.md`;
  - `docs/results/`.

---

## 2026-10-11 · Phase 4: revising the write-up's voice and framing

### Prompt (Tomer, verbatim)
It arrived as pasted text, and Tomer confirmed it as his:
```text
Please revise docs/writeup/WRITEUP.md and rebuild the Word document (RepoPilot-writeup.docx) to make it sound like a rigorous, human-led engineering report rather than an AI logging its own actions:

1. Voice and Authorship:
   - Remove the third-person framing ("Tomer decided...", "Tomer's prompt...", "What Claude did...").
   - Shift to first-person professional engineering voice ("I designed...", "We evaluated...", "We enforced strict pre-registration gating...").
   - Remove the prominent "How this document was made" disclaimer from the header. Move a brief methodology note to the end if needed.

2. Framing and Depth (The Trade-off):
   - Executive Summary & Results: Explicitly connect H1 and H2 as an engineering trade-off. Clarify that the kit did not just "cost more turns," but enforced a structured workflow (symbol lookup, upstream root-cause localization, and test hygiene).
   - Task t02 Case Study: Highlight that t02 demonstrates the difference between surface-level monkey-patching (vanilla wrapping exports) and architectural correctness (the kit navigating the AST to fix the core strategy module), which the hidden tests caught.
   - Retrieval (Section 5.6): Emphasize the operational CPU benchmark: BM25 indexed in 1.2s with ~10ms latency, while dense embeddings took 691s (~11.5 mins) and 1.25 GB RAM for a marginal 1-question delta.

3. Section 3 (Prompts & Iterations):
   - Refactor this section from a literal prompt log into "Human-in-the-Loop Gating & Architectural Iterations," focusing on how critical human review caught eval leakage (CLAUDE.md parent loading), enforced hard timeouts, and prevented over-claims.

4. Section 6 (Reflection):
   - Reframe from "Claude's errors" to "Empirical Failure Modes in Agentic Tooling and Evaluation" (e.g., streaming usage undercounting, synthetic test assumptions vs. production telemetry).

Once updated, run `python -m repopilot_eval writeup` (or the corresponding CLI command) to regenerate the clean Word document and verify the layout.
```

### What I flagged first
Some requested phrasings would misstate the records:
- **The CLAUDE.md leak** was found in the critical review Tomer required, but Claude Code wrote that review.
- **"Prevented over-claims":** the over-claim was Tomer's proposed wording, and Claude Code flagged it.
- **"Monkey-patching":** vanilla wrapped the exported names in `netaddr/__init__.py`. Its patch kept the repository's existing test passing.
- **"1.2 s and ~10 ms":** the run logs record BM25 index builds of 0.9–2.2 s, and no query latency.
  The 691 s and 1.25 GB for embeddings are in ADR-013.

### Tomer's answers (verbatim)
- The paste: "Yes, it's mine: proceed (Recommended)".
- The phrasings: "Strong framing, accurate facts (Recommended)".
  - First person: "I designed the protocol and directed Claude Code to build it".
  - t02 as a root-cause fix against an export wrapper, with one short caveat beside it.
  - Section 3 credits the gates Tomer set: his required review found the leak, he added the
    timeouts, and the over-claim check covered his own wording.
  - A short authorship note at the end.
- The benchmark: "Measure them now (Recommended)". The BM25 index build and the golden queries are
  timed on this laptop, with no agent runs and no downloads, and the numbers go into
  `results.json` with their source.
- The file: "RepoPilot-writeup.docx (Recommended)". Later builds refuse to overwrite it if Tomer
  has edited it.
- **No separate plan mode.** This message and these answers are the specification.

### What changed
- **The BM25 benchmark** (`rag-bench`, `rag.bm25_benchmark`).
  - It ran on this laptop, at the golden commit, over the same 1,759 chunks as the retrieval
    eval, with the median of 5 builds: 0.83 s for the index plus 0.85 s for BM25's statistics,
    so 1.6 s to a searchable engine.
  - A query takes 1.8 ms at the median and 3.6 ms at the 95th percentile, over 125 queries.
  - Saved to `eval/rag/results/bm25-benchmark.json`.
  - The requested "1.2 s and ~10 ms" were replaced by these measured numbers.
- **The embedding cost** (691 s, 1.25 GB) was measured in phase 2, but was written down only in
  prose. It's transcribed, with its provenance, into
  `eval/rag/results/dense-embedding-cost.json`.
- **`results.json` gains `retrieval.cost`:** both sources, and the ratio of 428 between the
  embedding time and BM25's whole build. Tested.
- **`WRITEUP.md` was rewritten:**
  - in the first person;
  - the executive summary frames H1 and H2 as a trade-off, and the extra turns as the cost of
    `fix-issue`'s workflow, as `SKILL.md` defines it;
  - t02 is a case study, a root-cause fix against a surface-level wrapper, with its caveat
    beside it;
  - section 3 is "Human-in-the-loop gating and architectural iterations", with six gates;
  - section 5.6 has the cost table;
  - section 6 is "Empirical failure modes in agentic tooling and evaluation";
  - the authorship note is now "About this report", at the end.
- **The document** is now `docs/writeup/RepoPilot-writeup.docx`, 12 pages, with its hash in
  `build.sha256`.
  - The build works in `.work`, and publishes only a checked document.
  - It refuses to overwrite a document edited since its build, unless `--force` is passed.
    Tested.
  - The superseded `-draft` file was removed from the repository; it stays in git history.

**What went wrong, and how it was caught:**
- **My rewrite overstated eight things.** I checked the new text against the records before the
  build:
  - "cost more in every task" (tokens were higher in 8 of 9);
  - "dense embeddings found one more" (hybrid did; dense alone tied BM25);
  - "all 9 plans approved" (plan 00 is the reviewed and replaced draft);
  - "Claude Code is required to flag" (that's no written rule);
  - "I built 14 tasks" (Claude Code built them under Tomer's direction);
  - "the structure paid off" (once, in t02);
  - a memory row that compared Python heap with process memory;
  - two ambiguous references.
- **The benchmark's test and code were written together,** without a red run first. That breaks
  the tests-first rule for this module, and is recorded here.

---

## 2026-10-11 · Phase 4: the write-up, in a reference report's style

### Prompt (Tomer, verbatim)
The message attached a colleague's report (`AI Project.pdf`, from Tomer's Downloads folder; it's
not copied into this repository). The rest arrived as pasted text, and Tomer confirmed it as his:
```text
I am attaching an example report from a colleague. Please analyze its style, flow, and formatting depth, and then revise my write-up (docs/writeup/WRITEUP.md) and rebuild the Word deliverable (RepoPilot-writeup.docx) to match that level of professional engineering rigor.

Specifically, address the following critical feedback:

1. Voice, Tone & Authorship:
   - Eliminate robotic third-person or self-referential AI phrasing. Use a confident first-person engineering voice ("I designed...", "We evaluated...").
   - Replace the stiff "About this report" disclaimer with a natural, professional closing note:
     "This report was authored by Tomer Shulman, utilizing Claude Code as an execution engine to synthesize raw telemetry, execution traces, and pre-registered artifacts under strict human supervision."
   - Tone down repetitive buzzwords like "pre-registration gating" across every section—keep the in-depth explanation in Section 4.1, but use natural engineering terminology elsewhere.

2. Flow & Prose Structure:
   - Convert staccato, fragmented one-line bullet points (especially in Section 3 and Section 5.1) into cohesive, well-reasoned technical paragraphs that explain the engineering context smoothly.

3. Methodological Clarifications & Completeness:
   - Section 5.6 (Retrieval Benchmark): In the operational cost table, explain via a clear footnote why dense query latency is marked as "not measured" (the 691s / 11.5-minute CPU indexing overhead alone operationalized it out of feasibility, making detailed per-query latency benchmarking unnecessary under our pre-registered threshold).
   - Section 8 (Threats to Validity): Explicitly address stochasticity and the single-run sample size (N=1). Clarify that t02 demonstrates a qualitative failure mode / architectural mechanism (surface monkey-patching vs. AST root-cause localization) rather than a deterministic statistical proof.
   - Context Window Dynamics: Briefly contrast Vanilla's raw Bash grep approach with the MCP tools, noting that while the kit traded turns for depth in netaddr, raw terminal dumps scale poorly and risk context pollution in larger codebases.

Please review the attached reference report, update WRITEUP.md accordingly, and re-run the build pipeline to generate the polished Word document.
```

### The reference, read as data
- **What it's like:** prose-first, in the first person. Claude Code is named as a development
  partner that executes the author's blueprints.
- **How it's laid out:**
  - bullets with bold lead-ins, written as full sentences;
  - numbered failure "cards", each ending in "The fix";
  - a layered table of checks;
  - an architecture diagram as monospaced text;
  - prompt examples.
- **What was taken from it:** only its style. None of its content is copied.

### Three phrasings adjusted, which Tomer accepted
- **"Raw Bash grep":** in the 9 vanilla test runs, the tool counts were 21 Grep (Claude Code's
  built-in tool), 17 Read, 14 Edit and 10 Bash, and the Bash calls mostly ran tests and
  reproductions. So vanilla is described as navigating by text search and file reads.
  - In netaddr the kit used more tokens, not fewer.
  - So the context-pollution point is framed as an expectation for larger repositories, untested
    here.
- **"Under our pre-registered threshold":** the threshold fixed in advance was about quality (a
  two-question gain), not cost. The footnote says dense retrieval was ruled out by that rule, and
  that its embedding time made it impractical anyway.
- **"Monkey-patching":** it stays "a surface-level wrapper", as Tomer chose in the previous
  revision.

Tomer's answer (verbatim): "Yes, mine: proceed (Recommended)".

### What changed
- **`WRITEUP.md` was rewritten in the reference's style:**
  - prose-first paragraphs, with bold lead-ins;
  - sections 3 and 5.1 as reasoned paragraphs;
  - section 6 as six failure cards, each with a "The fix" callout;
  - section 7 as a layered table of checks;
  - a pipeline diagram in section 4.1, the only place "pre-registration gating" now appears;
  - a Word footnote for the dense query latency;
  - a new 5.3 on how each arm searched;
  - an explicit N = 1 and stochasticity paragraph in section 8;
  - Tomer's closing note, word for word.
- **`results.json`** gains each arm's tool-call totals (`bugfix.test.tool_calls`), tested against
  the runs' metrics.
- **A new test checks every saved run** (all 26): its per-request token sums equal Claude Code's
  own totals. Until now that cross-check had been run only by hand, in one-off scripts. The
  report says it's part of the checks, and now it is.
- **The build won't publish over a document that's open in Word.** It finds Word's `~$` owner
  file, builds and checks in `.work`, and waits until the document is closed. Tested.
- **The document:** 14 pages, 8 tables and 6 figures. I checked the layout page by page in the
  PDF export. It was published once the document was closed in Word.

**What went wrong, and how it was caught:**
- **Four claims in my draft were looser than the data,** caught by checking them before the
  build:
  - Grep's output isn't strictly "in file order";
  - `find_symbol`'s output isn't of fixed size;
  - the token cross-check wasn't automated (now it is);
  - "no significance test is possible" was too strong. With the arms disagreeing on one task,
    no test could separate them.
- **The pipeline diagram's lines were too long** for the page, and wrapped in the PDF. They were
  shortened.
- **Tomer had the document open in Word.** Its lock file showed it before the build would have
  overwritten it. The new guard handles that.
- **The full suite took 2 h 14 min** instead of about 8. The system log shows the laptop asleep
  from 6:45 to 8:50 PM. The tests passed.

---

## 2026-10-11 · Phase 4: framing RepoPilot as a proof of concept

### Prompt (Tomer, verbatim)
His first line answered a point about repeating each task 3–5 times per arm:
```text
לזה התכוונתי עשינו הרצה בודדת וזה לא מדיד כל כך

חוץ מזה אני רוצה להוסיף על הפרויקט שהוא poc  כי לא בדקנו בנצמארקים שונים ולא הרצנו על הרבה באגים
```
In English: a single run per task isn't very measurable, and the project should be described as a
proof of concept, because it wasn't tested on other benchmarks or on many bugs.

### What changed
- **The write-up's subtitle** now calls it a proof of concept.
- **The executive summary** says what that means: one repository, 9 bug fixes, one run per task
  in each arm. That shows the mechanism and exercises the evaluation method end to end, but
  doesn't measure the kit's effect.
- **Section 8** opens with the scope.
- **Section 9** opens with the path from a proof of concept to a measurement: repeated runs,
  many more bugs, and other repositories and benchmarks, under a protocol fixed in advance.
- **The README** describes the project the same way.
- **No runs and no new numbers.** Every figure still comes from `results.json`.
- **The document:** 15 pages, 8 tables and 6 figures. I checked the changed pages in the PDF
  export: the title page, the executive summary, and sections 8 and 9.

**What went wrong, and how it was caught:**
- **The document was open in Word again.** The build checked it in `.work` and refused to
  publish (exit 2), as the guard is meant to. It published once Word was closed.
- **The previous entry said the document was still waiting to be published.** It was published
  before that commit; the entry now says so.


---

## 2026-10-11 · Repeated rounds: three runs per arm on the test tasks

### Prompts (Tomer, verbatim)
While the proof-of-concept framing was being rebuilt:
```text
so i think we need to do more iterations for the agents 
and not run it one time for each
```
Then:
```text
and do you think it is possible to do more than 9 bugs? how much is it possible and how much time it will take?
```
His answers to the two planning questions (scope, and runs per arm):
```text
Let's go with option 1: "Repeats now, bugs next".

Please:
1. Run the additional repeat rounds on the 9 test tasks (to expand beyond N=1).
2. Update results.json, recompute the metrics, and regenerate the charts.
3. Update the write-up with the new multi-run numbers.
4. Ensure Section 9 ("Future work") explicitly highlights expanding the task suite to older netaddr bugs (pre-2024) and scaling to multiple additional repositories across different architectures.
5. Rebuild the final Word document.
```
```text
3 in all: 2 new rounds
```
He approved the plan (`docs/plans/09-repeated-rounds.md`) before any code or run. After the
results, asked what to do with the share page, he chose:
```text
Update it to three rounds (Recommended)
```

### My answer on more bugs (the numbers section 9 now uses)
- **netaddr's recent history is used up.** `master` hasn't changed since May 2024 (verified on
  Phase 1), and every post-2024 bug fix with tests is already a task.
- **Its older history:** about 90 commits from 2009–2023 change both code and tests. Roughly
  15–20 look like bug fixes, beyond the 4 dev tasks. Many are from the Python 2 era, and each
  must pass the validator on Python 3.12 on Windows. My estimate is 5–10 more tasks, unverified
  until the validator runs.
- **30–50 bugs or more** needs other repositories. The harness handles one repository today.
- **Time:** a round of 9 tasks × 2 arms took about 15 minutes. Building tasks: about half a day
  for netaddr's older fixes, and about a day for the first new repository.
- **Standard benchmarks** such as SWE-bench need Docker and Linux images: not realistic on this
  laptop soon.

### What was built (pre-registered in `92d25ce`, before any new run)
- **`eval/PROTOCOL-rounds.md`, a follow-up and not an amendment** (ADR-019). PROTOCOL section
  10 allows amendments only before any test result is seen, and round 1's had been.
- **The runner knows rounds:**
  - a run set records its round, and even rounds reverse round 1's arm order;
  - a test run set must be `test-haiku` or a round the follow-up registers;
  - rounds 2 and 3 need the follow-up committed and unchanged.
- **`rounds.py`:** the follow-up's analysis, with tasks as units, an exact sign-flip test and
  Holm's adjustment.
- **`results.json` gains `bugfix.rounds`;** the charts and the write-up's tables draw every
  round.

### The runs
- **Round 2** (`test-haiku-r2`) and **round 3** (`test-haiku-r3`): 36 runs in about 30 minutes.
  All ended normally, with no infrastructure errors and no reruns.
- **The checks after each round:**
  - the arm-equivalence check holds for all 27 pairs;
  - the token sums match Claude Code's totals in all 62 saved runs;
  - every run shows Claude Code 2.1.283 and `claude-haiku-5-5`.
- **Audits:** 52 of 54 are clean. The two that failed are vanilla's t05 runs in rounds 2 and 3
  (below).
- **Each round was committed when it was complete:** `bafc4de` (round 2), `435cd74` (round 3).

### Results over three rounds (the follow-up's analysis)
- **H1:** the kit resolved 27 of 27 runs and vanilla 24 of 27, so p = 0.5.
  - Each round alone gave 9 against 8.
  - The vanilla miss was t02 in round 1 (the grader), and t05 in rounds 2 and 3 (the audit).
- **Post hoc, the grader alone:** 27 against 26, so p = 1.
- **H2:** the kit took more turns, tokens and money in all 9 tasks.
  - Per task: +6 turns, +143K tokens, +$0.0025.
  - p = 0.004 for each, and 0.02 after Holm.
  - Files read before the first edit, and first edits in a fix file, don't differ.
  - Wall time: +12.9 s, longer in 7 of 9 tasks (descriptive).
- **t02:** vanilla fixed the root in rounds 2 and 3. Round 1's contrast didn't recur.
- **The new rounds alone** give the same conclusions: 18 against 16 (p = 1), and H2 at p = 0.02.
- **Cost:** all 54 runs cost $0.36 at list prices, of which $0.24 was the new rounds.

### The write-up and the records
- **`WRITEUP.md`:**
  - the executive summary;
  - section 3, with a seventh gate (the rounds);
  - section 4;
  - section 5: 5.1 and 5.2 rewritten, and 5.3 on run-to-run variation, which is new;
  - section 6, with a seventh failure mode (the audit and Claude Code's background tasks);
  - sections 7, 8 and 9 (Tomer's two expansions, named explicitly);
  - the appendices.
- **`README.md`** too.
- **The document:** 17 pages, 9 tables and 6 figures, checked page by page in the PDF export.
- **The share page,** after Tomer chose "Update it to three rounds":
  - its calculations had assumed one run per task and arm, so they were rewritten. They now give
    per-round counts, per-task medians, the spread of runs within a task, and kit calls per task.
  - **its datasets:** `test_runs` gains all 54 runs, with their round, the grader's verdict and
    the audit. A new `tests` dataset carries the follow-up's results, with p and Holm. Both come
    from `results.json`, and a test checks them.
  - **its text** matches the write-up.
  - **Checked:** the page's calculations, run against the new data, reproduce `results.json`.
    The stored page matches `docs/results/share/index.html` byte for byte.
  - **Not rendered,** because the Dashboard type's rules say to render only when asked.
  - **The old data files** are still in the page's file store, now unused. Deleting them would be
    permanent, so they stay.

### What went wrong, and how it was caught
- **An audit violation in round 2, from Claude Code's own behaviour.** Vanilla's t05 run
  ran a check script that outran Bash's 120 s timeout. Claude Code moved it to the background
  and told the agent to Read its output file, which lives in Claude Code's temp folder, outside
  the checkout.
  - The frozen audit counts that as a violation, so the run is unresolved, as pre-registered.
  - I stopped, read the transcript, confirmed what happened, and reported it before any
    analysis.
  - Round 3 ran unchanged, as the follow-up requires.
  - The write-up reports the rule's result, and, labelled post hoc, the grader-only count.
- **My edit scripts broke escapes three times.** The Bash tool passed `\\n` through as `\n`, so
  Python wrote real newlines into string literals. Caught by a collection error, and by reading
  the file before running it. Fixed with the Edit tool, which I used for such edits from then on.
- **One expected value in my own new test was wrong:** a sign-flip p of 0.5 where it's 1. Caught
  by working the example by hand before running it.
- **The runner's default seed is today's date.** The round's dry run needed `--seed 20261010`
  explicitly; the protocol check would have refused it otherwise.
- **Headless Edge made no screenshot from Git Bash.** The same call works from PowerShell, which
  the write-up build uses.
- **Four numbers vanished from the document.** A placeholder at the start of a wrapped line filled
  to a bare `26.`, and pandoc read it as an empty numbered-list item. The test looked for `N. `,
  not a bare `N.` at the end of a line. Caught by reading the PDF export. The test now catches
  both, and the four lines are rewrapped.
- **Figure 1 was wrong for the audit cases.** Its legend said that ✗ meant "the hidden tests
  fail". Caught while checking the chart; it now says "unresolved (hidden tests or audit)". Its
  labels were also too small for the page, so it's narrower now.
- **A table row split across a page break** in section 7. The Word pass now keeps each row whole.

### Decisions
- ADR-019: repeated rounds as a pre-registered follow-up.

---

## 2026-10-12 · The write-up for an outside reader, merged with Tomer's own edits

### Prompts (Tomer, verbatim)
```text
השאלה אם הקובץ הוא נוח למישהו שלא מכיר את הטסטים ואת הפונקציות? אם הוא נוח להבנה למי שמגיע מבחוץ הכוונה.
```
In English: is the document easy to follow for an outside reader who doesn't know the tests and
the functions? To my list of fixes he answered:
```text
כן
```
Then, about the edits he had made in Word himself, he chose:
- keep the prompts table out;
- keep the closing note and the "After that" list out;
- gate 1 in accurate wording, in the first person;
- merge everything in the source and rebuild.

Mid-way, about the demo:
```text
איזה פרומפטים לתת ב סרטון דמו ? על מנת שיעבוד בצורה חלקה  
אני עושה את זה דרך הטרמינל
```
In English: which prompts to use in the demo video so it runs smoothly, from the terminal.

### What changed
- **For an outside reader:**
  - a short table of terms after the executive summary;
  - H1 and H2 stated, in the summary and in section 4.1;
  - an example of a task (t02) at the start of section 4;
  - a phrase explaining each of init events, the isolation recipe, t05, RRF and MMR, and the
    four retrieval modes;
  - no ADR numbers or internal version names in the text.
- **Tomer's edits in Word, merged into the source:**
  - periods ending the early lists;
  - his rewrite of the two roles and of gate 1;
  - the date removed, and repository paths taken out of section 2;
  - the summary's retrieval and cost paragraphs removed;
  - the prompts table, the "After that" list and the closing note removed.
- **Gate 1 rests on the record:** the isolation recipe came out of Claude Code's review, and he
  approved it once the smoke test proved it. The leak is called a leak of the project's own
  instructions, not a prompt injection.
- **Two typos fixed:** "he draft's" and "runs. without it".
- **The merge was checked:** a text diff of the rebuild against his edited copy shows only these
  changes and the table of contents. His copy is kept in `.work/writeup/`.
- **The demo runbook** shows the three-round numbers.

**What went wrong, and how it was caught:**
- **The rebuild would have overwritten his edits.** The build's guard refused, because the
  document had changed since its build. A text diff showed what he had changed, so his edits
  could be carried into the source.
- **His edits removed the prompts table,** the write-up's main record of the prompts. I asked
  rather than assumed; he chose to keep it out.

---

## 2026-10-12 · The demo as annotated screenshots

### Prompts (Tomer, verbatim)
```text
אני רוצה שהדמו יהיה פשוט צילומי מסך של מה הקלוד מדפיס ומה ההרצות שלי אתה חושב שאתה יכול לעשות בעצמך את הצילומי מסך האלו ולהוסיף? אני אראה לך דוגמה
```
I answered that I can't drive or capture his interactive terminal, and suggested he take the
screenshots while running the demo, and I add the explanations. Then:
```text
טוב אני העליתי את התמונות בסוף הקובץ וורד אני רוצה שאתה תרשום הסבר קצר על כל תמונה שבעצם מסביר את הדמו את התהליך תרשום את זה כמובן באנגלית מה עשיתי בכל שלב בדמו מה הפלט מה זה אומר בעצם
```
In English: he added the screenshots at the end of the Word document. For each one, write a short
English explanation of what he did, what the output was, and what it means.

### What changed
- **The 11 screenshots moved into the source:** `docs/writeup/demo/`, named in demo order.
  - The build gains a `{{shot:...}}` placeholder.
  - A test checks that every screenshot the source names exists.
- **"Demo of the work",** his heading, closes the report:
  - for each step, what he did, what the output shows and what it means;
  - a numbered caption under each screenshot;
  - a short summary.
  - The demo line in the executive summary points to it.
- **Checked against the record before writing:**
  - **The fix:** the demo's two-line change is the same one as netaddr's upstream fix for this
    bug (`2ce9c81`).
  - **The guard:** it scans untracked files whenever a command adds files before committing
    (`commit_guard.py`). That's why it blocked a commit that wouldn't have included the key.
  - **The model:** the session ran Claude Sonnet 4.6, not the eval's Haiku 5.5, and the text
    says so.
- **The document:** 20 pages, 14 figures. A text diff shows that every paragraph of his that the
  build doesn't reproduce verbatim is one of the changes he approved.

**What went wrong, and how it was caught:**
- **Screenshot 9 showed a user-profile path,** the pytest interpreter under the laptop's
  account. Caught while reading the screenshots; it's blacked out, as the repository's rules
  require.

---

## 2026-11-03 · Eval v2: larger repositories, starting with astroid

### Prompts (Tomer, verbatim)
```text
ok lets keep working on repopilot i feel like there is alot of things to improve. so please tell me what the last tchanges we did. and move to plan mode so we can keep improve it
```
```text
and please write in english
```
```text
we need to test it on a larger data because netaddr wasn't big enough lines. so our poc is not right yet. think about more libraraies or something that we can check and get better insights.
```
His answers in plan mode: the "size ladder" of repos, about 110 runs in all, and mypy as the
middle rung once sphinx dropped out. Then:
```text
but lets start with the small data first finish the running, see what was the results and than move on to the next one
```
```text
yes commit it and continue with the protocol
```

### What changed
- **The plan:** `docs/plans/10-eval-v2-size-ladder.md`; the decisions are ADR-020.
- **The repos were measured before choosing** (source lines at HEAD; fixes since the model's
  cutoff with 1–3 source files and tests):
  - netaddr 7k
  - astroid 31k, 25 fixes
  - mypy 116k, 36 fixes
  - sympy 528k, 56 fixes
  - sphinx 88k but only 2 fixes, so it was dropped; pylint, sqlalchemy and mypy were surveyed
    to replace it.
- **The harness reads each repo's settings from its candidates file:**
  - the test scope (`hidden_files` runs only the hidden test files) and the timeout;
  - the requirements and the agent's venv;
  - the patch excludes and the kit smoke test's package.
  - `--task` is now required for `smoke` and `kit-smoke`, which defaulted to netaddr.
  - 5 new tests; netaddr's defaults are tested to stay v1's.
- **astroid:**
  - **Candidates:** `eval/candidates-astroid.yaml`, with the selection rules written before
    anything was built: 19 test-pool fixes from August on and 3 July fixes as dev tasks.
  - **Environments:** `.venv-astroid` and `.venv-agent-astroid`, from astroid's own `test`
    group, pinned in `eval/envs/astroid-requirements.txt` (pytest 9.2.0).
  - **Validation:** 21 of 22 tasks are valid, and all of them pass the grader controls.
    astroid-t01 was rejected at build: its fix only deletes tests. Scoped runs take 2–10 s.
  - **The draw** (seed 20261103, over the 18 valid test-pool tasks): t04, t05, t06, t07, t11
    and t19.
  - **Issue texts** for those six and dev task d01:
    - every reproduction was run at the base and with the fix before writing "Actual
      behaviour";
    - `check-repro` differs for all seven, and `lint` has no blocking finding.
  - **The kit's index on astroid builds in 3.9 s,** so the kit is unchanged.

**What went wrong, and how it was caught:**
- **The first t19 reproduction didn't reproduce:** it printed `method` at the base too. The bug
  needs the decorator to be named `with_metaclass`, which astroid special-cases. Caught by
  running it at the base; the issue now uses that name with other parameter names, so it no
  longer copies a hidden test's line.
- **The t11 issue said the two-argument `super()` "keeps working".** Running it at the base
  showed that it crashes too; the text was corrected.
- **`test_the_committed_results_are_current` failed:** `results.json` counts the plans and the
  ADRs, and both grew. `final-report` was rerun; nothing else in it changed.
- **Lint warnings acknowledged with reasons:**
  - t05 and t06: a standard import line that any reproduction needs.
  - t07: names `astroid.helpers`, because a hidden test checks `is_subtype` directly. This is a
    spec risk, left for Tomer's review.

---

## 2026-11-03/04 · kit-v1.1: the kit at sympy's scale, and mypy's data-driven tests

### Prompts (Tomer, verbatim)
```text
yes commit it and continue with the protocol
```
Before the protocol, a benchmark of the kit on mypy and sympy showed it too slow there. Asked
whether astroid should wait so that all three repos run on one kit, Tomer chose "Fix kit first
(Recommended)"; asked whether v1.1 should also cover mypy's data-driven tests, he chose "Speed +
mypy tests". He approved the plan, `docs/plans/11-kit-v1.1.md`.

### What changed
- **Before any change,** `kit-equivalence` recorded `kit-v1`'s outputs and timings for fixed
  calls on netaddr, astroid, mypy and sympy, through the real server.
  - The calls were written first (`eval/kit-equivalence/calls.yaml`), with nothing from a test
    task.
  - At that point the kit's trees at HEAD were `kit-v1`'s.
- **BM25 statistics are saved at index time** (index format 2), so the server loads them
  instead of tokenizing every chunk.
- **Per-file facts:**
  - **What they hold:** definitions, name, attribute and import lines, and tests with their
    names.
  - **How they're kept:** cached by stat, and saved by `repopilot index`.
  - **An exact text pre-filter:** a file is read for a name only if its text contains it.
  - **One stat per file per call,** and the listing's checks trusted while a file is unchanged
    since indexing.
- **`gc.freeze()` after the engine loads** (below).
- **mypy's data-driven tests** (`repopilot.cases`): case chunks in search, and in
  `related_tests`, matching cases with pytest node ids read from each suite's `files`.
- **Version 1.1.0** in the package, `pyproject.toml` and the plugin manifest.
- **Tests:**
  - `test_kit_facts.py`: the facts match the old tree walk, every name a file records is in its
    text, and saved facts are used until a file changes;
  - `test_kit_cases.py`: a mypy-shaped fixture with all four forms of `files`;
  - two BM25 tests: saved statistics score exactly like tokens.

### Results
The details are in ADR-021.
- **Outputs:**
  - netaddr, astroid and sympy are byte-identical to `kit-v1`'s.
  - mypy differs only because of the cases. A code-only search lists the same hits in another
    order, because the cases join BM25's statistics.
- **sympy, through the server:**
  - the first search 36 → 1.9 s;
  - `find_symbol` 44 → 3.9 s;
  - `related_tests` 16 → 4.5 s.
  - The index build grew to 128 s, before the clock.
- **mypy:**
  - 268 of 273 data files map to their suite;
  - one node id from each of the 34 suites ran: 30 passed, 2 skipped, and 2 mypyc C-build
    tests failed on this laptop's compiler.

**What went wrong, and how it was caught:**
- **Faster in a script, slower in the server.** After the facts, `find_symbol` took 1.9 s in a
  fresh process but 6.2 s through the server. Reasoning about what differs (the loaded engine,
  millions of objects) pointed to the garbage collector; `gc.freeze()` brought the server to
  3.9 s.
- **The first profile after the facts still showed about 9 stats per file per call** and two
  listings per `find_symbol`. Each file is now stat'ed once per call, and the repo listed once.
- **The plan predicted that mypy's only differences would be the new case hits.** A code-only
  search changed too, by ranking (BM25's corpus statistics). It's recorded in ADR-021, not
  hidden.
- **`kit-lint` flagged "List"** in the `related_tests` text, an identifier in an undrawn
  astroid task. The sentence now starts with "Find".
- **A hand-written node id** (`ASTDiffSuite`) didn't run; it was a guess, not the kit's output.
  So the check became one kit-generated id from every suite.
- **The full suite failed `test_rag_bench`.** The benchmark's `engine_s` is now about 0,
  because tokenizing moved into the index build. The benchmark's definition and its test now say
  so. The committed `bm25-benchmark.json` (kit-v1) is unchanged.

---

## 2026-11-04 · astroid's issues reviewed, PROTOCOL-v2 in force, astroid's tasks frozen

### Prompts (Tomer, verbatim)
```text
review the 7 issues
```
```text
approve all 6 and record my review
```
```text
approve the protocol and continue
```

### What changed
- **The review:** Claude checked each of the 7 issue texts against its hidden tests and
  presented a table, with t07's spec risk and the set's ceiling risk (all crash fixes).
  Tomer approved all six test issues; `record-review` marks them reviewed by him on
  2026-11-04 and specified.
- **`eval/PROTOCOL-v2.md` is in force,** approved by Tomer, with `kit-v1.1`'s commit and trees.
- **The runner enforces it** (`protocol.problems_for_v2_runs`, used for every repo but
  netaddr). A test run set may start only when:
  - the protocol is in force, committed and unchanged;
  - the model is `claude-haiku-5-5`, and the kit is `kit-v1.1`'s at HEAD and when the set
    began;
  - the repo's task set is frozen and unchanged;
  - it runs the drawn test tasks in id order, with seed 20261104;
  - it is round 1, 2 or 3, as `<repo>-haiku-r<n>`.

  New tests cover 13 refusals and an allowed set, and check that the real protocol names what
  the runner enforces.
- **The candidates file:**
  - `tasks` now holds only the six drawn test tasks and dev task d01;
  - the 12 undrawn valid tasks, t01 and the unused dev tasks d02 and d03 are under
    `not_drawn`.
- **`tests/test_frozen_tasks.py`** checks every `eval/tasks*` manifest.
- **The freeze:** `eval/tasks-astroid/MANIFEST.sha256` (SHA-256 `421130ce3d…`), tagged
  `tasks-v2-astroid`.

**What went wrong, and how it was caught:**
- **The freeze needs an issue text for every valid task it lists.** Dev tasks d02 and d03 had
  none. One dev task is all the protocol uses, so they moved to `not_drawn` rather than get
  issues no one would run.

---

## 2026-11-04 · astroid's kit smoke test (one agent run)

### Prompt (Tomer, verbatim)
```text
yes run the smoke test
```

### What happened
- **One session on dev task astroid-d01,** kit-v1.1, the mcp-config route, 13.8 s
  (`eval/kitsmoke/results/20261104-233031-151470`).
- **12 of 13 checks passed at once:**
  - the plugin, its skills and reviewer loaded;
  - the server connected and all four tools answered;
  - the session hook ran;
  - the commit guard blocked the planted AWS key without echoing it.
- **`server_root` failed, because of the check, not the kit.**
  - The smoke prompt's search query is netaddr's ("parse a range of IP addresses"). On astroid,
    every hit was outside `astroid/`; the top one was `tests/test_lookup.py`.
  - The check looked only for the package prefix.
  - It now also passes when every file the search cites exists in the session's workspace,
    which a server that indexed another repository can't do. A new test covers both outcomes.
- **Judged again from the saved logs and workspace** (`--reevaluate`, no new session): all 13
  checks pass. The 8 cited files are all in astroid's workspace.

---

## 2026-11-04/05 · astroid's three rounds (36 agent runs)

### Prompts (Tomer, verbatim)
```text
yes run round 1
```
```text
why did the kit fail on t04?
```
```text
yes run rounds 2 and 3
```

### What ran
- **The run sets** `astroid-haiku-r1`, `-r2` and `-r3` ran under PROTOCOL-v2: the guard passed,
  seed 20261104, round 2 reversed and round 3 repeated.
- **All 36 runs completed,** with no infrastructure error and no audit violation.
- **The pooled analysis** is `eval/runs/astroid-summary.json` (`rounds.rounds_summary`).

### Results (descriptive; six tasks can't reach significance, PROTOCOL-v2 section 6.1)
- **H1, resolution: equal, 17 of 18 in each arm.**
  - Only t04 ever failed, once in each arm: the kit in round 1, vanilla in round 3.
  - The other five tasks were resolved in every run, the ceiling the protocol expected.
- **H2, cost: the kit costs more, but less so than on netaddr.**
  - Tokens and cost were higher with the kit in 5 of 6 tasks: median +50K tokens and
    +$0.0018 per task.
  - In the runs both arms resolved, it was higher in all 6.
  - Turns were higher in 5 of 6. No test comes near significance (Holm p ≥ 0.94).
  - Run medians: 308K tokens with the kit against 200K, about 1.5×. netaddr's was about 1.8×.
  - Wall time was even (49.6 s against 53.1 s).
- **The kit was used:**
  - 17 of 18 kit runs called a kit tool; `fix-issue` was followed in 11 and `related_tests`
    called in 8.
  - No `get_conventions`, `onboard`, `review` or reviewer.
- **Round 1's hint didn't hold.** After round 1, the kit runs that followed `fix-issue` had
  all resolved. In rounds 2 and 3, t04 was resolved without the skill, and runs without it
  resolved throughout.
- **Variation:** single runs disagree.
  - The kit was costlier in 12 of the 18 task-round pairs and cheaper in 6.
  - A single run's tokens vary by a median of 73% of the task's median with the kit, and 48%
    without.

### The t04 miss (round 1, kit), examined at Tomer's request
- **The kit run fixed the symptom in `Call.infer`** (`astroid/nodes/node_classes.py`) by
  clearing the bound node for every call.
- **The new test passed, but 4 tests that passed before failed** (`test_factory_method` and
  others).
- **Vanilla edited `protocols.py`,** where the real fix is.
- **The kit run** searched once and followed neither the skill nor `related_tests`.
- **Under PROTOCOL-v2 the kit isn't changed for a test-task result.**

---

## 2026-11-05 · mypy's tasks, issues and PROTOCOL-v2 amendment 1

### Prompts (Tomer, verbatim)
```text
yes start preparing mypy
```
```text
approve all 6 and record my review
```
```text
approve the amendment and run the smoke test
```

### What changed
- **Data-driven grading** (ADR-022):
  - `validate.hidden_selectors` turns a hidden `*.test` file into its suite's node prefix;
  - `grading.is_hidden` matches tests under it;
  - 4 new tests. netaddr and astroid are unchanged: they have no data files.
- **mypy's candidates** (`eval/candidates-mypy.yaml`):
  - 42 fixes since July. Before building, 12 were excluded:
    - not a user-facing bug: a typo fix, a feature, a refactor, a diagnostic improvement, and
      two changes whose subjects name no bug;
    - performance (4);
    - platform or another package (2).
  - 24 test-pool and 6 dev tasks remain.
- **The environments:**
  - `.venv-mypy`, from mypy's `test-requirements.txt`, pinned in
    `eval/envs/mypy-requirements.txt`; mypy itself isn't installed;
  - `.venv-agent-mypy`.
- **Validation:**
  - 26 of 30 tasks are valid, and every valid one passes the grader controls;
  - t03 hung past 900 s, t07 and t10 didn't reproduce, and t20's cases run only on Python 3.14;
  - runs take 4–70 s, except t12 at about 600 s.
- **The draw** (seed 20261103, 20 valid): t04, t06, t08, t09, t13 and t22.
- **Issue texts** for those six and d01:
  - Each reproduces through `mypy.api.run`, and every "Actual" block is the recorded base
    output.
  - `check-repro` differs for all seven.
- **The leak check:**
  - lines that copied a hidden test were renamed;
  - mypy's GitHub link was cut from the quoted crash text;
  - standard import lines were acknowledged;
  - t09 quotes the exact new error message its hidden test checks (spec risk).
- **Tomer's review:** he approved all six, recorded on 2026-11-05.
- **The freeze:** `eval/tasks-mypy/MANIFEST.sha256`, tagged `tasks-v2-mypy`.
- **PROTOCOL-v2 amendment 1, approved by Tomer:**
  - mypy's per-run limit is 900 s (section 4 said 300 s);
  - it records the data-driven grading and the freeze;
  - it states that astroid's runs had been seen and that they didn't motivate it.

**What went wrong, and how it was caught:**
- **Windows locked mypy's cache database,** so the first draft reproductions failed at cleanup.
  They now run in a temporary folder that tolerates the lock.
- **Three claims in the drafts were unverified:**
  - a flag combination in t08 (removed);
  - t06's revealed types (corrected: the module is `example`, not `__main__`);
  - t04's `assert_type` checks (verified).
- **t22 crashes on the first run, not only on a cached second run,** as first assumed. The issue
  says so.
- **The 300 s limit in PROTOCOL-v2 section 4 had been missed when mypy's limit was set.** It
  surfaced while preparing the freeze, before any mypy run, and became amendment 1.

---

## 2026-11-05 · mypy's smoke test and three rounds (37 agent runs)

### Prompts (Tomer, verbatim)
```text
run all 3 rounds now
```
```text
show me the mypy results when done
```

### What ran
- **The smoke test on mypy-d01:** 13 of 13 checks passed (`20261105-173722-885fe1`).
- **The run sets** `mypy-haiku-r1` to `-r3`, under PROTOCOL-v2 and amendment 1:
  - all 36 runs completed;
  - no infrastructure error and no audit violation.
- **The analysis:** `eval/runs/mypy-summary.json`.

### Results (descriptive, six tasks)
- **H1, resolution: the kit resolved fewer, 10 of 18 against 15 of 18** (sign-flip p = 0.25).
  - By round: 3, 2 and 5 with the kit; 6, 4 and 5 without.
  - Per task:
    - the kit was never better;
    - it was worse on t13 (0 of 3 against 3 of 3), t08 (1 against 2) and t09 (2 against 3);
    - the arms were equal on t04 (1 and 1), t06 and t22 (3 and 3).
- **H2, cost:**
  - Run medians were lower with the kit: 427K tokens against 460K, $0.0119 against $0.0125.
  - Per task, tokens and cost were higher with the kit in 4 of 6 tasks.
  - The kit read fewer files before its first edit (median 1 against 2.5).
  - Nothing is significant.
- **The kit was used:** all 18 kit runs followed `fix-issue`. `search` was called in 18,
  `find_symbol` in 12 and `related_tests` in 3.

### Why the kit lost on mypy: giving up after a denied command
- **Every mypy run, in both arms, had its first Bash command denied.**
  - The issue texts say "Running mypy (`mypy example.py`)", so agents first tried `mypy …` or
    a compound command (`mkdir -p /tmp/repro && …`).
  - The recipe allows only `python …` and `pytest …` (amendment v2, item 3).
- **After the denial, almost no run in either arm ran another shell command.** Haiku read the
  denial message as "Bash is denied in this session".
- **Vanilla still fixed the code by reading it,** in 15 of 18 runs.
- **5 of the 18 kit runs stopped with an empty patch:** t13 in all three rounds, t08 in round 1
  and t09 in round 2.
  - Each was following `fix-issue`, whose first step is to reproduce the bug and see it fail.
    Unable to reproduce, the agent stopped. For example, t13 round 1 said: "I haven't been able
    to reproduce the crash or identify its exact cause, so I'm stopping here without a fix."
- **astroid had the same denials in both arms** (11 kit runs, 9 vanilla runs), but no run gave
  up there.
- **This is a finding about the kit, not a reason to change it mid-eval** (PROTOCOL-v2: no
  tuning on test tasks). It goes into the analysis and the write-up:
  - **The kit's workflow:** it makes Haiku stop when its first step fails.
  - **The eval's allowlist:** it denies the `mypy` command a user would run. The two arms
    share it, but it hurts the arm whose workflow depends on running things.

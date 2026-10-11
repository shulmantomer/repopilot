# Phase 4: the final analysis, charts, the Word write-up, the share page and a demo runbook

## Context
- **Where we are.**
  - The kit is built and tagged `kit-v1`.
  - The 18 test runs are graded: kit 9/9, vanilla 8/9, and H2 is rejected.
  - The retrieval eval chose BM25 (ADR-013).
  - Every smoke test passed: isolation, the kit over both MCP routes, and `claude plugin eval`.
  - HEAD is `2e33948`, with no remote.
- **What Phase 4 is for:** the write-up named in the initial plan, a document with:
  - an exec summary;
  - prompts and iterations;
  - a critical reflection on verifying AI output;
  - a testing strategy: what's tested, what isn't and why, and a bug the tests caught or missed;
  - the results;
  - plus a results page to share, and a demo.
- **Decided with Tomer (2026-10-11):**
  - **The write-up:** a full draft by me, as a **Word file, not a PDF**. Tomer rewrites what he
    wants in his own voice, and the document says how it was produced.
  - **The wording sticks to what the data shows.** H1 holds by one task (t02), with that caveat
    next to it. H2 is rejected. There's no regression claim.
  - **No `kit-v2`.** Cutting the workflow's overhead goes under Future Work.
  - **The demo:** a runbook for Tomer's own recording. I start no runs.
- **Found while planning:**
  - **The arm-equivalence check was never built.** The initial plan listed it as "never cut":
    diff both arms' `init` events, where only the plugin, its skills and agents, and the MCP
    server may differ. It can still run, from the committed transcripts.
  - **Every number needed is already committed as JSON:**
    - `eval/runs/{test,pilot}-haiku/report.json` and per-run `metrics.json`;
    - `eval/rag/results/*.json`;
    - the smoke results.
  - **What's on this laptop:**
    - no matplotlib and no python-docx in `.venv`;
    - the `docx` npm package isn't installed, and installing it would be a download;
    - **pandoc 1.19 and Word 365 (with COM) are installed,** and so are Edge and Chrome.
  - **The `docx` skill** is enabled for Word deliverables. Its default route is the `docx` npm
    package. Without that package, the plan uses pandoc plus Word, with the skill's verification
    step done through Word's own PDF export.

## Step 1: the final analysis (tests first) — `repopilot_eval/analysis.py`
- **The arm-equivalence check, for both run sets.**
  - It reads each run's `init` event from `transcript.jsonl.gz` and normalizes the per-run
    fields (`cwd`, `session_id`, `uuid`).
  - It diffs the kit run against the vanilla run of the same task. Only these may differ:
    - the `repopilot` plugin;
    - the `repopilot:*` skills, slash commands and the `repopilot:reviewer` agent;
    - the `repo-knowledge` server and its `mcp__repo-knowledge__*` tools.
  - It also checks that every run shows Claude Code 2.1.283 and `claude-haiku-5-5`.
  - **If anything else differs, I stop and report it to Tomer** before writing any results.
- **`docs/results/results.json`:** every number the write-up and the page use, each with its
  `source` path in the repo. It holds:
  - **the test runs:** resolved counts, the paired breakdown, per-task rows, medians and
    differences (all tasks, and the 8 both resolved), how many tasks the kit was higher on, and
    kit usage;
  - **totals:** the computed cost, set against Claude Code's estimate;
  - **the pilot,** labelled dev, and the retrieval eval's modes;
  - **the smoke tests' verdicts,** and the equivalence result.
- **CLI:** `final-report` rebuilds `docs/results/` from committed data alone. It's deterministic,
  with no dates, so a test rebuilds it in a temp folder and compares it byte for byte. That's
  the initial plan's "the report rebuilds from the sanitized logs".

## Step 2: charts (tests first) — `repopilot_eval/charts.py`
- **SVG drawn by our own code** (standard library, one scale per chart), written to
  `docs/results/`.
- **The charts:**
  1. **Outcomes:** a 9-task × 2-arm grid, resolved or not, with t02 marked.
  2. **Paired per-task differences:** kit vs vanilla per task, for turns, computed cost and wall
     time.
  3. **Kit usage per kit run:** the skill and each tool by task.
  4. **Retrieval:** recall@5 and MRR@10 per mode, with BM25 marked as chosen.
- **For Word:** PNGs at 2× from headless Edge (`--screenshot`), written to `.work/`.
- **Tests:** labels and ticks only at values the data reaches, every shape filled, and the
  output byte-stable.

## Step 3: the write-up, a Word file
**Source:** `docs/writeup/WRITEUP.md`.
- **The prose is my draft,** from the DEVLOG, ADRs, plans and verified facts.
- **Every number in it comes from `results.json`** through `{{key}}` placeholders. A key that
  doesn't exist fails the build.
- **The results tables** are generated from the same file.

**The sections:**
1. **Exec summary,** with the results stated as they are.
2. **The problem and RepoPilot:** what the kit is, and why a kit should measure its own value.
3. **How it was built with Claude Code:**
   - plan mode and Tomer's approvals;
   - the ADRs, the DEVLOG and the verified facts;
   - who decided what.
4. **Prompts and iterations:** 5–7 key prompts, verbatim from the DEVLOG, with what followed.
   For example: the pilot's headroom rule, the decisions on v2, and the narrative check on the
   results.
5. **The evaluation:**
   - pre-registration;
   - the frozen tasks and the leak lint;
   - the isolation recipe and the audit;
   - the frozen grader;
   - amendment v2;
   - the arm-equivalence check.
6. **Results:**
   - H1, the paired outcomes and the t02 analysis;
   - H2, with the charts;
   - kit usage;
   - the retrieval eval;
   - the smoke tests, including the product route and `plugin eval`.
7. **Verifying AI output, a reflection.** Cases from the DEVLOG:
   - the stream-json output undercount;
   - the skill-text false positive in the audit;
   - the wrong verified fact;
   - my wrong t02 claim, caught before commit;
   - the narrative over-claim, flagged before writing;
   - the unapproved model download.
8. **Testing strategy:**
   - **what's tested:** unit, integration, the fake-`claude` end-to-end run, hygiene, metrics
     recomputed from transcripts, and the frozen-file hashes;
   - **what isn't, and why;**
   - **a bug the tests caught,** and one they missed: synthetic streams passed while real data
     exposed the undercount.
9. **Threats to validity and limitations:** the pre-registered ones, plus what was observed.
10. **Future work:**
    - cutting the kit's overhead on simple tasks;
    - a Python launcher that works without `REPOPILOT_PYTHON`;
    - the full Q&A eval with judge validation;
    - more tasks and runs;
    - a newer Claude Code.
- **Appendix:** how to reproduce, and a repository map.
- **A line on authorship:** drafted by Claude Code from the project's records, reviewed and edited
  by Tomer.

**The build** (`writeup.py`, CLI `writeup`):
1. Fill in the placeholders and generated sections, giving `.work/writeup/WRITEUP.md`.
2. `pandoc` 1.19 makes the `.docx`, using a reference docx for fonts and headings and the PNG
   charts.
3. **A Word COM pass** (a PowerShell script):
   - apply one table style to every table;
   - update the table of contents;
   - set the title and author;
   - save `docs/writeup/RepoPilot-writeup-draft.docx`.
4. **Checks:**
   - no placeholder is left;
   - the docx's XML holds no profile paths;
   - Word exports a PDF to `.work/`, and I read its pages to check the layout.
- **The draft's name ends in `-draft`.** Tomer saves his edited copy under another name, so a
  rebuild never overwrites his edits.

## Step 4: the share page (an Artifact, private)
- **The type:** the quickstart's Dashboard type ("every number shows where it came from"), filled
  from `results.json`. If its instructions don't fit a scroll story with method and caveats, a
  plain page.
- **Content:**
  - the question;
  - the headline results, each with its caveat next to it;
  - the charts and the per-task table;
  - the method in brief, the threats, and future work;
  - each number's source path;
  - "Built by Tomer Shulman with Claude Code".
- **What's left out:** no profile paths, no keys, and no repository links, since the repo is
  local.
- **Sharing:** it starts private. Tomer gets the link and decides who sees it.

## Step 5: the demo runbook — `docs/DEMO.md`
- **Setup:** a netaddr checkout at a dev task's base, `REPOPILOT_PYTHON`, and
  `claude --plugin-dir <repo>/plugin`.
- **A 2–3 minute script, with the exact prompts:**
  1. an onboarding question with a cited answer: the `onboard` skill and the MCP tools;
  2. a dev-task fix in plan mode: `fix-issue`, `find_symbol`/`related_tests`, the tests, the
     reviewer agent;
  3. a commit with a planted fake key, which the guard blocks;
  4. the share page.
- **Dev tasks only,** with notes on what each step shows and how long it takes. It uses Tomer's
  own session quota when he records.

## Step 6: the records
- **`README.md`:** the status (complete), what was built, the results in one paragraph with
  their caveats, how to run it, and the new folders.
- **The DEVLOG entry,** this plan copied to `docs/plans/08-phase4-writeup.md`, and a commit
  (Tomer's identity, no remote). The `.docx` goes to Tomer with SendUserFile.

## Not in this plan
- **No agent runs,** and no downloads.
- **Publishing the repo:** it stays local, Tomer's call.
- **The demo recording itself:** Tomer records it.
- **The full Q&A eval:** that's Future Work.

## What I'm unsure about
- **pandoc 1.19 is from 2017.** I expect headings, lists, pipe tables and PNGs to convert well.
  If its docx falls short, the Word pass fixes the styling. If a whole feature fails, I'll report
  it and use Word's HTML import instead.
- **Word COM automation** can stall on a dialog. The script runs Word hidden, with alerts off and
  a timeout, and always quits it.
- **Edge's `--screenshot` sizing for SVG** is unverified. The fallback is for the Word pass to
  insert the SVGs, which Word 365 supports.
- **The arm-equivalence check may find a difference** nobody expected. If so, I report it before
  any write-up.
- **The Dashboard type's data format** is unknown until it's created.

## Verification
- **Checks:** pytest (`-m "not network"`) is green, ruff and the format check are clean, and the
  hygiene tests pass.
- **Unit tests:**
  - the equivalence diff, on synthetic `init` events: kit-only differences pass, and any other
    fails;
  - `results.json` against the existing reports' numbers;
  - the charts' scales and labels;
  - placeholder filling, and a missing key failing;
  - the staleness check of `docs/results/`.
- **The equivalence check** runs over all 26 runs (18 test and 8 pilot), and the result is
  recorded.
- **The `.docx` opens in Word,** and its PDF export reads well page by page: the TOC, tables and
  charts in place. pandoc reads it back to Markdown with every section present.
- **The share page** renders in light and dark and at phone width, with one preview check.

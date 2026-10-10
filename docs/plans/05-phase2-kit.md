> **Status:** approved by Tomer on 2026-10-10. Written in plan mode and copied here verbatim.

# Phase 2: building the kit (MCP code-search server, prompts, skills)

## Context
- **Phase 1 is complete and verified.**
  - The task set is frozen as `tasks-v1`, and PROTOCOL v1 pre-registers the eval.
  - The isolation recipe (ADR-005) passed in my run and in Tomer's standalone-terminal rerun
    (`20261010-194746-a6dd4c`). Both variants passed there.
  - The rerun also reproduced a leak my runs inside the app couldn't: **claude.ai connectors**
    load in a plain terminal. The recipe closes it.
- **Phase 2 builds the kit itself:**
  - the `repo-knowledge` MCP server: hybrid retrieval over code, tests, docs and git history, plus
    `find_symbol`, `related_tests` and `get_conventions`;
  - the kit's prompts;
  - the plugin: skills, a reviewer subagent, session context, and the commit guard;
  - the retrieval eval that chooses the retrieval settings.
- **Constraints carried over from Phase 1:**
  - **ADR-005:**
    - the kit's MCP server goes through `--mcp-config`;
    - hooks use the shell form with `$REPOPILOT_PYTHON`;
    - both arms allow `mcp__repo-knowledge` and `Skill`;
    - dontAsk mode.
  - **PROTOCOL section 3:** no skill or subagent sets a `model` or `effort`.
  - **Who sees what:** the kit is built repo-agnostic and iterated on dev tasks only. Nothing is
    derived from test tasks.
  - **Approvals:** no agent run without Tomer's OK.
  - **The repository stays local.**

## Decided with Tomer (2026-10-10)
- **MCP server:** standard library only. A JSON-RPC stdio server like the smoke test's, which
  Claude Code 2.1.283 already accepted, with proper protocol-version negotiation. No `mcp` SDK.
- **Embeddings:** `fastembed` 0.8.1, the newest release at least 2 weeks old, checked at install
  time. Plus `BAAI/bge-small-en-v1.5` (67 MB). Both downloads are approved.
- **D1, the commit guard:** a Claude Code hook only, with no git pre-commit install.
- **Tool loading:** the kit's 4 MCP tools load up front (`_meta["anthropic/alwaysLoad"]`), with
  no ToolSearch step.

## What I verified
- **netaddr at master (`d340feab54`):**
  - 104 files: 20 source modules (225 KB, 403 classes and functions), 34 test files (205 tests),
    about 18 `.rst` docs (129 KB), and 811 commits;
  - **9 MB of registry data** (`oui.txt`, `iab.txt`, IANA XML), which must be skipped;
  - that gives roughly 1,500–2,000 chunks;
  - task bases look the same: 724 commits at t02's base.
- **Claude Code docs:**
  - a skill's `description` plus `when_to_use` is cut at 1,536 characters;
  - skills *can* set `model` and `effort`, so the kit must not;
  - plugin skills are named `/plugin:skill`;
  - MCP server instructions and tool descriptions are cut at 2,048 characters;
  - with tool search, only tool names and server instructions load up front, unless a tool sets
    `alwaysLoad`.
- **`fastembed`'s dependency tree:** numpy, onnxruntime, tokenizers, huggingface-hub, and others.

## Layout
```text
src/repopilot/              the kit's code (package "repopilot")
  index/   code.py (AST chunks), docs.py (rst/md sections), history.py (commits from HEAD),
           tests_map.py, conventions.py, store.py (index on disk, keyed by HEAD sha + config)
  search/  tokenize.py (code-aware), bm25.py, dense.py (optional fastembed), fuse.py (RRF, MMR,
           per-file cap), engine.py
  mcp_server.py   stdio JSON-RPC server "repo-knowledge"
  cli.py          python -m repopilot index | search | serve
plugin/                     the Claude Code plugin "repopilot"
  .claude-plugin/plugin.json, skills/{fix-issue,onboard,review}/SKILL.md, agents/reviewer.md,
  hooks/hooks.json, hooks/session_context.py, hooks/commit_guard.py, .mcp.json (product route)
eval/rag/golden-v1.yaml     the frozen retrieval golden set
src/repopilot_eval/rag.py   golden-set checks and the retrieval eval (CLI: golden-check, rag-eval)
```
- **Dependencies:** `fastembed` goes into an optional `dense` extra. The BM25 path stays
  standard-library only, so the kit works without the dense extra.
- **Tests and CI:** unit tests use a fake embedder, and the real model only runs in a `network`
  test, which CI already excludes.

## Components (tests first for everything deterministic)
1. **Indexers.**
   - **Code and tests:** one chunk per function, method and class, with exact 1-based line ranges
     including decorators. Each chunk records its qualified name, signature and docstring.
     Module docstrings get their own chunk. A file that won't parse falls back to line windows.
   - **Docs:** sections by heading (`.rst` underlines, `#` headings).
   - **History:** one chunk per commit **reachable from HEAD**: subject, body, paths and diffstat,
     without author emails. A unit test on the calc fixture proves that a base checkout's index
     contains no later commit.
   - **Skipped:** files over 256 KB, binaries and registry data.
   - **The index on disk:** a manifest, `chunks.jsonl` and optional `dense.npy`, stored *outside*
     the workspace (`.work/kit-index/<sha>/`).
2. **Retrieval.**
   - **BM25:** Okapi, with k1 = 1.2 and b = 0.75. The tokenizer splits snake_case, camelCase,
     dotted names and digits, and keeps the original token too.
   - **Dense:** bge-small vectors, compared by cosine similarity.
   - **Fusion:** RRF with k = 60, with optional MMR (λ = 0.7) and a per-file cap.
   - **Implementation:** all from the papers (ADR-003).
3. **The retrieval eval.**
   - **Metrics:** recall@5 and MRR@10, per configuration and per category. The configurations are
     BM25, dense, hybrid, and hybrid + MMR.
   - **Hits:** a hit is a chunk that overlaps a target's line range in the same file, or the
     target commit itself.
   - **Outcome:** an ADR records the winning configuration as the kit's default.
4. **The `repo-knowledge` MCP server.**
   - **Protocol:**
     - `initialize`: version negotiation, plus server `instructions` of at most 2,048 characters;
     - `tools/list`, with `alwaysLoad` set on each tool;
     - `tools/call` and `ping`;
     - JSON-RPC errors for anything else.
   - **Tools:**
     - `search(query, kinds?, k=8)`: ranked hits with `path:start-end` or `commit <sha>`
       citations and short snippets;
     - `find_symbol(name)`: definitions (location, signature, first docstring line), plus
       references from an AST scan, at most 50;
     - `related_tests(target)`: the test files and test ids that reference a path or symbol, with
       a ready `python -m pytest …` command;
     - `get_conventions()`: Python version, test command and config, test layout, style config,
       changelog and docs conventions. Read from files, deterministically.
   - **Index loading:** the server loads a prebuilt index, or builds BM25 in-process at startup.
     The query embedder loads lazily.
   - **Confinement:** every path is resolved under `--root`, and nothing outside it is read.
5. **Prompts.** Every text the kit puts in front of Claude is versioned in the repo:
   - the server instructions;
   - the tool descriptions;
   - the skill descriptions and bodies;
   - the session context;
   - the reviewer prompt.

   Rules:
   - **repo-agnostic:** no netaddr names;
   - **concise**, with the key use case first;
   - **checked by a "kit lint":** a test runs Block 3's leak lint over every kit text against
     every test task's solution material. It must report no errors and no warnings.
6. **The plugin `repopilot`.**
   - **`fix-issue` skill.** Its description triggers on "fix, resolve or debug a reported problem".
     The workflow it describes:
     1. restate the expected and the actual behaviour, then reproduce;
     2. locate the code with `search` and `find_symbol`;
     3. find the tests with `related_tests`;
     4. make a minimal fix;
     5. run the related tests, then the full suite;
     6. review the diff;
     7. don't commit unless asked.
   - **`onboard` skill:** a cited tour of the repository's structure, conventions, key modules
     and how to test it.
   - **`review` skill:** reviews the working-tree diff through the reviewer.
   - **`agents/reviewer.md`:** read-only. Tools: Read, Grep, Glob and the read-only
     repo-knowledge tools. No `model` or `effort`.
   - **The `SessionStart` hook** (shell form, `"${REPOPILOT_PYTHON:-python3}" …`) adds at most 10
     lines: the tools exist, the `fix-issue` workflow is available, and the detected test command.
   - **The commit guard** is a `PreToolUse` hook with `if: Bash(git commit *)`.
     - It scans the staged diff for secrets: AWS and GitHub-style tokens, private-key blocks, and
       assignment patterns, with an allowlist.
     - It runs the related tests within a time limit.
     - It fails closed: exit 2 on a secret, failing tests, a timeout or an error.
   - **`.mcp.json`:** the product route through `${REPOPILOT_PYTHON:-python3}`. The eval uses
     `--mcp-config` with an absolute command (ADR-005).
   - **Validation:** `claude plugin validate --strict` must pass.

## Order of work and stop points
1. **Golden set first** (about 1.5 h).
   - Record Tomer's rerun: DEVLOG, `harness-smoke.md`, and commit its results files.
   - Draft 25 questions at `d340feab54`: 10 code, 4 tests, 5 docs, 4 history, 2 conventions.
   - `golden-check` validates each one:
     - targets exist;
     - a symbol lies inside its line range;
     - a target SHA is an ancestor of the commit;
     - `git blame` of every target range is checked against the test-task fix commits. An
       overlap is flagged, and a target that *is* a test-task fix is an error.
   - **STOP: Tomer reviews.** Then freeze: the SHA-256 goes into a test and the DEVLOG, before
     any retriever code runs on the set.
2. **Indexers, BM25, RRF and the search engine, plus the eval harness;** run BM25 (about 2.5 h).
3. **Dense retrieval:** install `fastembed` 0.8.1 and fetch bge-small, then run hybrid and
   hybrid + MMR. An ADR records the chosen configuration (about 1.5 h).
4. **The MCP server and its tools,** plus `python -m repopilot index` and a stdio integration test
   on the calc fixture: every tool is called, and every citation resolves (about 2 h).
5. **The plugin** (skills, reviewer, hooks, guard), the kit lint, `plugin validate`, and a kit
   smoke test (about 2 h).
   - **The smoke test:** the `smoke` harness gains a real-kit session on a dev base.
     - The real plugin and MCP server load, and each tool answers.
     - `repopilot:fix-issue` is listed, and the session context arrives.
     - A planted fake key, staged by the harness, is blocked when Claude commits.
   - **Approving this plan is the OK for at most 2 Haiku sessions** (1, plus 1 rerun).
6. **Wrap-up:** ADRs, DEVLOG, and a local commit as Tomer, with no push (about 0.5 h).

**Cut line, in this order:** MMR; then `review` skill polish; then `onboard` polish. Dense
retrieval is dropped only if the eval shows it doesn't help. The golden-set freeze, the tests,
the kit lint and the DEVLOG are never cut.

**Moved to Phase 3:**
- the eval runner;
- the dev-task pilot that picks the model (D3), choosing an ID that Claude Code 2.1.283
  recognizes;
- PROTOCOL amendment v2, which adds the kit-setup step: the index is built before the session,
  outside the workspace, and doesn't count toward the 15-minute limit;
- iterating on dev tasks, and the `kit-v1` tag;
- the test runs;
- the `claude plugin eval` Q&A smoke test.

## Decisions to record (ADRs)
- **ADR-011, the kit's architecture:**
  - a standard-library MCP server with these 4 tools, loaded up front;
  - the prebuilt index kept outside the workspace;
  - a repo-agnostic prompt set and the kit lint;
  - the guard as a hook only (D1).
- **ADR-012, the golden set's rules and freeze:** written at master, with no question derived
  from a test task (blame-checked), and frozen before any retriever runs.
- **ADR-013, the retrieval configuration** the eval selects.

## What I'm unsure about
- **Dense retrieval on a repository this small:** whether it beats BM25. The eval decides, and
  "BM25 is enough" is an acceptable result.
- **Skill triggering:** whether the skills trigger in `-p` under PROTOCOL's fixed prompt.
  Phase 3's kit-usage metrics measure it; Phase 2 only makes the session context and descriptions
  clear.
- **The standard-library server:** it only covers the protocol subset Claude Code used in the
  smoke test. Negotiation and errors are tested, but newer protocol features are out of scope.
- **Indexing time with embeddings on this CPU:** measured in step 3. It's likely 10–60 s per
  base, and since it is prebuilt, it doesn't count against a run.
- **`alwaysLoad` in 2.1.283:** the kit smoke test confirms whether the tools load up front.
- **The plugin's own `.mcp.json` route,** which matters for the product: it's only checked by
  hand, if time allows.

## Verification
- `.venv\Scripts\pytest.exe` passes, ruff and the format check are clean, and the manifest and
  hygiene tests are green.
- `golden-check` is clean, or every flag has Tomer's decision, and the golden set's hash test is
  green.
- `rag-eval` prints recall@5 and MRR per configuration, and the chosen configuration is in
  ADR-013.
- The MCP integration test calls every tool against the calc fixture, and the citations resolve.
  `python -m repopilot index` on a dev-task base reports its chunk counts and build time.
- `claude plugin validate --strict plugin` passes, and the kit lint is clean.
- The kit smoke test: the plugin, its skills, the session context and all 4 tools work, and the
  guard blocks the planted key.
- Only Tomer's identity appears in `git log`, and there is no remote.

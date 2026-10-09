> **Provenance:** the draft plan from the earlier planning session (2026-10-09), copied
> from Claude Code's plan-mode folder, where that session saved it. One sentence that
> pointed to code in a different, unrelated project was replaced with
> "[removed: referred to a different project]", and the Context section's first paragraph was shortened. The critical review of this draft and the
> approved Phase 1 plan are in [01-phase1-plan.md](01-phase1-plan.md).

# RepoPilot — plan

## Context

The goal is a project **built with Claude Code** that is itself an internal AI tool for engineers: the kind of tool used to evaluate and roll out AI dev tools and to write best practices. It should *measure* its own value, and it is presented in a write-up: exec summary, prompts and iterations, critical reflection on verifying AI output, testing strategy (what is tested, what is not and why, a bug the tests caught or missed), and ideally a demo.

**RepoPilot** is a Claude Code kit that you drop into any repository. It turns Claude Code into an engineer who knows the codebase, its history and the team's conventions. It is delivered as a Claude Code **plugin**: an MCP "repo knowledge" server with RAG over code, docs and git history; skills; a reviewer subagent; and guardrail hooks. It comes with an **eval harness** that proves (or disproves) that the kit helps.

Decisions already made in conversation: the kit is generic, but the demo and eval target is a networking repo. FabricPilot (a network-ops digital twin) was rejected because Tomer couldn't defend deep networking questions and it wouldn't transfer to other projects. Tomer is on Claude **Pro**, so eval runs must be frugal.

**Outcome:** a public repo, an eval results page with a live link, a 2–3 minute demo video, and the PDF.

## Target repo (verified)

**netaddr/netaddr**: pure Python, 811 commits, pytest suite inside `netaddr/tests/`, `pyproject.toml` since 2024-01. Its bug-fix commits are small and surgical and touch source plus tests. That makes them ideal SWE-bench-style tasks. Candidates checked via the GitHub API:

| commit | fix | src | tests |
|---|---|---|---|
| 75dfc480c0 | IPv6 parsing with ZEROFILL (#384) | strategy/ipv4.py | +test_ip_v6, test_ipv4_strategy |
| 2c89b344a8 | NOHOST flag on IPNetwork copy ctor (#375) | ip/\_\_init\_\_.py | +test_ip_v4 |
| 47a63be558 | IPNetwork in IPRange false negatives | ip/\_\_init\_\_.py | +test_ip_ranges |
| c6996d82c5 | EUI dialect on copy-construction (#364) | eui/\_\_init\_\_.py | +test_eui |
| 5c64b69bd2 | IPNetwork slicing edge cases | ip/\_\_init\_\_.py | +test_ip_v4 |
| 445c3141eb | empty string to valid_ipv4/6 (#361) | strategy/ipv4,ipv6 | +strategy tests |
| bf36065b72 | valid_ipN TypeError on non-str (#371) | strategy/ipv4,ipv6 | +strategy tests |
| 3644adaa75 / cd351598e5 / d2f5d054c4 | further candidates | — | to verify |

Rule: use only commits after the 2024-01-03 pyproject migration, so one Python 3.12 environment runs every task. Skip commits that *remove* tests (for example 10ac74778c).

## Architecture

```
Claude Code ── plugin: repopilot/
   ├─ skills/   onboard · fix-issue · review
   ├─ agents/   reviewer.md          (read-only subagent, runs before commit)
   ├─ hooks/    pre-commit guard     (secret scan + related tests; exit 2 blocks)
   └─ .mcp.json → MCP server "repo-knowledge" (Python, FastMCP, stdio)
                    ├─ search_code / search_docs / search_history   (hybrid RAG)
                    ├─ find_symbol (AST index: definition + references)
                    ├─ related_tests(path)
                    └─ get_conventions()
                 index: <repo>/.repopilot/index.sqlite (+ vectors.npy), built per checkout
```

- **Indexing:** code is chunked by AST (function and class, with exact line ranges); docs by heading; history as one chunk per commit (message, files, diffstat). The history index contains **only ancestors of the checked-out HEAD**, so there is no leakage of the fix commit into eval tasks. A unit test enforces this.
- **Retrieval:** BM25 plus dense embeddings, merged with RRF, then MMR with a per-file cap. [removed: referred to a different project] Embeddings come from a small CPU model via `fastembed` (for example bge-small-en-v1.5). bge-m3 on Ollama was measured far too slow on this laptop (about 9 s per chunk). The model is a config value, chosen by the RAG eval.
- **Conventions:** auto-extracted from `pyproject.toml`/ruff config, `pytest.ini`, test layout and commit-message style into `.repopilot/conventions.md`. The file is human-editable.
- **Skills:**
  - `fix-issue`: reproduce with a failing test, locate the code via MCP, make a minimal fix, run the related tests and then the full suite, ask the reviewer subagent, then commit.
  - `onboard`: answer questions about the repo with mandatory `file:line` or commit-sha citations, and say "not found" instead of guessing.
  - `review`: check a diff against the conventions and report structured findings.
- **Hooks:** PreToolUse on Bash. When the command contains `git commit`, scan the staged diff for secrets and run the related tests. If either fails, exit 2 with a reason for Claude.

## Project layout (`C:\repopilot`)

```
CLAUDE.md                  project rules for building RepoPilot itself
pyproject.toml             py3.12, deps: mcp, fastembed, rank-bm25, numpy, pytest
src/repopilot/             indexer/ (code, docs, history), retrieval.py, conventions.py,
                           mcp_server.py, cli.py (`repopilot index <repo>`)
plugin/                    .claude-plugin/plugin.json, skills/, agents/, hooks/, .mcp.json
eval/                      tasks/*.yaml, mine_tasks.py, run_eval.py, grade.py,
                           rag/ (golden_qa.yaml, run_rag_eval.py), judge/, report/build_report.py
tests/                     unit + integration (tiny fixture git repo built in a test fixture)
docs/                      DEVLOG.md, decisions.md, plans/, playbook.md (team rollout guide)
.github/workflows/ci.yml   pytest on ubuntu + windows, py3.12
```

## Eval design

1. **Agent eval (headline numbers).** 8–10 netaddr tasks. Each task YAML holds the base commit (the fix's parent), an issue text written as a *symptom*, not a solution (Tomer reviews each one for leakage), the hidden test files from the fix commit, and the FAIL_TO_PASS and PASS_TO_PASS test ids.
   - Per run: `git worktree` at the base commit, then `claude -p` headless with `--model sonnet`, `--output-format stream-json --verbose`, `--strict-mcp-config`, `--permission-mode acceptEdits`, `--allowedTools` (pytest, git, read/edit) and `--permission-prompts none` (anything else is auto-denied). The kit arm additionally gets `--plugin-dir plugin --mcp-config …`. There is a wall-clock timeout of 15 minutes.
   - Grading: copy in the hidden tests and run FAIL_TO_PASS and PASS_TO_PASS. A task is resolved only if both groups pass. Secondary metrics come from stream-json: turns, tokens, wall time and files read.
   - **Arm-equivalence check before scoring:** diff the stream-json `init` events of both arms. Only the plugin, its skills/agents and the MCP server may differ.
   - Budget: 1 repeat × 2 arms × about 10 tasks is about 20 runs, run at night across Pro usage windows. A second repeat only if quota allows. Fallback is about $15 of API credit, decided in phase 3.
2. **RAG eval (deterministic, free).** About 20 golden questions about netaddr, with expected file or commit (drafted with Claude, *each verified by Tomer against the code*). Report recall@5 and MRR for BM25-only, dense-only and hybrid(+MMR). This picks the embedding model and fusion settings.
3. **Answer quality and LLM-as-judge.** About 12 `onboard` answers, graded by a Haiku judge (`claude -p --model haiku --json-schema …`) against the reference answer, plus a deterministic citation check (the cited file:line exists and contains the symbol). **The judge is validated**: Tomer grades the same answers by hand, and we report agreement and every disagreement.

## Testing strategy (feeds the PDF section directly)

- **Unit:** AST chunk boundaries and line numbers; history indexer (ancestors only); RRF/MMR math and per-file cap; secret scanner (true and false positives); hook decision logic (hook JSON in, allow/block out); task YAML validation; pytest result parsing in the grader; stream-json metrics parser.
- **Integration:** spawn the MCP server over stdio with the MCP Python client against a fixture repo, call every tool, and assert citations resolve.
- **Golden outputs:** fixture-repo queries map to expected top results.
- **Eval:** the agent and RAG evals above. Manual checks for the demo flows.
- **Deliberately not tested** (to state in the PDF): model contamination (netaddr is likely in training data, so absolute scores are inflated, though both arms are equally affected); statistical significance with n≈10; the hook's coverage of every commit path (for example `git commit` run via an alias); behaviour on very large repos.

## Schedule (cut lines marked)

- **Phase 1:** scaffold, CLAUDE.md, CI. Clone netaddr, mine and verify tasks (with deterministic grading working on a hand-applied fix *before* any agent runs). Indexers and retrieval with unit tests. Draft the RAG golden set.
- **Phase 2:** MCP server with integration test, plugin (skills, reviewer agent, hook). Manual runs in Claude Code on netaddr, then iterate the skills on what fails. Run the RAG eval.
- **Phase 3:** eval runner, arm-equivalence check, overnight runs; judge plus Tomer's manual grades; `build_report.py`, then publish the results page as an Artifact (live link).
- **Phase 4:** record the demo (Win+Alt+R or OBS): onboarding Q&A with citations, a fix-issue flow with plan mode, MCP calls, the reviewer, and the hook blocking a planted secret, then the results page. Write the PDF from DEVLOG plus the session transcripts, rendered from HTML to PDF.
- **Cut first if late:** second eval repeat, LLM judge, `review` skill, Windows CI leg, `playbook.md`. **Never cut:** the deterministic grader, the arm-equivalence check, the DEVLOG.

## Risks

- **Hooks and plugin on Windows:** hook command shell and `${CLAUDE_PLUGIN_ROOT}` expansion. Verify with a trivial hook at the start of phase 2 before building logic.
- **Pro quota:** keep runs on Sonnet and small. A judge on Haiku. Never block daytime development on eval runs.
- **Noise:** one run per arm with n≈10 is noisy. Report per-task outcomes and secondary metrics, not just one percentage, and say so.
- **Issue-text leakage:** Tomer reviews every task statement; the commit message is never used verbatim.

## Process evidence (the PDF's "prompts and iterations")

- Build in a session rooted at `C:\repopilot`. Each component starts in plan mode, and the approved plans are copied to `docs/plans/`.
- Tomer writes the key prompts; Claude critiques drafts when asked (and the PDF says so).
- `docs/DEVLOG.md` gets one entry per work block: prompt, what Claude produced, what was wrong, how it was caught, and the decision.
- This planning session (project choice, FabricPilot rejection, scope cuts) is itself evidence for "framing the problem".

## Verification (end to end)

1. `py -3.12 -m pytest` passes locally, and CI is green.
2. `repopilot index <netaddr worktree>` builds an index. The MCP integration test calls every tool and the citations resolve.
3. For each task: the base commit plus hidden tests fails FAIL_TO_PASS, and the base commit plus the real fix passes both groups. This validates the grader before any agent run.
4. In a fresh Claude Code session in a netaddr worktree with `--plugin-dir`: the skills are listed, the MCP tools respond, and a commit with a planted fake key is blocked by the hook.
5. The arm-equivalence diff shows only kit differences. Eval and report numbers reproduce from saved stream-json files.

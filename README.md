# RepoPilot

A Claude Code kit that a team drops into a repository so Claude Code works like an engineer who
already knows the codebase, its history and the team's conventions. It comes with the evals
that show whether it actually helps.

> **Status:** under construction (phase 1). The bug-fix eval's task set is frozen
> as `tasks-v1`, with a pre-registered [protocol](eval/PROTOCOL.md). See the
> [Phase 1 plan](docs/plans/01-phase1-plan.md) and the [development log](docs/DEVLOG.md).

## What's planned
- **`repo-knowledge` MCP server:** hybrid retrieval (BM25 plus embeddings, fused with RRF) over
  code (AST chunks with exact line ranges), docs and git history, plus `find_symbol`,
  `related_tests` and `get_conventions`.
- **Claude Code plugin:** `onboard`, `fix-issue` and `review` skills, a read-only reviewer
  subagent, and a commit guard that blocks commits containing secrets or failing tests.
- **Evals:**
  - a SWE-bench-style bug-fix eval on real [netaddr](https://github.com/netaddr/netaddr) fixes,
    graded with the fixes' own hidden tests, comparing vanilla Claude Code with Claude Code
    plus RepoPilot, run headless;
  - a retrieval eval (recall@5 and MRR) on a golden question set;
  - an onboarding Q&A eval scored by an LLM judge that is validated against manual grades.

## Development setup (Windows)
```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\pytest.exe
```
On Linux or macOS, create the venv with Python 3.12 and use `.venv/bin/` instead.

## Repository layout
| Path | Contents |
|---|---|
| `src/repopilot/` | the kit (from Phase 2) |
| `src/repopilot_eval/` | eval harness: task builder, grader, runners |
| `tests/` | unit and integration tests |
| `eval/` | bug-fix eval: frozen tasks, test environment pins, [protocol](eval/PROTOCOL.md) |
| `docs/plans/` | approved plans, one per component |
| `docs/DEVLOG.md` | prompts, what was built, what went wrong, decisions |
| `docs/decisions.md` | architecture decision records |

## License
MIT. See [LICENSE](LICENSE).

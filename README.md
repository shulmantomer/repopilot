# RepoPilot

A Claude Code kit that a team drops into a repository so Claude Code works like an engineer who
already knows the codebase, its history and the team's conventions. It comes with the evals
that test whether it actually helps.

> **Status:** a proof of concept, evaluated under a pre-registered
> protocol on one repository (netaddr), 9 bug fixes and one run per task in each arm. It shows
> the mechanism and the evaluation method; measuring the effect needs repeated runs, more bugs
> and other benchmarks. The write-up is
> [docs/writeup/RepoPilot-writeup.docx](docs/writeup/RepoPilot-writeup.docx), built from
> `WRITEUP.md`; every number in it comes from
> [docs/results/results.json](docs/results/results.json).

## What's in it
- **The `repo-knowledge` MCP server** (`src/repopilot/`, standard-library Python): BM25 search
  over code chunks with exact line ranges, tests, docs, configs and the git history reachable
  from HEAD, plus `find_symbol`, `related_tests` and `get_conventions`. Answers cite
  `path:lines` or commits.
- **The plugin** (`plugin/`, tagged `kit-v1`): the `fix-issue`, `onboard` and `review` skills, a
  read-only reviewer agent, a session-context hook, and a commit guard that blocks commits
  containing secrets or failing related tests.
- **The evals** (`src/repopilot_eval/`, `eval/`):
  - a SWE-bench-style bug-fix eval on real [netaddr](https://github.com/netaddr/netaddr) fixes,
    graded by the fixes' own hidden tests, with vanilla Claude Code against Claude Code plus
    RepoPilot, run headless under an isolation recipe ([protocol](eval/PROTOCOL.md));
  - a retrieval eval (recall@5, MRR@10) on a frozen golden question set;
  - smoke tests for isolation, the kit over both MCP routes, and `claude plugin eval`.

## Results, in brief
On 9 test tasks with one run per arm (Claude Code 2.1.283, `claude-haiku-5-5`):
- **More tasks resolved with the kit: holds in this sample, by one task.** The kit resolved 9 of
  9 and vanilla 8 of 9. The difference is t02, where the hidden tests check functions that
  vanilla's reasonable fix left unchanged.
- **Cheaper and better aimed with the kit: rejected.** The kit took more turns, money and time in
  every task.
- **Retrieval:** BM25 is the default (ADR-013). Hybrid search found one more golden answer, not
  the two the rule required, and its embeddings took over eleven minutes to build on this laptop,
  against under two seconds for BM25's index.
- **Checks:** every run's audit is clean, and the two arms' sessions differ only by the kit.

The details, caveats and charts are in the write-up and [docs/results/](docs/results/).

## Development setup (Windows)
```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\pytest.exe -m "not network"
```
On Linux or macOS, create the venv with Python 3.12 and use `.venv/bin/` instead.

## Rebuilding the results and the write-up
```powershell
.venv\Scripts\python.exe -m repopilot_eval final-report
.venv\Scripts\python.exe -m repopilot_eval writeup
```
- `final-report` rebuilds `docs/results/` (`results.json`, the charts, the share page's datasets)
  from the committed runs, and reruns the arm-equivalence check. A test checks that the committed
  files match a rebuild.
- `writeup` builds the Word document with pandoc and Microsoft Word. It won't overwrite a copy
  edited since its last build.
- `rag-bench` times the kit's BM25 index and queries on the machine it runs on.
- New agent runs (`eval-run`, `kit-smoke`, `qa-smoke`) need the pinned Claude Code and an
  explicit OK; see [CLAUDE.md](CLAUDE.md).

## Repository layout
| Path | Contents |
|---|---|
| `src/repopilot/` | the kit's MCP server, indexers and retrieval |
| `plugin/` | the Claude Code plugin: skills, the reviewer agent, the hooks, `.mcp.json` |
| `src/repopilot_eval/` | the eval harness: task builder, grader, runner, audit, metrics, analysis, write-up |
| `tests/` | unit and integration tests |
| `eval/` | the frozen tasks, the [protocol](eval/PROTOCOL.md), every run, the golden set, the smoke tests |
| `docs/results/` | `results.json`, the charts and the share page's datasets |
| `docs/writeup/` | the write-up's source and its Word draft |
| `docs/DEMO.md` | a runbook for recording the demo |
| `docs/plans/` | approved plans, one per component |
| `docs/DEVLOG.md` | prompts, what was built, what went wrong, decisions |
| `docs/decisions.md` | architecture decision records |

## License
MIT. See [LICENSE](LICENSE).

# RepoPilot

[![CI](https://github.com/shulmantomer/repopilot/actions/workflows/ci.yml/badge.svg)](https://github.com/shulmantomer/repopilot/actions/workflows/ci.yml)

A Claude Code kit that gives Claude a working knowledge of a Python repository: where things are,
how the code is tested, what its history says and which conventions the project follows. It
ships with the evals that test whether it actually helps, and reports what they found, including
where it didn't.

## What's in the kit
- **A `repo-knowledge` MCP server** (`src/repopilot/`, standard-library Python plus PyYAML). It
  indexes the code, tests, docs, configs and git history when it starts, in about a second on a
  repository of netaddr's size, and offers four tools:
  - `search`: ranked BM25 search over all of it, each hit cited as `path:lines` or a commit;
  - `find_symbol`: where a function, class, method or constant is defined, and the lines that use
    it;
  - `related_tests`: the tests that exercise a file or symbol, with a ready pytest command;
  - `get_conventions`: how the project runs its tests, its Python versions, style settings and
    changelog format.
- **A Claude Code plugin** (`plugin/`):
  - three skills: `onboard` (a cited tour of the repository), `fix-issue` (reproduce, find the
    cause, fix, run the related tests) and `review` (bugs, missing tests, broken conventions);
  - a read-only reviewer agent;
  - a session-context hook, and a commit guard that blocks commits that add secrets or fail the
    related tests.

## Quick start
Requires Python 3.12 and Claude Code. On Windows:

```powershell
git clone https://github.com/shulmantomer/repopilot
cd repopilot
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
$env:REPOPILOT_PYTHON = "$PWD\.venv\Scripts\python.exe"

cd <your-repository>
claude --plugin-dir <path-to-repopilot>\plugin
```

On Linux or macOS, create the venv with `python3.12 -m venv .venv`, install with
`.venv/bin/python -m pip install -e .`, and `export REPOPILOT_PYTHON=$PWD/.venv/bin/python`.

In Claude Code, `/mcp` should show `plugin:repopilot:repo-knowledge` as connected. Then try:
- *"I'm new to this repository. Give me a short tour: what it does, how it's laid out, and how to
  run its tests."*
- paste an issue's text and ask Claude to fix it;
- *"Ask the reviewer agent to review the diff."*

Annotated screenshots of these steps on netaddr are in
[docs/writeup/demo/](docs/writeup/demo/).

## Does it help? What the evals found
The main eval is SWE-bench-style: real bug fixes mined from a repository's history, reverted, and
graded by the fix's own hidden tests. Each task runs headless (`claude -p`) in two arms, plain
Claude Code ("vanilla") and Claude Code with the kit, under an isolation recipe that keeps
everything else equal. Each protocol was written and frozen before the runs it governs
([v1](eval/PROTOCOL.md), [repeated rounds](eval/PROTOCOL-rounds.md), [v2](eval/PROTOCOL-v2.md)).

All runs used Claude Code 2.1.283 and `claude-haiku-5-5`, three runs per task in each arm.

| Repository | Source lines | Tasks | Resolved runs, kit vs vanilla | Median turns per run, kit vs vanilla |
|---|---|---|---|---|
| [netaddr](https://github.com/netaddr/netaddr) | 7k | 9 | 27/27 vs 24/27 (p = 0.5) | 14 vs 8 |
| [astroid](https://github.com/pylint-dev/astroid) | 31k | 6 | 17/18 vs 17/18 (p = 1.0) | 14.5 vs 9.5 |
| [mypy](https://github.com/python/mypy) | 116k | 6 | 10/18 vs 15/18 (p = 0.25) | 17 vs 17.5 |

p is a sign-flip test over tasks. With 6–9 tasks, only a large and consistent effect could reach
significance.

What the data supports:
- **No evidence that the kit fixes more bugs.** On netaddr and astroid the arms are level or
  close. Two of vanilla's three netaddr misses were runs the audit disqualified, not wrong fixes;
  by the hidden tests alone it was 27 against 26.
- **On netaddr, the kit costs more:** more turns, tokens and money in all 9 tasks (p = 0.02 after
  Holm's correction). On astroid it took more turns in 5 of 6 tasks, and on mypy the costs were
  mixed; neither is significant.
- **On mypy, the kit resolved fewer, and the runs show why.** The eval's command allowlist denied
  the `mypy` command the issue texts suggest, in both arms. Vanilla carried on and fixed the code
  by reading it. The kit's `fix-issue` workflow starts by reproducing the bug; unable to, the
  agent stopped with an empty patch in 5 of the 18 kit runs. That is a finding about the
  workflow, which should carry on without a reproduction, and about the allowlist, which hurt the
  arm that depends on running things. Neither was changed mid-eval: the protocol forbids tuning on
  test tasks.
- **Single runs mislead.** On netaddr, each round alone gave 9 against 8, but from different
  tasks.
- **Retrieval:** on a frozen golden question set, plain BM25 stayed the default. Hybrid search with
  embeddings found one more answer, short of the two the pre-registered rule required, and its
  index took over eleven minutes to build on a laptop without a GPU, against under two seconds
  for BM25.
- **The runs are clean:** 124 of the 126 runs passed the audit: every astroid and mypy run, and 52
  of netaddr's 54.

![Resolved per run, task and arm on netaddr, over three rounds](docs/results/fig-outcomes.svg)

*netaddr, three rounds: each cell is one run, resolved or not, for the kit and vanilla.*

The full analysis of netaddr, with the method, the caveats and more charts, is in the write-up
([Word](docs/writeup/RepoPilot-writeup.docx), source in [WRITEUP.md](docs/writeup/WRITEUP.md));
every number in it comes from [docs/results/results.json](docs/results/results.json). astroid's
and mypy's analyses are in `eval/runs/astroid-summary.json`, `eval/runs/mypy-summary.json` and
[the dev log](docs/DEVLOG.md).

## Limitations
- **Small samples:** 21 tasks across three repositories, three runs each. The evals can detect a
  large effect, not a modest one.
- **One model and one Claude Code version:** Haiku 5.5 on Claude Code 2.1.283. A stronger model
  may use the kit differently.
- **The question about size is open.** Eval v2 asks whether the kit helps more as repositories
  grow. That needs its third rung, sympy (528k lines), which is planned but not yet run.
- **Built and tested on Windows 10.** CI runs the test suite on Windows and Ubuntu; the eval runs
  were recorded on Windows.

## Development
```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\pytest.exe -m "not network"
```

Rebuilding the results and the write-up:
```powershell
.venv\Scripts\python.exe -m repopilot_eval final-report
.venv\Scripts\python.exe -m repopilot_eval writeup
```
- `final-report` rebuilds `docs/results/` from the committed runs and reruns the arm-equivalence
  check. A test checks that the committed files match a rebuild.
- `writeup` builds the Word document with pandoc and Microsoft Word, and won't overwrite a copy
  edited since its last build.
- `rag-bench` times the BM25 index and queries on the machine it runs on.
- New agent runs (`eval-run`, `kit-smoke`, `qa-smoke`) call Claude Code headless, need its pinned
  version (2.1.283), and use your plan's quota or API credit.

## Repository layout
| Path | Contents |
|---|---|
| `src/repopilot/` | the kit's MCP server, indexers and retrieval |
| `plugin/` | the Claude Code plugin: skills, the reviewer agent, the hooks, `.mcp.json` |
| `src/repopilot_eval/` | the eval harness: task builder, grader, runner, audit, metrics, analysis, write-up |
| `tests/` | unit and integration tests |
| `eval/` | the frozen tasks per repository, the protocols, every run, the golden set, the smoke tests |
| `docs/results/` | `results.json` and the charts |
| `docs/writeup/` | the write-up's source, its Word document and the demo screenshots |
| `docs/plans/` | the approved plan for each component |
| `docs/DEVLOG.md` | the prompts, what was built, what went wrong, and why |
| `docs/decisions.md` | architecture decision records |

RepoPilot was built with Claude Code; [the dev log](docs/DEVLOG.md) records the prompts and the
iterations.

## License
MIT. See [LICENSE](LICENSE).

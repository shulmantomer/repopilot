# kit-v1.1: the kit at sympy's scale, and mypy's data-driven tests

## Context
Eval v2 (`docs/plans/10-eval-v2-size-ladder.md`, ADR-020) runs the kit on astroid (31k source
lines), mypy (116k) and sympy (528k). Measured on 2026-11-03 at each repo's HEAD, with no other
load, `kit-v1` is too slow above astroid's size:

| | astroid | mypy | sympy |
|---|---|---|---|
| index build (before the clock) | 2 s | 4 s | 37 s |
| engine load (at server start) | 2 s | 14 s | **53 s** |
| `find_symbol`, first / second call | 2 / 1.4 s | **10 / 6 s** | **69 / 27 s** |
| `related_tests` | 0.6 s | 1.7 s | **14 s** |

- **Where the time goes** (cProfile on sympy):
  - **The engine load** is BM25 tokenizing all 105k chunks again at every server start.
  - **`find_symbol` and `related_tests`** run `ast.parse` and then `ast.walk` on every Python file
    (1,608 in sympy), on every call. The mtime cache only saves the parse.
- **The mypy gap:** mypy's tests are mostly 11,440 `[case name]` sections in 163
  `test-data/unit/*.test` files. The kit skips `.test` files, so `search` can't find a case and
  `related_tests` finds nothing (99 characters on `mypy/checker.py`).

**Tomer's decisions (2026-11-03):**
- Build `kit-v1.1` before any eval v2 run, so all three repos run on the same kit.
- It covers speed, plus mypy's data-driven tests.

## Rules for this change
- **Speed changes keep every tool's output byte-identical to `kit-v1`.** Only the mypy feature
  may change outputs, and only in a repo that has `[case` files.
- **The kit is iterated on dev tasks and repo HEADs only,** never on test tasks (CLAUDE.md).
  `kit-lint` must pass against the test tasks of netaddr and astroid.
- **Unit tests come first** for each new deterministic piece.

## 1. Engine load: BM25 statistics saved at index time
- **What `python -m repopilot index` writes:** `index/store.py` `build_index` and `save_index`
  also tokenize every chunk once and save the BM25 data next to `chunks.jsonl`. That data is
  the per-chunk lengths and the postings, as compact JSON or `array` blobs (standard library
  only).
- **Loading:** `BM25` gets a constructor that takes the saved statistics; `SearchEngine` uses it
  when the index has them, and tokenizes as before otherwise.
- **Index format:** `FORMAT` goes from 1 to 2. `load_index` keeps reading format 1.
- **This happens before the clock:** the runner already builds the index before the session
  starts (`runner.prepare_run` calls `build_kit_index`), so the extra build time costs no run
  time.
- **Target:** the engine is ready in ≤ 5 s on sympy.

## 2. `find_symbol` and `related_tests`: one pass per file, cached and saved
- **One pass per file:** new per-file facts in `symbols.py`, computed in a single walk:
  - the definitions (as `definitions()` returns them today);
  - name → lines tables for the three reference forms `references()` matches: a loaded
    `Name`, an `Attribute`, and an import `alias`;
  - for test files, each pytest-collected test function's used names (`related.used_names`).
- **How the tools use them:**
  - `references()`, `find_definitions()` and `find_related()` read the facts instead of walking
    the trees again.
  - The facts are cached by (mtime, size), like `parse()` today, so the tools still follow
    Claude's edits.
- **A text pre-filter, which is exact:**
  - A file can define or use `leaf` only if the string `leaf` appears in its text, so
    `find_symbol` skips the others before parsing.
  - The same applies to `related_tests` for a symbol.
  - A path target matches on any of the module's names, so it uses the saved facts instead.
- **Saved with the index:**
  - The index build writes each Python file's facts with its (mtime, size).
  - The server loads a file's facts on first need, and only while its stat still matches.
  - Edited and new files are parsed live, as now.
- **Target:** on sympy, `find_symbol` and `related_tests` each answer in ≤ 5 s on the first call,
  and ≤ 2 s after.

## 3. mypy-style data-driven tests (a behaviour change)
- **Recognized files:** `*.test` files under a `test-data`/`testdata` directory whose text has
  `[case name]` headers. `index/files.py` `classify` treats them as `test`.
- **Search:** each `[case name]` section becomes one `test` chunk, with exact line ranges, in a
  new chunker (`index/code.py`, or a new `index/cases.py`). Search hits then cite
  `test-data/unit/check-classes.test:120-135`.
- **`related_tests`:**
  - For a symbol or text target, it also lists the cases whose name or body contains it.
  - Each comes with a run command whose pytest node ID is
    `<suite module>::<SuiteClass>::<file>.test::<case>`. The suite comes from the test module
    whose `DataSuite` subclass collects that file. If that mapping can't be found statically,
    the fallback is `python -m pytest <test dir> -k <case>`.
  - Checked on mypy at HEAD: each command must run its case.
- **Tool texts:** the tool descriptions in `tools.py` get one clause about data-driven cases.
  They stay repo-agnostic, and `kit-lint` checks them.
- **No effect without `[case` files:** netaddr, astroid and sympy have none, so their outputs
  stay identical (checked in Verification).

## 4. Release
- **The version:** `repopilot.__version__` becomes 1.1.0.
- **ADR-021:** why v1.1 (the measurements above), what changed, and that netaddr's v1 results
  stay on `kit-v1`.
- **The tag:** annotated `kit-v1.1` on the commit, after Verification.
- **The records:** `docs/plans/11-kit-v1.1.md` (this plan) and a DEVLOG entry.
- **Next:** `PROTOCOL-v2` names `kit-v1.1` and its trees for all three repos.

## Critical files
- `src/repopilot/search/bm25.py`, `search/engine.py`: BM25 from saved statistics.
- `src/repopilot/index/store.py`: format 2, saved BM25 statistics and per-file facts.
- `src/repopilot/symbols.py`, `related.py`: the per-file facts, the pre-filter, and data-driven
  cases in `related_tests`.
- `src/repopilot/index/files.py`, `index/code.py` (or a new `index/cases.py`): `.test` cases.
- `src/repopilot/tools.py`: tool texts. `src/repopilot/__init__.py`: the version.
- `tests/`: unit tests for each piece, plus an equivalence test.

## Verification
- **Unit tests:**
  - BM25 from saved statistics scores exactly like BM25 from tokens.
  - The per-file facts give the same definitions and references as the old walk.
  - The pre-filter never drops a file that has a match.
  - The case chunker gets line ranges and node IDs right on a fixture `.test` file.
- **Equivalence with `kit-v1`:** a script runs `kit-v1` (a worktree at the tag) and HEAD on a
  fixed list of `search`, `find_symbol` and `related_tests` calls, and diffs the outputs.
  - Byte-identical on netaddr, astroid and sympy.
  - On mypy, the only differences are the new case hits.
  - The list is written before the comparison runs, from names in each repo; no test-task
    material.
- **Speed:** the benchmark from 2026-11-03 rerun on the three repos at the same commits, against
  the targets in sections 1 and 2.
- **mypy:** at HEAD, `search` finds a case by its error text, and each `related_tests` command
  runs its case under `.venv-mypy`.
- **The whole suite:** `.venv\Scripts\pytest.exe -m "not network"` and `ruff check .` pass, and
  `kit-lint` passes with both candidates files.
- **No agent runs** in this plan. The kit smoke test on an astroid dev task comes with
  PROTOCOL-v2, after Tomer's OK.

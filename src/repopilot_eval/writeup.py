"""Phase 4's write-up (plan: docs/plans/08-phase4-writeup.md): a Word draft from WRITEUP.md.

- **The source** is ``docs/writeup/WRITEUP.md``: prose drafted from the project's records. Every
  number in it is a ``{{key|format}}`` placeholder into ``docs/results/results.json``, and its
  tables and figures are generated (``{{table:...}}``, ``{{figure:name|caption}}``). An unknown
  key fails the build, so no number is typed by hand.
- **The build:**
  - the charts are turned into PNGs by headless Edge;
  - pandoc makes a ``.docx`` of the filled source;
  - a Word pass (``word_finish.ps1``) sets the page, fonts and table style, updates the table of
    contents, saves the draft and exports a PDF to ``.work`` to look at.
- **The draft's name ends in ``-draft``.** Tomer's edited copy lives under another name, so a
  rebuild never overwrites it.
"""

from __future__ import annotations

import re
import subprocess
import zipfile
from collections.abc import Callable
from pathlib import Path

from repopilot_eval import charts

SOURCE = Path("docs") / "writeup" / "WRITEUP.md"
DRAFT = Path("docs") / "writeup" / "RepoPilot-writeup-draft.docx"
WORK = Path(".work") / "writeup"
WORD_PASS = Path(__file__).with_name("word_finish.ps1")
FIGURE_WIDTH = "6.2in"
AUTHOR = "Tomer Shulman"

FORMATS: dict[str, Callable[[object], str]] = {
    "int": lambda v: f"{v:,.0f}",
    "num": lambda v: f"{v:g}",  # a count or a median of counts: 7, 6.5
    "k": lambda v: f"{round(v / 1000):,}K",
    "usd4": lambda v: f"${v:.4f}",
    "usd2": lambda v: f"${v:.2f}",
    "s1": lambda v: f"{v:.1f} s",
    "s0": lambda v: f"{v:.0f} s",
    "f2": lambda v: f"{v:.2f}",
    "f3": lambda v: f"{v:.3f}",
    "x0": lambda v: f"{v:.0f} times",
    "pct": lambda v: f"{v * 100:.0f}%",
    "tasks": lambda v: ", ".join(_short(task) for task in v),
    "short": lambda v: _short(v),
}
_PLACEHOLDER = re.compile(r"\{\{([^{}|]+)(?:\|([^{}]+))?\}\}")


def _short(task: str) -> str:
    return task.rsplit("-", 1)[-1]


def lookup(results: dict, key: str):
    node = results
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            raise KeyError(f"no {key} in results.json")
        node = node[part]
    return node


def _cell(value, fmt: str) -> str:
    return "–" if value is None else FORMATS[fmt](value)


def per_task(results: dict) -> str:
    test = results["bugfix"]["test"]
    rows = {(row["task"], row["arm"]): row for row in test["rows"]}
    lines = [
        "| Task | Kit | Vanilla | Turns (kit / vanilla) | Cost (kit / vanilla) "
        "| Wall time (kit / vanilla) | First edit in a fix file (kit / vanilla) |",
        "|---|---|---|---|---|---|---|",
    ]
    yes = {True: "yes", False: "no"}
    for task in test["tasks"]:
        kit, vanilla = rows[(task, "kit")], rows[(task, "vanilla")]
        lines.append(
            f"| {_short(task)} | {yes[kit['resolved']]} | {yes[vanilla['resolved']]} "
            f"| {kit['turns']} / {vanilla['turns']} "
            f"| {_cell(kit['cost_usd'], 'usd4')} / {_cell(vanilla['cost_usd'], 'usd4')} "
            f"| {_cell(kit['wall_time_s'], 's1')} / {_cell(vanilla['wall_time_s'], 's1')} "
            f"| {yes[kit['first_edit_in_fix_files']]} / "
            f"{yes[vanilla['first_edit_in_fix_files']]} |"
        )
    return "\n".join(lines) + "\n"


MEDIAN_ROWS = (
    ("turns", "Turns", "num"),
    ("api_requests", "API requests", "num"),
    ("total_tokens", "Tokens", "k"),
    ("cost_usd", "Cost at list prices", "usd4"),
    ("wall_time_s", "Wall time", "s1"),
    ("files_read_before_first_edit", "Files read before the first edit", "num"),
)


def medians(results: dict) -> str:
    test = results["bugfix"]["test"]
    n = len(test["tasks"])
    lines = [
        "| Metric | Kit median | Vanilla median | Median difference, kit − vanilla "
        "| Kit higher | On the tasks both resolved |",
        "|---|---|---|---|---|---|",
    ]
    for key, label, fmt in MEDIAN_ROWS:
        diff = test["median_differences"][key]
        both = test["median_differences_both_resolved"][key]
        sign = "+" if diff and diff > 0 else ""
        sign_both = "+" if both and both > 0 else ""
        lines.append(
            f"| {label} | {_cell(test['medians']['kit'][key], fmt)} "
            f"| {_cell(test['medians']['vanilla'][key], fmt)} | {sign}{_cell(diff, fmt)} "
            f"| {test['kit_higher'][key]} of {n} tasks | {sign_both}{_cell(both, fmt)} |"
        )
    return "\n".join(lines) + "\n"


def retrieval(results: dict) -> str:
    modes = results["retrieval"]["modes"]
    lines = ["| Mode | recall@5 | MRR@10 |", "|---|---|---|"]
    for mode, scores in modes.items():
        chosen = " (chosen, ADR-013)" if mode == results["retrieval"]["chosen"] else ""
        lines.append(f"| {mode}{chosen} | {scores['recall@5']:.2f} | {scores['mrr@10']:.3f} |")
    return "\n".join(lines) + "\n"


TABLES: dict[str, Callable[[dict], str]] = {
    "per-task": per_task,
    "medians": medians,
    "retrieval": retrieval,
}


def fill(text: str, results: dict, *, figures: Path) -> str:
    """Replace every placeholder; an unknown key, table or format raises ``KeyError``."""

    def replace(match: re.Match) -> str:
        key, option = match.group(1).strip(), (match.group(2) or "").strip()
        if key.startswith("table:"):
            return TABLES[key.removeprefix("table:")](results).rstrip("\n")
        if key.startswith("figure:"):
            name = key.removeprefix("figure:")
            if name not in charts.CHARTS:
                raise KeyError(f"no chart {name}")
            image = (figures / f"{name}.png").as_posix()
            return f"![{option}]({image}){{width={FIGURE_WIDTH}}}"
        value = lookup(results, key)
        if option and option not in FORMATS:
            raise KeyError(f"no format {option}")
        return FORMATS[option](value) if option else str(value)

    return _PLACEHOLDER.sub(replace, text)


_AUTHOR_TAGS = ("dc:creator", "cp:lastModifiedBy")


def docx_problems(docx: Path, *, home: Path) -> list[str]:
    """A built draft holds no profile path, no unfilled placeholder, and only Tomer as author."""
    problems = []
    homes = {str(home), home.as_posix(), str(home).replace("\\", "\\\\")}
    with zipfile.ZipFile(docx) as archive:
        for name in archive.namelist():
            if not name.endswith((".xml", ".rels")):
                continue
            text = archive.read(name).decode("utf-8", errors="replace")
            if any(h in text for h in homes):
                problems.append(f"{name}: a user-profile path")
            if "{{" in text or "}}" in text:
                problems.append(f"{name}: an unfilled placeholder")
            for tag in _AUTHOR_TAGS:
                for author in re.findall(rf"<{tag}[^>]*>([^<]*)</{tag}>", text):
                    if author != AUTHOR:
                        problems.append(f"{name}: the author in {tag} isn't {AUTHOR}")
    return problems


def set_authors(docx: Path, author: str = AUTHOR) -> None:
    """Set the draft's creator and last author to Tomer.

    Word stamps its own user name as the last author, and on this shared laptop that isn't
    Tomer's. Changing Word's user name would change his Office settings, so the file is
    rewritten instead, entry by entry and in the same order.
    """
    staged = docx.with_name(docx.name + ".tmp")
    with zipfile.ZipFile(docx) as source, zipfile.ZipFile(staged, "w") as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "docProps/core.xml":
                text = data.decode("utf-8")
                for tag in _AUTHOR_TAGS:
                    text = re.sub(rf"(<{tag}[^>]*>)[^<]*(</{tag}>)", rf"\g<1>{author}\g<2>", text)
                data = text.encode("utf-8")
            target.writestr(item, data)
    staged.replace(docx)


def render_figures(root: Path, out: Path) -> list[Path]:
    results_dir = root / "docs" / "results"
    return [
        charts.render_png(results_dir / f"{name}.svg", out / f"{name}.png", work=out / "edge")
        for name in charts.CHARTS
    ]


def run_pandoc(markdown: Path, docx: Path) -> None:
    command = ["pandoc", markdown.name, "-f", "markdown", "-t", "docx", "--toc", "-o", str(docx)]
    done = subprocess.run(command, cwd=markdown.parent, capture_output=True, text=True, timeout=300)
    if done.returncode != 0:
        raise RuntimeError(f"pandoc failed: {done.stderr.strip()}")


def run_word_pass(raw: Path, draft: Path, pdf: Path) -> str:
    command = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(WORD_PASS),
        "-Docx",
        str(raw.resolve()),
        "-Out",
        str(draft.resolve()),
        "-Pdf",
        str(pdf.resolve()),
    ]
    done = subprocess.run(command, capture_output=True, text=True, timeout=600)
    if done.returncode != 0 or not draft.exists():
        raise RuntimeError(f"the Word pass failed: {done.stdout.strip()} {done.stderr.strip()}")
    return done.stdout.strip()

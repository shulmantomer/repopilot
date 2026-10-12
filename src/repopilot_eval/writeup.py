"""The write-up (plans 08 and 09 in docs/plans/): a Word document from WRITEUP.md.

- **The source** is ``docs/writeup/WRITEUP.md``. Every number in it is a ``{{key|format}}``
  placeholder into ``docs/results/results.json``, and its tables and figures are generated
  (``{{table:...}}``, ``{{figure:name|caption}}``). An unknown key fails the build, so no number
  is typed by hand.
- **The build:**
  - the charts are turned into PNGs by headless Edge;
  - pandoc makes a ``.docx`` of the filled source;
  - a Word pass (``word_finish.ps1``) sets the page, fonts and table style, updates the table of
    contents, saves the document and exports a PDF to ``.work`` to look at;
  - the authors are set, and the document is checked, all in ``.work``.
- **Only a checked build is published** to ``docs/writeup/RepoPilot-writeup.docx``, with its hash
  in ``build.sha256``. A document edited since its build is never overwritten (unless forced).
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import zipfile
from collections.abc import Callable
from pathlib import Path

from repopilot_eval import charts

SOURCE = Path("docs") / "writeup" / "WRITEUP.md"
DOCUMENT = Path("docs") / "writeup" / "RepoPilot-writeup.docx"
BUILD_RECORD = DOCUMENT.with_name("build.sha256")  # the hash of the last document built
WORK = Path(".work") / "writeup"
WORD_PASS = Path(__file__).with_name("word_finish.ps1")
FIGURE_WIDTH = "6.2in"
DEMO_DIR = Path("docs") / "writeup" / "demo"  # the demo's screenshots, as PNG
AUTHOR = "Tomer Shulman"

FORMATS: dict[str, Callable[[object], str]] = {
    "int": lambda v: f"{v:,.0f}",
    "num": lambda v: f"{v:g}",  # a count or a median of counts: 7, 6.5
    "k": lambda v: f"{round(v / 1000):,}K",
    "usd4": lambda v: f"${v:.4f}",
    "usd2": lambda v: f"${v:.2f}",
    "s1": lambda v: f"{v:.1f} s",
    "ms1": lambda v: f"{v:.1f} ms",
    "s0": lambda v: f"{v:.0f} s",
    "f2": lambda v: f"{v:.2f}",
    "f3": lambda v: f"{v:.3f}",
    "p3": lambda v: f"{v:.3f}",  # a p-value in a table: 0.004, 0.500
    "p": lambda v: f"{v:.3f}".rstrip("0").rstrip("."),  # a p-value in prose: 0.004, 0.5, 1
    "x0": lambda v: f"{v:.0f} times",
    "pct": lambda v: f"{v * 100:.0f}%",
    "tasks": lambda v: ", ".join(_short(task) for task in v),
    "count": lambda v: str(len(v)),  # how many items a list holds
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
    """Per task, over every round: resolved runs per arm, and each arm's medians."""
    block = results["bugfix"]["rounds"]
    n = block["runs_per_arm"]
    h1, h2 = block["h1"]["per_task"], block["h2"]
    lines = [
        "| Task | Resolved, kit | Resolved, vanilla | Turns (kit / vanilla) | Cost (kit / vanilla) "
        "| Wall time (kit / vanilla) | First edit in a fix file (kit / vanilla) |",
        "|---|---|---|---|---|---|---|",
    ]
    for task in block["tasks"]:
        first = h2["first_edit_in_fix_files"]["per_task"][task]
        lines.append(
            f"| {_short(task)} | {h1[task]['kit']} of {n} | {h1[task]['vanilla']} of {n} "
            f"| {_pair(h2, 'turns', task, 'num')} | {_pair(h2, 'cost_usd', task, 'usd4')} "
            f"| {_pair(h2, 'wall_time_s', task, 's1')} "
            f"| {first['kit']} / {first['vanilla']} of {n} |"
        )
    return "\n".join(lines) + "\n"


def _pair(h2: dict, metric: str, task: str, fmt: str) -> str:
    medians = h2[metric]["medians"][task]
    return f"{_cell(medians['kit'], fmt)} / {_cell(medians['vanilla'], fmt)}"


MEDIAN_ROWS = (
    ("turns", "Turns", "num"),
    ("api_requests", "API requests", "num"),
    ("total_tokens", "Tokens", "k"),
    ("cost_usd", "Cost at list prices", "usd4"),
    ("wall_time_s", "Wall time", "s1"),
    ("files_read_before_first_edit", "Files read before the first edit", "num"),
)


def _signed(value, fmt: str) -> str:
    return ("+" if value and value > 0 else "") + _cell(value, fmt)


def medians(results: dict) -> str:
    """Each metric over every round: the arms' medians, the per-task differences and the tests."""
    block = results["bugfix"]["rounds"]
    lines = [
        "| Metric | Kit median | Vanilla median | Median difference, kit − vanilla "
        "| Kit higher | p, Holm-adjusted |",
        "|---|---|---|---|---|---|",
    ]
    for key, label, fmt in MEDIAN_ROWS:
        metric = block["h2"][key]
        p = metric.get("p_holm")
        lines.append(
            f"| {label} | {_cell(block['medians']['kit'][key], fmt)} "
            f"| {_cell(block['medians']['vanilla'][key], fmt)} "
            f"| {_signed(metric['median_difference'], fmt)} "
            f"| {metric['kit_higher']} of {metric['tasks']} tasks "
            f"| {'not tested' if p is None else _cell(p, 'p3')} |"
        )
    first = block["h2"]["first_edit_in_fix_files"]
    lines.append(
        f"| First edit in a fix file | {first['totals']['kit']} of {first['out_of']} runs "
        f"| {first['totals']['vanilla']} of {first['out_of']} runs "
        f"| {_signed(first['median_difference'], 'num')} runs per task "
        f"| {first['kit_higher']} of {len(block['tasks'])} tasks "
        f"| {_cell(first['p_holm'], 'p3')} |"
    )
    return "\n".join(lines) + "\n"


def retrieval(results: dict) -> str:
    modes = results["retrieval"]["modes"]
    lines = ["| Mode | recall@5 | MRR@10 |", "|---|---|---|"]
    for mode, scores in modes.items():
        chosen = " (chosen)" if mode == results["retrieval"]["chosen"] else ""
        lines.append(f"| {mode}{chosen} | {scores['recall@5']:.2f} | {scores['mrr@10']:.3f} |")
    return "\n".join(lines) + "\n"


TABLES: dict[str, Callable[[dict], str]] = {
    "per-task": per_task,
    "medians": medians,
    "retrieval": retrieval,
}


def shot_names(root: Path) -> set[str]:
    """The demo's screenshots (``docs/writeup/demo/*.png``), by name."""
    return {path.stem for path in (root / DEMO_DIR).glob("*.png")}


def copy_shots(root: Path, out: Path) -> set[str]:
    """Copy the demo's screenshots next to the filled source, where pandoc looks for them."""
    out.mkdir(parents=True, exist_ok=True)
    for path in (root / DEMO_DIR).glob("*.png"):
        shutil.copyfile(path, out / path.name)
    return shot_names(root)


def fill(text: str, results: dict, *, figures: Path, shots: set[str] | None = None) -> str:
    """Replace every placeholder; an unknown key, table, format or screenshot raises
    ``KeyError``. Screenshots are checked only when ``shots`` names the ones there are."""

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
        if key.startswith("shot:"):
            name = key.removeprefix("shot:")
            if shots is not None and name not in shots:
                raise KeyError(f"no screenshot {name}")
            image = (Path(DEMO_DIR.name) / f"{name}.png").as_posix()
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


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def edited_since_build(document: Path, record: Path) -> bool:
    """Whether ``document`` exists and isn't what the last build wrote: someone edited it."""
    if not document.exists():
        return False
    if not record.exists():
        return True
    return record.read_text(encoding="utf-8").split()[0] != _sha256(document)


def open_in_word(document: Path) -> bool:
    """Whether Word has ``document`` open: Word keeps an owner file, ``~$`` + the name's tail."""
    name = document.name
    owners = {f"~${name[2:]}", f"~${name}"} if len(name) > 2 else {f"~${name}"}
    return any((document.parent / owner).exists() for owner in owners)


def record_build(document: Path, record: Path) -> None:
    record.write_bytes(f"{_sha256(document)}  {document.name}\n".encode())


def publish(built: Path, document: Path, record: Path) -> None:
    """Copy a checked build over the document, and record its hash."""
    document.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(built, document)
    record_build(document, record)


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

"""Phase 4's charts (plan: docs/plans/08-phase4-writeup.md): SVG drawn from ``results.json``.

The SVG is drawn by our own code, with the standard library only:
- one linear scale per chart, with ticks only on the axis;
- every shape filled;
- no randomness, so the same results give the same bytes.

The Word write-up gets PNGs made from them by headless Edge.
"""

from __future__ import annotations

import math
import os
import re
import subprocess
from dataclasses import dataclass
from html import escape
from pathlib import Path

from repopilot_eval.kitsmoke import TOOLS as KIT_TOOLS

PAPER = "#ffffff"
INK = "#1d2430"
MUTED = "#5b6472"
RULE = "#d5dae1"
EMPTY = "#f2f4f7"
KIT = "#1f5f99"  # the kit arm: blue
VANILLA = "#d0751f"  # the vanilla arm: orange (a colour-blind-safe pair)
MISS = "#b42318"
SLATE = "#6b7a90"
FONT = "Segoe UI, Arial, Helvetica, sans-serif"
CHARTS = (
    "fig-outcomes",
    "fig-turns",
    "fig-cost",
    "fig-wall-time",
    "fig-kit-usage",
    "fig-retrieval",
)


def axis(top: float) -> tuple[float, list[float]]:
    """A round axis end at or above ``top``, and the 3 to 7 ticks from 0 that stay on it."""
    top = top if top > 0 else 1
    raw = top / 5
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(f * magnitude for f in (1, 2, 2.5, 5, 10) if f * magnitude >= raw)
    end = round(math.ceil(round(top / step, 9)) * step, 10)
    ticks = [round(i * step, 10) for i in range(int(round(end / step)) + 1)]
    return end, ticks


@dataclass(frozen=True)
class Scale:
    lo: float
    hi: float
    start: float
    stop: float

    def __call__(self, value: float) -> float:
        span = (value - self.lo) / (self.hi - self.lo)
        return round(self.start + span * (self.stop - self.start), 2)


def _text(x, y, text, *, size=12, anchor="start", fill=INK, weight="normal", cls="") -> str:
    attrs = f' class="{cls}"' if cls else ""
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" fill="{fill}" '
        f'font-weight="{weight}"{attrs}>{escape(str(text))}</text>'
    )


def _svg(width: int, height: int, title: str, body: list[str]) -> str:
    head = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="{FONT}">'
    )
    return (
        "\n".join(
            [
                head,
                f"<title>{escape(title)}</title>",
                f'<rect x="0" y="0" width="{width}" height="{height}" fill="{PAPER}"/>',
                *body,
                "</svg>",
            ]
        )
        + "\n"
    )


def _short(task: str) -> str:
    return task.rsplit("-", 1)[-1]


def _legend(x: int, y: int) -> list[str]:
    return [
        f'<circle cx="{x}" cy="{y - 4}" r="5" fill="{KIT}"/>',
        _text(x + 10, y, "with the kit", fill=INK),
        f'<circle cx="{x + 110}" cy="{y - 4}" r="5" fill="{VANILLA}"/>',
        _text(x + 120, y, "vanilla", fill=INK),
    ]


def outcomes(test: dict) -> str:
    tasks = test["tasks"]
    resolved = {(row["task"], row["arm"]): row["resolved"] for row in test["rows"]}
    cell, gap, left, top = 56, 8, 170, 46
    width = left + len(tasks) * (cell + gap) + 16
    body = []
    for i, task in enumerate(tasks):
        x = left + i * (cell + gap)
        body.append(_text(x + cell / 2, top - 12, _short(task), anchor="middle", fill=MUTED))
    for j, arm in enumerate(("kit", "vanilla")):
        y = top + j * (cell * 0.6 + gap)
        count = sum(1 for task in tasks if resolved[(task, arm)])
        label = "with the kit" if arm == "kit" else "vanilla"
        body.append(_text(16, y + 21, f"{label} ({count} of {len(tasks)})", weight="600"))
        colour = KIT if arm == "kit" else VANILLA
        for i, task in enumerate(tasks):
            x = left + i * (cell + gap)
            h = round(cell * 0.6, 2)
            if resolved[(task, arm)]:
                body.append(
                    f'<rect class="resolved" x="{x}" y="{y}" width="{cell}" height="{h}" '
                    f'rx="4" fill="{colour}"/>'
                )
                body.append(_text(x + cell / 2, y + 22, "✓", size=16, anchor="middle", fill=PAPER))
            else:
                body.append(
                    f'<rect class="unresolved" x="{x}" y="{y}" width="{cell}" height="{h}" '
                    f'rx="4" fill="{PAPER}" stroke="{MISS}" stroke-width="2"/>'
                )
                body.append(_text(x + cell / 2, y + 22, "✗", size=16, anchor="middle", fill=MISS))
    height = top + 2 * (cell * 0.6 + gap) + 34
    body.append(
        _text(16, height - 14, "✓ the hidden tests pass   ✗ they don't", size=11, fill=MUTED)
    )
    return _svg(width, int(height), "Resolved per task and arm (test-haiku)", body)


PAIRED = {
    "fig-turns": ("turns", "Turns", lambda v: f"{v:g}"),
    "fig-cost": ("cost_usd", "Cost at list prices (USD)", lambda v: f"${v:g}"),
    "fig-wall-time": ("wall_time_s", "Wall time (s)", lambda v: f"{v:g} s"),
}


def paired(test: dict, name: str) -> str:
    metric, label, fmt = PAIRED[name]
    tasks = test["tasks"]
    value = {(row["task"], row["arm"]): row[metric] for row in test["rows"]}
    end, ticks = axis(max(value.values()))
    left, right, top, row_h = 70, 700, 44, 28
    width = right + 40
    x = Scale(0, end, left, right)
    bottom = top + len(tasks) * row_h
    body = _legend(left, 22)
    for tick in ticks:
        body.append(
            f'<path d="M{x(tick)} {top - 6} V{bottom}" fill="none" stroke="{RULE}" '
            f'stroke-width="1"/>'
        )
        body.append(_text(x(tick), bottom + 18, fmt(tick), size=11, anchor="middle", fill=MUTED))
    for i, task in enumerate(tasks):
        y = top + i * row_h + row_h / 2
        kit, vanilla = value[(task, "kit")], value[(task, "vanilla")]
        body.append(_text(16, y + 4, _short(task), fill=INK))
        body.append(
            f'<path d="M{x(vanilla)} {y} H{x(kit)}" fill="none" stroke="{SLATE}" stroke-width="2"/>'
        )
        body.append(f'<circle class="vanilla" cx="{x(vanilla)}" cy="{y}" r="6" fill="{VANILLA}"/>')
        body.append(f'<circle class="kit" cx="{x(kit)}" cy="{y}" r="6" fill="{KIT}"/>')
    body.append(_text(left, bottom + 40, label, size=12, fill=INK, weight="600"))
    return _svg(width, int(bottom + 52), f"{label} per task, kit and vanilla (test-haiku)", body)


def kit_usage(test: dict) -> str:
    columns = [
        ("fix-issue skill", lambda kit: (kit.get("skills") or {}).get("repopilot:fix-issue", 0)),
        *((tool, lambda kit, t=tool: (kit.get("mcp_calls") or {}).get(t, 0)) for tool in KIT_TOOLS),
        ("reviewer agent", lambda kit: kit.get("reviewer_calls") or 0),
    ]
    rows = [row for row in test["rows"] if row["arm"] == "kit"]
    left, top, cell_w, cell_h, gap = 70, 56, 104, 24, 4
    width = left + len(columns) * (cell_w + gap) + 12
    body = []
    for j, (title, _get) in enumerate(columns):
        cx = left + j * (cell_w + gap) + cell_w / 2
        body.append(_text(cx, top - 14, title, size=11, anchor="middle", fill=MUTED))
    for i, row in enumerate(rows):
        y = top + i * (cell_h + gap)
        body.append(_text(16, y + 17, _short(row["task"])))
        for j, (_title, get) in enumerate(columns):
            x = left + j * (cell_w + gap)
            count = get(row["kit"])
            if count:
                opacity = min(0.35 + 0.2 * count, 0.95)
                body.append(
                    f'<rect class="used" x="{x}" y="{y}" width="{cell_w}" height="{cell_h}" '
                    f'rx="3" fill="{KIT}" fill-opacity="{opacity:.2f}"/>'
                )
                body.append(_text(x + cell_w / 2, y + 17, count, anchor="middle", fill=PAPER))
            else:
                body.append(
                    f'<rect class="unused" x="{x}" y="{y}" width="{cell_w}" height="{cell_h}" '
                    f'rx="3" fill="{EMPTY}"/>'
                )
                body.append(_text(x + cell_w / 2, y + 17, "–", anchor="middle", fill=MUTED))
    height = top + len(rows) * (cell_h + gap) + 28
    body.append(_text(16, height - 10, "Calls per kit run; – means not used.", size=11, fill=MUTED))
    return _svg(width, int(height), "Kit usage per kit run (test-haiku)", body)


def retrieval(results: dict) -> str:
    modes = results["modes"]
    chosen = results["chosen"]
    left, right, top, bottom = 60, 600, 40, 250
    width, height = right + 30, bottom + 64
    y = Scale(0, 1, bottom, top)
    group = (right - left) / len(modes)
    bar = 34
    body = [
        f'<rect x="{left}" y="14" width="12" height="12" fill="{KIT}"/>',
        _text(left + 18, 24, "recall@5"),
        f'<rect x="{left + 100}" y="14" width="12" height="12" fill="{SLATE}"/>',
        _text(left + 118, 24, "MRR@10"),
    ]
    for tick in (0, 0.2, 0.4, 0.6, 0.8, 1.0):
        body.append(
            f'<path d="M{left} {y(tick)} H{right}" fill="none" stroke="{RULE}" stroke-width="1"/>'
        )
        body.append(_text(left - 8, y(tick) + 4, f"{tick:.1f}", size=11, anchor="end", fill=MUTED))
    for i, (mode, scores) in enumerate(modes.items()):
        gx = left + i * group + group / 2
        for k, (metric, colour) in enumerate((("recall@5", KIT), ("mrr@10", SLATE))):
            bx = round(gx - bar - 2 + k * (bar + 4), 2)
            top_y = y(scores[metric])
            body.append(
                f'<rect class="bar" x="{bx}" y="{top_y}" width="{bar}" '
                f'height="{round(bottom - top_y, 2)}" fill="{colour}"/>'
            )
            body.append(
                _text(bx + bar / 2, top_y - 6, f"{scores[metric]:.2f}", size=11, anchor="middle")
            )
        weight = "700" if mode == chosen else "normal"
        body.append(_text(gx, bottom + 20, mode, anchor="middle", weight=weight))
        if mode == chosen:
            body.append(
                _text(gx, bottom + 36, "chosen (ADR-013)", size=11, anchor="middle", fill=MUTED)
            )
    note = f"{results['questions']} golden questions at netaddr {results['commit'][:10]}"
    body.append(_text(left, height - 8, note, size=11, fill=MUTED))
    return _svg(width, height, "Retrieval: recall@5 and MRR@10 by mode", body)


def render_all(results: dict) -> dict[str, str]:
    test = results["bugfix"]["test"]
    return {
        "fig-outcomes": outcomes(test),
        **{name: paired(test, name) for name in PAIRED},
        "fig-kit-usage": kit_usage(test),
        "fig-retrieval": retrieval(results["retrieval"]),
    }


def write_charts(results: dict, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, svg in render_all(results).items():
        path = out_dir / f"{name}.svg"
        path.write_bytes(svg.encode("utf-8"))
        paths.append(path)
    return paths


# --- PNG for Word -------------------------------------------------------------------------------


def find_edge() -> Path | None:
    for base in (os.environ.get("PROGRAMFILES(X86)"), os.environ.get("PROGRAMFILES")):
        if base:
            path = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if path.exists():
                return path
    return None


def _size(svg_text: str) -> tuple[int, int]:
    width = re.search(r'<svg[^>]*\bwidth="(\d+)"', svg_text)
    height = re.search(r'<svg[^>]*\bheight="(\d+)"', svg_text)
    if not width or not height:
        raise ValueError("the SVG has no integer width and height")
    return int(width.group(1)), int(height.group(1))


def render_png(svg: Path, png: Path, *, work: Path, scale: int = 2) -> Path:
    """Screenshot ``svg`` at its own size with headless Edge, ``scale`` pixels per unit."""
    edge = find_edge()
    if edge is None:
        raise FileNotFoundError("Microsoft Edge isn't installed")
    width, height = _size(svg.read_text(encoding="utf-8"))
    # Edge resolves relative paths against its own folder, not ours: hand it absolute ones.
    png, work = png.resolve(), work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    png.unlink(missing_ok=True)
    command = [
        str(edge),
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--no-first-run",
        "--disable-extensions",
        f"--user-data-dir={work}",
        f"--force-device-scale-factor={scale}",
        f"--window-size={width},{height}",
        f"--screenshot={png}",
        svg.resolve().as_uri(),
    ]
    subprocess.run(command, capture_output=True, timeout=120, check=False)
    if not png.exists():
        raise RuntimeError(f"Edge made no screenshot of {svg.name}")
    return png

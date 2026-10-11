"""Phase 4's charts: SVG drawn from results.json, to scale, filled, and byte-stable."""

import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from repopilot_eval import charts

REPO_ROOT = Path(__file__).resolve().parents[1]
SVG = "{http://www.w3.org/2000/svg}"


@pytest.fixture(scope="module")
def results() -> dict:
    return json.loads((REPO_ROOT / "docs/results/results.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("top", [3, 9.5, 18, 69.1, 0.0139, 529251])
def test_the_axis_covers_the_data_and_its_ticks_stay_on_it(top):
    end, ticks = charts.axis(top)

    assert top <= end < 2 * top
    assert ticks[0] == 0 and ticks[-1] <= end and all(0 <= t <= end for t in ticks)
    assert 3 <= len(ticks) <= 7


def test_a_value_lands_inside_the_plot(results):
    scale = charts.Scale(0, 20, 100, 500)

    assert scale(0) == 100 and scale(20) == 500 and scale(10) == 300


def all_charts(results) -> dict[str, str]:
    return charts.render_all(results)


def test_every_chart_is_well_formed_and_every_shape_is_filled(results):
    for name, svg in all_charts(results).items():
        tree = ET.fromstring(svg)
        assert tree.tag == f"{SVG}svg", name
        for element in tree.iter():
            if element.tag in {f"{SVG}{t}" for t in ("rect", "circle", "path", "polygon")}:
                assert element.get("fill"), f"{name}: an unfilled {element.tag}"


def test_the_charts_are_byte_stable(results):
    assert all_charts(results) == all_charts(results)


def test_the_outcome_grid_shows_each_run_once(results):
    block = results["bugfix"]["rounds"]
    svg = all_charts(results)["fig-outcomes"]

    resolved = sum(block["h1"]["totals"].values())
    assert svg.count('class="resolved"') == resolved
    assert svg.count('class="unresolved"') == block["runs"] - resolved


def test_the_paired_charts_draw_every_run_and_both_medians_for_every_task(results):
    block = results["bugfix"]["rounds"]
    runs_per_arm = len(block["tasks"]) * block["runs_per_arm"]
    for name in ("fig-turns", "fig-cost", "fig-wall-time"):
        svg = all_charts(results)[name]
        assert svg.count('class="kit"') == 9 and svg.count('class="vanilla"') == 9, name
        assert svg.count('class="kit-run"') == runs_per_arm, name
        assert svg.count('class="vanilla-run"') == runs_per_arm, name


def test_the_retrieval_chart_marks_the_chosen_mode(results):
    svg = all_charts(results)["fig-retrieval"]

    assert "chosen" in svg and svg.count('class="bar"') == 8


def test_the_committed_charts_are_current(results, tmp_path):
    for path in charts.write_charts(results, tmp_path):
        committed = REPO_ROOT / "docs" / "results" / path.name
        assert committed.read_bytes() == path.read_bytes(), (
            "run: python -m repopilot_eval final-report"
        )


@pytest.mark.skipif(not charts.find_edge(), reason="no Edge")
def test_edge_turns_an_svg_into_a_png(results, tmp_path):
    svg = tmp_path / "fig.svg"
    svg.write_text(all_charts(results)["fig-outcomes"], encoding="utf-8")

    png = charts.render_png(svg, tmp_path / "fig.png", work=tmp_path / "edge")

    data = png.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 2000
    shutil.rmtree(tmp_path / "edge", ignore_errors=True)

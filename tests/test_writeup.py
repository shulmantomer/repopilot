"""Phase 4's write-up builder: placeholders, generated tables and figures, and the docx checks."""

import json
import re
import zipfile
from pathlib import Path

import pytest

from repopilot_eval import writeup

REPO_ROOT = Path(__file__).resolve().parents[1]

RESULTS = {
    "bugfix": {
        "test": {
            "resolved": {"kit": 9, "vanilla": 8},
            "medians": {"kit": {"total_tokens": 294805, "cost_usd": 0.008003, "wall_time_s": 40.7}},
            "paired": {"kit_only": ["netaddr-t02"], "both": ["netaddr-t03", "netaddr-t04"]},
            "totals": {"estimate_over_cost": 33.6},
        }
    },
    "retrieval": {"modes": {"bm25": {"recall@5": 0.8, "mrr@10": 0.5547}}},
    "p": {"half": 0.5, "small": 0.003906, "holm": 0.019531, "one": 1.0},
}


@pytest.mark.parametrize(
    "template, expected",
    [
        ("{{bugfix.test.resolved.kit}} of 9", "9 of 9"),
        ("{{bugfix.test.medians.kit.total_tokens|int}}", "294,805"),
        ("{{bugfix.test.medians.kit.total_tokens|k}}", "295K"),
        ("{{bugfix.test.medians.kit.cost_usd|usd4}}", "$0.0080"),
        ("{{bugfix.test.medians.kit.wall_time_s|s1}}", "40.7 s"),
        ("{{retrieval.modes.bm25.mrr@10|f3}}", "0.555"),
        ("{{retrieval.modes.bm25.recall@5|f2}}", "0.80"),
        ("{{bugfix.test.paired.both|tasks}}", "t03, t04"),
        ("{{bugfix.test.paired.kit_only|tasks}}", "t02"),
        ("about {{bugfix.test.totals.estimate_over_cost|x0}}", "about 34 times"),
        ("p = {{p.half|p}}, {{p.small|p}}, {{p.holm|p}}, {{p.one|p}}", "p = 0.5, 0.004, 0.02, 1"),
        ("{{p.small|p3}}", "0.004"),
        ("{{bugfix.test.paired.both|count}} tasks", "2 tasks"),
    ],
)
def test_placeholders_take_their_numbers_from_the_results(template, expected):
    assert writeup.fill(template, RESULTS, figures=Path("png")) == expected


def test_an_unknown_key_or_format_fails_the_build():
    with pytest.raises(KeyError, match="bugfix.test.resolved.both"):
        writeup.fill("{{bugfix.test.resolved.both}}", RESULTS, figures=Path("png"))
    with pytest.raises(KeyError, match="nope"):
        writeup.fill("{{bugfix.test.resolved.kit|nope}}", RESULTS, figures=Path("png"))


def test_a_figure_becomes_a_captioned_image_that_fits_the_page():
    text = writeup.fill("{{figure:fig-turns|Turns per task}}", RESULTS, figures=Path("p"))

    assert text == f"![Turns per task]({(Path('p') / 'fig-turns.png').as_posix()}){{width=6.2in}}"


def test_a_screenshot_becomes_a_captioned_image_and_must_exist():
    shots = {"01-start"}
    text = writeup.fill("{{shot:01-start|The start}}", RESULTS, figures=Path("p"), shots=shots)

    assert text == "![The start](demo/01-start.png){width=6.2in}"
    with pytest.raises(KeyError, match="no screenshot 02-end"):
        writeup.fill("{{shot:02-end|The end}}", RESULTS, figures=Path("p"), shots={"01-start"})


def test_every_screenshot_the_draft_names_is_in_the_repository():
    source = (REPO_ROOT / writeup.SOURCE).read_text(encoding="utf-8")
    names = set(re.findall(r"\{\{shot:([^|}]+)", source))

    assert names and names <= writeup.shot_names(REPO_ROOT)


@pytest.fixture(scope="module")
def results() -> dict:
    return json.loads((REPO_ROOT / "docs/results/results.json").read_text(encoding="utf-8"))


def test_the_per_task_table_has_a_row_per_task(results):
    table = writeup.TABLES["per-task"](results)

    lines = table.strip().splitlines()
    block = results["bugfix"]["rounds"]
    t02 = block["h1"]["per_task"]["netaddr-t02"]
    assert len(lines) == 2 + 9 and lines[0].startswith("| Task")
    n = block["runs_per_arm"]
    assert lines[2].startswith(f"| t02 | {t02['kit']} of {n} | {t02['vanilla']} of {n} |")


def test_the_medians_table_marks_what_was_tested(results):
    lines = writeup.TABLES["medians"](results).strip().splitlines()

    assert len(lines) == 2 + len(writeup.MEDIAN_ROWS) + 1
    tested = [line for line in lines[2:] if not line.endswith("| not tested |")]
    assert len(tested) == 5  # the five H2 metrics of the follow-up


def test_the_draft_fills_completely(results):
    source = (REPO_ROOT / writeup.SOURCE).read_text(encoding="utf-8")

    filled = writeup.fill(source, results, figures=Path("png"))

    assert "{{" not in filled and "}}" not in filled
    assert filled.startswith("---\n")


def test_no_wrapped_line_turns_into_a_numbered_list(results):
    # In pandoc's Markdown, a line that starts with "9. " opens a numbered list, even mid-
    # paragraph, and so does a line that is only "9." (an empty item, and the number is lost).
    # A placeholder at the start of a wrapped line can produce either.
    source = (REPO_ROOT / writeup.SOURCE).read_text(encoding="utf-8")
    filled = writeup.fill(source, results, figures=Path("png"))
    in_code = False
    for line in filled.splitlines():
        in_code = in_code != line.lstrip().startswith("```")
        assert in_code or not re.match(r"^\s*\d+[.)](\s|$)", line), line


def make_docx(path: Path, text: str, author: str = writeup.AUTHOR) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", f"<w:document><w:t>{text}</w:t></w:document>")
        archive.writestr(
            "docProps/core.xml",
            f"<cp:coreProperties><dc:creator>{author}</dc:creator>"
            f"<cp:lastModifiedBy>{author}</cp:lastModifiedBy></cp:coreProperties>",
        )
    return path


def test_a_document_edited_since_its_build_is_never_overwritten(tmp_path):
    document, record = tmp_path / "RepoPilot-writeup.docx", tmp_path / "build.sha256"

    assert not writeup.edited_since_build(document, record)  # nothing there yet
    make_docx(document, "built")
    assert writeup.edited_since_build(document, record)  # there, but no build recorded it
    writeup.record_build(document, record)
    assert not writeup.edited_since_build(document, record)
    make_docx(document, "edited by hand")
    assert writeup.edited_since_build(document, record)


def test_a_document_open_in_word_is_seen_through_its_lock_file(tmp_path):
    document = tmp_path / "RepoPilot-writeup.docx"
    make_docx(document, "built")

    assert not writeup.open_in_word(document)
    (tmp_path / "~$poPilot-writeup.docx").write_bytes(b"owner")
    assert writeup.open_in_word(document)


def test_the_drafts_authors_are_set_to_tomer_whatever_word_stamped(tmp_path):
    docx = make_docx(tmp_path / "draft.docx", "text", author="Someone Else")

    assert any("author" in p for p in writeup.docx_problems(docx, home=tmp_path / "home"))
    writeup.set_authors(docx)

    assert writeup.docx_problems(docx, home=tmp_path / "home") == []
    with zipfile.ZipFile(docx) as archive:
        assert archive.namelist()[0] == "[Content_Types].xml"
        assert "Someone Else" not in archive.read("docProps/core.xml").decode("utf-8")


def test_the_docx_check_finds_profile_paths_and_leftover_placeholders(tmp_path):
    clean = make_docx(tmp_path / "clean.docx", "Results from eval/runs/test-haiku")
    leaky = make_docx(tmp_path / "leaky.docx", r"C:\Users\someone\repo and {{x}}")

    assert writeup.docx_problems(clean, home=Path(r"C:\Users\someone")) == []
    problems = writeup.docx_problems(leaky, home=Path(r"C:\Users\someone"))
    assert any("profile" in p for p in problems) and any("placeholder" in p for p in problems)

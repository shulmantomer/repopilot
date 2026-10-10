import pytest
import yaml

from repopilot_eval.task import Task, TaskError, load_task, read_p2p, save_task, write_p2p

BASE = "a" * 40
FIX = "b" * 40


def make_task(**overrides) -> Task:
    fields = dict(
        id="netaddr-t01",
        split="test",
        repo="netaddr",
        repo_url="https://github.com/netaddr/netaddr",
        base_sha=BASE,
        fix_sha=FIX,
        fix_subject="Fix NOHOST flag on IPNetwork copy constructor (#375)",
        source_issue=374,
        test_files=["netaddr/tests/ip/test_ip_v4.py"],
        source_files=["netaddr/ip/__init__.py"],
        ignored_files=[],
    )
    fields.update(overrides)
    return Task(**fields)


def test_task_round_trips_through_yaml(tmp_path):
    task = make_task(
        status="valid",
        fail_to_pass=["netaddr/tests/ip/test_ip_v4.py::test_x"],
        pass_to_pass_count=7,
    )
    save_task(task, tmp_path)
    assert load_task(tmp_path) == task


def test_task_yaml_is_grouped_and_starts_with_the_schema_version(tmp_path):
    save_task(make_task(), tmp_path)
    data = yaml.safe_load((tmp_path / "task.yaml").read_text(encoding="utf-8"))

    assert list(data)[:3] == ["schema_version", "id", "split"]
    assert data["commits"] == {"base": BASE, "fix": FIX, "fix_subject": make_task().fix_subject}
    assert data["validation"] == {"status": "unvalidated", "reason": None}
    assert data["issue"] == {
        "file": None,
        "specified": None,
        "acknowledged": [],
        "reviewed_by": None,
        "reviewed_on": None,
    }


def test_issue_review_fields_round_trip(tmp_path):
    task = make_task(
        issue_file="issue.md",
        specified=True,
        acknowledged=[{"finding": "solution-identifier:str_to_int", "reason": "the test calls it"}],
        reviewed_by="Tomer Shulman",
        reviewed_on="2026-10-10",
    )
    save_task(task, tmp_path)
    assert load_task(tmp_path) == task


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"base_sha": "abc123"}, "base"),
        ({"split": "train"}, "split"),
        ({"id": "netaddr-d01"}, "id"),
        ({"id": "netaddr-2c89b344a8"}, "id"),
        ({"status": "valid"}, "fail_to_pass"),
        ({"status": "invalid"}, "reason"),
        ({"status": "done"}, "status"),
        ({"source_issue": "374"}, "source_issue"),
        ({"issue_file": "../issue.md"}, "issue file"),
        ({"acknowledged": [{"finding": "x:y"}]}, "acknowledged"),
        ({"reviewed_by": "Tomer Shulman"}, "reviewed_on"),
        ({"reviewed_by": "Tomer Shulman", "reviewed_on": "10/10/2026"}, "reviewed_on"),
    ],
)
def test_save_rejects_invalid_tasks(tmp_path, overrides, message):
    with pytest.raises(TaskError, match=message):
        save_task(make_task(**overrides), tmp_path)


def test_load_rejects_a_file_with_a_missing_field(tmp_path):
    save_task(make_task(), tmp_path)
    data = yaml.safe_load((tmp_path / "task.yaml").read_text(encoding="utf-8"))
    del data["commits"]["fix"]
    (tmp_path / "task.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")

    with pytest.raises(TaskError, match="fix"):
        load_task(tmp_path)


def test_p2p_list_is_written_sorted_with_lf_endings(tmp_path):
    write_p2p(tmp_path, ["b::test_2", "a::test_1"])
    assert (tmp_path / "p2p.txt").read_bytes() == b"a::test_1\nb::test_2\n"
    assert read_p2p(tmp_path) == ["a::test_1", "b::test_2"]

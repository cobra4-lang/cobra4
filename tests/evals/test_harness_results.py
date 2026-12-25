"""Tests of the recorded runs and of the report."""

import json

import pytest

from evals.harness.results import (
    RunRecord,
    append_record,
    load_records,
    render_report,
    retire_runs,
    set_triage,
)
from tests.evals.conftest import write_task


def make_record(task: str, lang: str, run: int, passed: bool, **more) -> RunRecord:
    """Return a run record with ordinary values."""
    values = {
        "exam": "e",
        "kind": "home",
        "model": "m",
        "failures": [] if passed else ["out.txt: wrong"],
        "corrections": 1,
        "tokens": 100,
        "lines": 10,
        **more,
    }
    return RunRecord(task=task, lang=lang, run=run, passed=passed, **values)


def test_report_counts_a_task_solved_with_two_of_three(tmp_path):
    for run, passed in enumerate((True, False, True), start=1):
        append_record(tmp_path, make_record("t01", "cobra4", run, passed, tokens=80))
        append_record(tmp_path, make_record("t01", "python", run, True))
    for run, passed in enumerate((True, False, False), start=1):
        append_record(tmp_path, make_record("t02", "cobra4", run, passed))
        append_record(tmp_path, make_record("t02", "python", run, True))
    set_triage(tmp_path, "t01", "cobra4", 2, "manual gap", "no | example")
    report = render_report(tmp_path)
    assert "| t01 | home | yes | 2/3 | 80 | yes | 3/3 | 100 |" in report
    assert "| t02 | home | no | 1/3 | 100 | yes | 3/3 | 100 |" in report
    # Only t01 is solved in both arms, so only t01 enters the totals.
    assert "cobra4 80, Python 100" in report
    assert "manual gap" in report and "not triaged" in report


@pytest.mark.parametrize(
    ("passed", "total", "solved"),
    [(1, 1, "yes"), (2, 3, "yes"), (1, 2, "no"), (2, 4, "no"), (1, 3, "no")],
)
def test_a_task_is_solved_above_half_of_its_runs(tmp_path, passed, total, solved):
    for run in range(1, total + 1):
        append_record(tmp_path, make_record("t01", "cobra4", run, run <= passed))
    row = f"| t01 | home | {solved} | {passed}/{total} | 100 | - | - | - |"
    assert row in render_report(tmp_path)


def test_records_round_trip_and_reject_mistakes(tmp_path):
    record = make_record("t01", "python", 1, False, tokens=None, failures=["\u00e9"])
    append_record(tmp_path, record)
    append_record(tmp_path, make_record("t01", "python", 2, True))
    with pytest.raises(ValueError, match="already"):
        append_record(tmp_path, record)
    with pytest.raises(ValueError, match="triage"):
        set_triage(tmp_path, "t01", "python", 1, "bad luck", "")
    with pytest.raises(ValueError, match="no run"):
        set_triage(tmp_path, "t01", "python", 9, "model error", "")
    with pytest.raises(ValueError, match="passed"):
        set_triage(tmp_path, "t01", "python", 2, "model error", "")
    set_triage(tmp_path, "t01", "python", 1, "model error", "why")
    record.triage, record.note = "model error", "why"
    assert load_records(tmp_path)[0] == record


def test_report_names_solved_tasks_that_were_not_measured(tmp_path):
    for task, tokens in (("t01", 80), ("t02", None), ("t03", None)):
        for lang in ("cobra4", "python"):
            size = tokens if lang == "cobra4" else 100
            # t03 is not solved in Python, so there is nothing to compare.
            passed = (task, lang) != ("t03", "python")
            append_record(tmp_path, make_record(task, lang, 1, passed, tokens=size))
    report = render_report(tmp_path)
    assert "Solved in both arms but not measured: t02." in report
    assert "against the Python ones: undecided" in report
    assert "cobra4 80, Python 100" in report


def test_a_run_failed_by_the_exam_is_recorded_again(tmp_path):
    append_record(tmp_path, make_record("t01", "cobra4", 1, False, tokens=900))
    set_triage(tmp_path, "t01", "cobra4", 1, "exam fault", "the machine\nstalled")
    append_record(tmp_path, make_record("t01", "cobra4", 2, True, corrections=2))
    report = render_report(tmp_path)
    assert "Runs: 1." in report
    assert "| t01 | home | yes | 1/1 | 100 | - | - | - |" in report
    assert "attributable to cobra4: 0, not triaged: 0 (wanted: 0 and 0): met" in report
    failed, others = report.split("## Failed runs")[1].split("## Runs not counted")
    assert failed.strip() == "None."
    line = "- t01, cobra4, run 1: failed, exam fault (the machine stalled)."
    assert f"{line} Not counted: exam fault" in others


def test_another_cause_makes_a_run_count_again(tmp_path):
    append_record(tmp_path, make_record("t01", "cobra4", 1, False))
    set_triage(tmp_path, "t01", "cobra4", 1, "exam fault", "")
    set_triage(tmp_path, "t01", "cobra4", 1, "manual gap", "")
    assert load_records(tmp_path)[0].not_counted == ""
    # A retired run stays out, whatever its cause turns out to be.
    set_triage(tmp_path, "t01", "cobra4", 1, "exam fault", "")
    retire_runs(tmp_path, "t01", "cobra4", "fixed")
    for cause in ("exam fault", "language defect"):
        set_triage(tmp_path, "t01", "cobra4", 1, cause, "")
        assert load_records(tmp_path)[0].not_counted == "fixed"


def test_a_retired_cell_is_replaced_by_its_new_runs(tmp_path):
    for run, passed in enumerate((True, False, True), start=1):
        append_record(tmp_path, make_record("t01", "cobra4", run, passed, tokens=900))
    append_record(tmp_path, make_record("t01", "python", 1, True, tokens=200))
    set_triage(tmp_path, "t01", "cobra4", 2, "language defect", "lost a value")
    assert "attributable to cobra4: 1" in render_report(tmp_path)
    retire_runs(tmp_path, "t01", "cobra4", " fixed in 0.7 ")
    # Until the task is run again its row stays, without a result.
    assert "| t01 | home | - | - | - | yes | 1/1 | 200 |" in render_report(tmp_path)
    for run in (4, 5, 6):
        append_record(tmp_path, make_record("t01", "cobra4", run, True))
    report = render_report(tmp_path)
    assert "Runs: 4." in report
    assert "| t01 | home | yes | 3/3 | 100 | yes | 1/1 | 200 |" in report
    assert "cobra4 100, Python 200" in report
    assert "attributable to cobra4: 0, not triaged: 0 (wanted: 0 and 0): met" in report
    reason = "Not counted: fixed in 0.7"
    assert f"- t01, cobra4, run 1: passed. {reason}" in report
    line = "- t01, cobra4, run 2: failed, language defect (lost a value)."
    assert f"{line} {reason}" in report
    assert f"- t01, cobra4, run 3: passed. {reason}" in report
    # A second fix retires the new runs and leaves the first reason alone.
    retire_runs(tmp_path, "t01", "cobra4", "fixed in 0.8")
    reasons = [run.not_counted for run in load_records(tmp_path)]
    assert reasons == [*["fixed in 0.7"] * 3, "", *["fixed in 0.8"] * 3]


def test_retire_refuses_mistakes(tmp_path):
    append_record(tmp_path, make_record("t01", "cobra4", 1, True))
    before = (tmp_path / "runs.jsonl").read_bytes()
    for reason in ("", " \n", "exam fault"):
        with pytest.raises(ValueError, match="reason"):
            retire_runs(tmp_path, "t01", "cobra4", reason)
    for task, lang in (("t01", "python"), ("t02", "cobra4")):
        with pytest.raises(ValueError, match="no run"):
            retire_runs(tmp_path, task, lang, "fixed")
    assert (tmp_path / "runs.jsonl").read_bytes() == before
    retire_runs(tmp_path, "t01", "cobra4", "fixed")
    with pytest.raises(ValueError, match="no run"):
        retire_runs(tmp_path, "t01", "cobra4", "fixed twice")


def test_a_change_keeps_every_other_line_as_it_was(tmp_path):
    # Lines written before runs could be left out, spaced in an unusual way.
    lines = []
    for run in (1, 2, 3):
        values = vars(make_record("t01", "cobra4", run, False)).copy()
        del values["not_counted"]
        lines.append(json.dumps(values, separators=(",", " :  ")).encode() + b"\n")
    lines[2] = lines[2].replace(b"\n", b"\r\n")
    path = tmp_path / "runs.jsonl"
    path.write_bytes(b"".join(lines))
    assert [run.not_counted for run in load_records(tmp_path)] == ["", "", ""]
    assert "| t01 | home | no | 0/3 |" in render_report(tmp_path)

    set_triage(tmp_path, "t01", "cobra4", 2, "exam fault", "")
    after = path.read_bytes().splitlines(keepends=True)
    assert (after[0], after[2]) == (lines[0], lines[2]) and after[1] != lines[1]
    # The keys keep their order, and the new one comes last.
    assert list(json.loads(after[1])) == [*json.loads(lines[1]), "not_counted"]

    append_record(tmp_path, make_record("t01", "python", 1, True))
    append_record(tmp_path, make_record("t02", "cobra4", 1, True))
    before = path.read_bytes().splitlines(keepends=True)
    retire_runs(tmp_path, "t01", "cobra4", "fixed")
    after = path.read_bytes().splitlines(keepends=True)
    assert len(after) == 5 and after[3:] == before[3:]
    assert b"\r" not in b"".join(after) and not list(tmp_path.glob("*.tmp"))


def test_report_without_runs_left_out_has_no_section_for_them(tmp_path):
    append_record(tmp_path, make_record("t01", "cobra4", 1, True))
    assert "not counted" not in render_report(tmp_path).lower()


def test_report_names_the_tasks_with_no_run(tmp_path):
    root = tmp_path / "tasks"
    for task in ("t01", "t02", "t03"):
        write_task(root, task, "")
    append_record(tmp_path, make_record("t02", "cobra4", 1, True))
    assert "\n- Tasks with no run: t01, t03.\n" in render_report(tmp_path, root)
    append_record(tmp_path, make_record("t01", "python", 1, True))
    append_record(tmp_path, make_record("t03", "python", 1, True))
    assert "Tasks with no run" not in render_report(tmp_path, root)


def test_report_sums_the_corrections_of_the_runs_that_count(tmp_path):
    for run, corrections in enumerate((3, 1, 2, None), start=1):
        record = make_record("t01", "cobra4", run, run > 1, corrections=corrections)
        append_record(tmp_path, record)
    append_record(tmp_path, make_record("t01", "python", 1, True, corrections=0))
    start = "- Corrections over the runs that count: cobra4"
    assert f"{start} 6 (no number for 1 of 4 runs), Python 0.\n" in render_report(
        tmp_path
    )
    set_triage(tmp_path, "t01", "cobra4", 1, "exam fault", "")
    assert f"{start} 3 (no number for 1 of 3 runs), Python 0.\n" in render_report(
        tmp_path
    )


def test_report_does_not_take_unknown_corrections_for_none(tmp_path):
    append_record(tmp_path, make_record("t01", "cobra4", 1, True, corrections=None))
    line = "- Corrections over the runs that count: cobra4 not recorded, Python no run."
    assert line in render_report(tmp_path)


def test_report_ends_by_pointing_to_the_notes(tmp_path):
    append_record(tmp_path, make_record("t01", "cobra4", 1, False))
    set_triage(tmp_path, "t01", "cobra4", 1, "exam fault", "")
    assert "`notes.md`" in render_report(tmp_path).splitlines()[-1]

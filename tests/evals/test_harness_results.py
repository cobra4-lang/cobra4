"""Tests of the recorded runs and of the report."""

import pytest

from evals.harness.results import (
    RunRecord,
    append_record,
    load_records,
    render_report,
    set_triage,
)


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

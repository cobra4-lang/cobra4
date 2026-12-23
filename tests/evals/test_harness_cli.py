"""Test of the command line, from a workspace to a report."""

import io
import json
from contextlib import redirect_stdout
from pathlib import Path

from evals.harness.__main__ import main
from evals.harness.results import load_records
from tests.evals.conftest import UPPER


def run_main(root: Path, *args: object) -> tuple[int, str]:
    """Call the command line and return its exit status and standard output."""
    out = io.StringIO()
    with redirect_stdout(out):
        status = main([str(arg) for arg in args], root=root)
    return status, out.getvalue()


def test_command_line_from_prepare_to_report(tmp_tasks, tmp_path):
    ws, exam = tmp_path / "ws", tmp_path / "exam"
    status, text = run_main(tmp_tasks, "list")
    assert status == 0 and "t00_upper" in text and "t99_echo" in text
    prepare = ("prepare", "t00_upper", ws, "--lang", "python", "--port", 18127)
    assert run_main(tmp_tasks, *prepare)[0] == 0
    # Preparing twice is a usage error, told apart from a failed check.
    assert run_main(tmp_tasks, *prepare)[0] == 2

    check = ("check", "t00_upper", ws, "--lang", "python")
    status, text = run_main(tmp_tasks, *check)
    assert status == 1 and "was not handed in" in json.loads(text)["failures"][0]

    (ws / "solution.py").write_text(UPPER, encoding="utf-8")
    status, text = run_main(tmp_tasks, *check)
    verdict = json.loads(text)
    assert status == 0 and verdict["passed"] and verdict["failures"] == []
    assert verdict["lines"] == 3 and verdict["tokens"] > 20

    record = ("record", exam, "t00_upper", ws, "--lang", "python", "--model", "m")
    assert run_main(tmp_tasks, *record, "--run", 1, "--corrections", 2)[0] == 0
    copy = exam / "solutions" / "t00_upper.python.1.py"
    assert copy.read_text(encoding="utf-8") == UPPER
    saved = load_records(exam)[0]
    assert (saved.exam, saved.corrections, saved.kind) == ("exam", 2, "home")

    (ws / "solution.py").write_text("", encoding="utf-8")
    assert run_main(tmp_tasks, *record, "--run", 1)[0] == 2
    assert copy.read_text(encoding="utf-8") == UPPER
    assert run_main(tmp_tasks, *record, "--run", 2)[0] == 0
    triage = ("triage", exam, "t00_upper", "python", 2, "--as", "model error")
    assert run_main(tmp_tasks, *triage, "--note", "empty")[0] == 0
    assert run_main(tmp_tasks, "report", exam)[0] == 0
    report = (exam / "report.md").read_text(encoding="utf-8")
    assert "t00_upper" in report and "model error" in report


def test_no_verdict_without_the_cobra4_under_test(
    tmp_tasks, tmp_path, cobra4_home, monkeypatch
):
    ws, exam = tmp_path / "ws", tmp_path / "exam"
    where = ("t00_upper", ws, "--lang", "cobra4")
    assert run_main(tmp_tasks, "prepare", *where, "--port", 1)[0] == 0
    (ws / "solution.c4").write_text('print("hello")\n', encoding="utf-8")
    monkeypatch.delenv("EXAM_C4_HOME")
    assert run_main(tmp_tasks, "check", *where) == (2, "")
    record = ("record", exam, *where, "--model", "m", "--run", 1)
    assert run_main(tmp_tasks, *record)[0] == 2
    assert not exam.exists()

"""Command line of the exam harness: ``python -m evals.harness``.

Exit status: 0 for success or a passed check, 1 for a failed check, 2 for a
mistake in the use of the harness or a defect of the exam itself.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import traceback
from collections.abc import Sequence
from pathlib import Path

from evals.harness.measure import measure
from evals.harness.results import (
    TRIAGE,
    RunRecord,
    append_record,
    render_report,
    retire_runs,
    set_triage,
)
from evals.harness.tasks import SOLUTION_FILE, load_task, load_tasks
from evals.harness.workspace import check_workspace, prepare_workspace


def _count(text: str) -> int:
    """Parse a whole number that is not negative."""
    value = int(text)
    if value < 0:
        raise ValueError(text)
    return value


def _parser() -> argparse.ArgumentParser:
    """Describe the command line."""
    parser = argparse.ArgumentParser(prog="python -m evals.harness")
    commands = parser.add_subparsers(dest="command", required=True)
    langs = sorted(SOLUTION_FILE)

    commands.add_parser("list", help="list the tasks")

    prepare = commands.add_parser("prepare", help="create a workspace")
    prepare.add_argument("task")
    prepare.add_argument("dest", type=Path)
    prepare.add_argument("--lang", required=True, choices=langs)
    prepare.add_argument("--port", type=int)
    prepare.add_argument("--manual", type=Path)

    check = commands.add_parser("check", help="check a workspace")
    check.add_argument("task")
    check.add_argument("workspace", type=Path)
    check.add_argument("--lang", required=True, choices=langs)

    record = commands.add_parser("record", help="check a workspace and record it")
    record.add_argument("exam_dir", type=Path)
    record.add_argument("task")
    record.add_argument("workspace", type=Path)
    record.add_argument("--lang", required=True, choices=langs)
    record.add_argument("--model", required=True)
    record.add_argument("--run", required=True, type=_count)
    record.add_argument("--corrections", type=_count)

    triage = commands.add_parser("triage", help="say why a run failed")
    triage.add_argument("exam_dir", type=Path)
    triage.add_argument("task")
    triage.add_argument("lang", choices=langs)
    triage.add_argument("run", type=_count)
    triage.add_argument("--as", dest="triage", required=True, choices=TRIAGE)
    triage.add_argument("--note", default="")

    retire = commands.add_parser("retire", help="stop counting the runs of a task")
    retire.add_argument("exam_dir", type=Path)
    retire.add_argument("task")
    retire.add_argument("--lang", required=True, choices=langs)
    retire.add_argument("--reason", required=True)

    report = commands.add_parser("report", help="write report.md")
    report.add_argument("exam_dir", type=Path)
    return parser


def _record(args: argparse.Namespace, root: Path | None) -> None:
    """Check and measure a workspace, then store the run and its solution."""
    task = load_task(args.task, root)
    result = check_workspace(task, args.workspace, lang=args.lang)
    solution = args.workspace / SOLUTION_FILE[args.lang]
    size = measure(solution, args.lang)
    exam_dir = args.exam_dir.resolve()
    record = RunRecord(
        exam=exam_dir.name,
        task=task.id,
        kind=task.kind,
        lang=args.lang,
        model=args.model,
        run=args.run,
        passed=result.passed,
        failures=list(result.failures),
        corrections=args.corrections,
        tokens=size.tokens,
        lines=size.lines,
    )
    # First the record: it refuses a run that exists, whose copy must stay.
    append_record(exam_dir, record)
    if solution.is_file():
        name = f"{task.id}.{args.lang}.{args.run}{solution.suffix}"
        (exam_dir / "solutions").mkdir(exist_ok=True)
        shutil.copyfile(solution, exam_dir / "solutions" / name)
    print(f"recorded: {'passed' if result.passed else 'failed'}")


def _execute(args: argparse.Namespace, root: Path | None) -> int:
    """Carry out a parsed command and return the exit status."""
    if args.command == "list":
        for task in load_tasks(root):
            port = "port" if task.needs_port else "-"
            print(f"{task.id}  {task.kind}  {task.mode}  {port}  {task.title}")
    elif args.command == "prepare":
        task = load_task(args.task, root)
        prepare_workspace(
            task, args.dest, lang=args.lang, port=args.port, manual=args.manual
        )
    elif args.command == "check":
        task = load_task(args.task, root)
        result = check_workspace(task, args.workspace, lang=args.lang)
        size = measure(args.workspace / SOLUTION_FILE[args.lang], args.lang)
        verdict = {
            "passed": result.passed,
            "failures": list(result.failures),
            "tokens": size.tokens,
            "lines": size.lines,
        }
        # ASCII only, so that any console can print it.
        print(json.dumps(verdict, indent=2))
        return 0 if result.passed else 1
    elif args.command == "record":
        _record(args, root)
    elif args.command == "triage":
        set_triage(
            args.exam_dir, args.task, args.lang, args.run, args.triage, args.note
        )
    elif args.command == "retire":
        task = load_task(args.task, root)
        retire_runs(args.exam_dir, task.id, args.lang, args.reason)
    else:
        text = render_report(args.exam_dir, root)
        path = args.exam_dir / "report.md"
        path.write_text(text, encoding="utf-8", newline="\n")
    return 0


def main(argv: Sequence[str] | None = None, *, root: Path | None = None) -> int:
    """Run the command line; ``root`` replaces the task directory in tests."""
    args = _parser().parse_args(argv)
    try:
        return _execute(args, root)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
    except Exception:  # a defect of the exam: show where it is
        traceback.print_exc()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

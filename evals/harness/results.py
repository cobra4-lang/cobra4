"""Recorded runs of an exam and the report made from them."""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import median

from evals.harness.tasks import load_tasks

EXAM_FAULT = "exam fault"
# Why a run failed. The first three causes are attributable to cobra4.
TRIAGE = (
    "language defect",
    "manual gap",
    "misleading message",
    "model error",
    EXAM_FAULT,
)

_ARMS = (("cobra4", "cobra4"), ("python", "Python"))  # key and heading
_NEEDED = 11  # tasks, of twelve, that the gate wants solved in cobra4


@dataclass
class RunRecord:
    """One run: one examinee on one task in one language."""

    exam: str
    task: str
    kind: str
    lang: str
    model: str
    run: int
    passed: bool
    failures: list[str]
    corrections: int | None
    tokens: int | None
    lines: int
    triage: str = ""
    note: str = ""
    not_counted: str = ""  # why the run does not count; empty when it does


def _line(record: RunRecord) -> str:
    """Return the line of ``runs.jsonl`` that holds ``record``."""
    return json.dumps(asdict(record), ensure_ascii=False) + "\n"


def load_records(exam_dir: Path) -> list[RunRecord]:
    """Return the recorded runs in the order they were made."""
    path = exam_dir / "runs.jsonl"
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").split("\n")
    try:
        return [RunRecord(**json.loads(line)) for line in lines if line.strip()]
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{path} holds a line that is not a run: {exc}") from exc


def _find(records: list[RunRecord], task: str, lang: str, run: int) -> RunRecord | None:
    """Return the record of one run, if there is one."""
    for record in records:
        if (record.task, record.lang, record.run) == (task, lang, run):
            return record
    return None


def append_record(exam_dir: Path, record: RunRecord) -> None:
    """Add a run to ``runs.jsonl``; a run is recorded only once."""
    if _find(load_records(exam_dir), record.task, record.lang, record.run):
        run = f"{record.task} {record.lang} {record.run}"
        raise ValueError(f"run {run} is already recorded in {exam_dir}")
    exam_dir.mkdir(parents=True, exist_ok=True)
    path = exam_dir / "runs.jsonl"
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(_line(record))


def _replace_records(exam_dir: Path, changed: Iterable[RunRecord]) -> None:
    """Write new lines for the ``changed`` runs and keep the others as they are.

    What is recorded is evidence, so a line that does not change is copied
    byte for byte, also when it was written before a field was added.
    """
    new = {(run.task, run.lang, run.run): _line(run) for run in changed}
    path = exam_dir / "runs.jsonl"
    lines = path.read_bytes().splitlines(keepends=True)
    for index, line in enumerate(lines):
        if line.strip():
            old = RunRecord(**json.loads(line))
            text = new.get((old.task, old.lang, old.run))
            if text is not None:
                lines[index] = text.encode("utf-8")
    # Replace the file in one step, so that a crash cannot lose the runs.
    partial = exam_dir / "runs.jsonl.tmp"
    partial.write_bytes(b"".join(lines))
    os.replace(partial, path)


def set_triage(
    exam_dir: Path, task: str, lang: str, run: int, triage: str, note: str
) -> None:
    """Store why a run failed; a run failed by the exam no longer counts."""
    if triage not in TRIAGE:
        raise ValueError(f"unknown triage {triage!r}, expected one of {TRIAGE}")
    record = _find(load_records(exam_dir), task, lang, run)
    if record is None:
        raise ValueError(f"no run {task} {lang} {run} in {exam_dir}")
    if record.passed:
        raise ValueError(f"run {task} {lang} {run} passed, there is nothing to triage")
    record.triage, record.note = triage, note
    # The reason of a retired run stays. Without one the cause alone decides,
    # so that a cause given by mistake can be corrected.
    if record.not_counted in ("", EXAM_FAULT):
        record.not_counted = EXAM_FAULT if triage == EXAM_FAULT else ""
    _replace_records(exam_dir, [record])


def retire_runs(exam_dir: Path, task: str, lang: str, reason: str) -> None:
    """Stop counting the runs of a task in one language recorded so far.

    Runs retired before keep the reason they were given then.
    """
    reason = " ".join(reason.split())
    if not reason:
        raise ValueError("a reason is needed to retire runs")
    if reason == EXAM_FAULT:  # would read as the cause of a single run
        raise ValueError(f"{reason!r} is a cause for triage, not a reason to retire")
    runs = [
        record
        for record in load_records(exam_dir)
        if (record.task, record.lang) == (task, lang)
        and record.not_counted in ("", EXAM_FAULT)
    ]
    if not runs:
        raise ValueError(f"no run of {task} {lang} is left to retire in {exam_dir}")
    for record in runs:
        record.not_counted = reason
    _replace_records(exam_dir, runs)


@dataclass(frozen=True)
class _Arm:
    """The runs of one task in one language, summed up."""

    passed: int
    total: int
    tokens: float | None  # median over the passed runs, if all were measured

    @property
    def solved(self) -> bool:
        """More than half of the runs pass; a tie is not enough."""
        return 2 * self.passed > self.total

    def cells(self) -> list[str]:
        """Return the three table cells of this arm."""
        if self.total == 0:
            return ["-", "-", "-"]
        tokens = "-" if self.tokens is None else f"{self.tokens:g}"
        return ["yes" if self.solved else "no", f"{self.passed}/{self.total}", tokens]


def _sum_up(records: Iterable[RunRecord]) -> _Arm:
    """Sum up the runs of one arm of one task."""
    runs = list(records)
    passed = [run for run in runs if run.passed]
    sizes = [run.tokens for run in passed if run.tokens is not None]
    return _Arm(
        len(passed),
        len(runs),
        median(sizes) if sizes and len(sizes) == len(passed) else None,
    )


def _corrections(records: Iterable[RunRecord]) -> str:
    """Return the sum of the corrections, and how many runs do not tell theirs."""
    counts = [record.corrections for record in records]
    known = [count for count in counts if count is not None]
    if not counts:
        return "no run"
    if not known:
        return "not recorded"
    missing = len(counts) - len(known)
    note = f" (no number for {missing} of {len(counts)} runs)" if missing else ""
    return f"{sum(known)}{note}"


def _table(rows: Iterable[list[str]]) -> list[str]:
    """Return the lines of a Markdown table; the first row is the heading."""
    lines = ["| " + " | ".join(row) + " |" for row in rows]
    lines.insert(1, "|" + " --- |" * (lines[0].count("|") - 1))
    return lines


def _gate(
    records: list[RunRecord], solved: int, home: tuple[float, float], complete: bool
) -> list[str]:
    """Return the lines on the three conditions for a release.

    ``home`` holds the tokens of both arms; it decides nothing unless it is
    ``complete``, with every task that belongs in it.
    """
    failed = [run for run in records if run.lang == "cobra4" and not run.passed]
    ours = sum(run.triage in TRIAGE[:3] for run in failed)
    open_ = sum(not run.triage for run in failed)
    first = "not met" if ours else "undecided" if open_ else "met"
    second = "met" if solved >= _NEEDED else "not met"
    third = "undecided"
    if complete and all(home):
        third = "smaller" if home[0] < home[1] else "not smaller"
    return [
        f"1. Failed cobra4 runs attributable to cobra4: {ours}, "
        f"not triaged: {open_} (wanted: 0 and 0): {first}.",
        f"2. Tasks solved in cobra4: {solved} (wanted: {_NEEDED} of 12): {second}.",
        f"3. cobra4 solutions of the home tasks against the Python ones: {third}.",
    ]


def _by_run(records: Iterable[RunRecord]) -> list[RunRecord]:
    """Return the runs sorted by task, language and number."""
    return sorted(records, key=lambda run: (run.task, run.lang, run.run))


def _verdict(record: RunRecord) -> str:
    """Return the triage of a failed run with its note, on one line."""
    note = f" ({' '.join(record.note.split())})" if record.note.strip() else ""
    return (record.triage or "not triaged") + note


def _left_out(records: list[RunRecord]) -> list[str]:
    """Return the section on the runs that do not count, if there are any."""
    if not records:
        return []
    lines = ["", "## Runs not counted", ""]
    for record in _by_run(records):
        verdict = "passed" if record.passed else f"failed, {_verdict(record)}"
        lines.append(
            f"- {record.task}, {record.lang}, run {record.run}: {verdict}. "
            f"Not counted: {record.not_counted}"
        )
    return lines


def render_report(exam_dir: Path, root: Path | None = None) -> str:
    """Return the report of an exam, in Markdown.

    Every figure comes from the runs that count. The others are only listed,
    and a task that has no other runs keeps its row in the table. ``root`` is
    the directory of the tasks, needed to name those that have no run.
    """
    everything = load_records(exam_dir)
    if not everything:
        raise ValueError(f"no runs are recorded in {exam_dir}")
    records = [record for record in everything if not record.not_counted]
    heading = ["Task", "Kind"]
    for _key, title in _ARMS:
        heading += [f"{title} solved", f"{title} runs", f"{title} tokens"]
    rows = [heading]
    solved = {key: 0 for key, _title in _ARMS}
    counted, totals = 0, [0.0, 0.0]
    unmeasured: list[str] = []
    kinds = {record.task: record.kind for record in everything}
    for task, kind in sorted(kinds.items()):
        arms = [
            _sum_up(run for run in records if (run.task, run.lang) == (task, key))
            for key, _title in _ARMS
        ]
        rows.append([task, kind, *arms[0].cells(), *arms[1].cells()])
        for (key, _title), arm in zip(_ARMS, arms):
            solved[key] += arm.solved
        # Sizes compare only where both programs work.
        if kind != "home" or not all(arm.solved for arm in arms):
            continue
        sizes = [arm.tokens for arm in arms if arm.tokens is not None]
        if len(sizes) == len(arms):
            counted += 1
            totals = [total + size for total, size in zip(totals, sizes)]
        else:
            unmeasured.append(task)

    absent = [task.id for task in load_tasks(root) if task.id not in kinds]
    corrections = [
        f"{title} {_corrections(run for run in records if run.lang == key)}"
        for key, title in _ARMS
    ]
    exams = ", ".join(sorted({record.exam for record in everything}))
    models = ", ".join(sorted({record.model for record in records})) or "none"
    lines = [f"# Exam {exams}", "", f"Model: {models}. Runs: {len(records)}.", ""]
    lines += _table(rows)
    lines += [
        "",
        "Tokens are the median over the runs that passed.",
        "",
        "## Totals",
        "",
        f"- Tasks solved, of {len(kinds)}: "
        f"cobra4 {solved['cobra4']}, Python {solved['python']}.",
        *([f"- Tasks with no run: {', '.join(absent)}."] if absent else []),
        f"- Tokens over the {counted} home tasks solved and measured in both arms: "
        f"cobra4 {totals[0]:g}, Python {totals[1]:g}.",
        "- Solved in both arms but not measured: "
        f"{', '.join(unmeasured) or 'none'}.",
        f"- Corrections over the runs that count: {', '.join(corrections)}.",
        "",
        "## Gate",
        "",
        *_gate(records, solved["cobra4"], (totals[0], totals[1]), not unmeasured),
        "",
        "## Failed runs",
        "",
    ]
    failed = [record for record in records if not record.passed]
    for record in _by_run(failed):
        lines.append(
            f"- {record.task}, {record.lang}, run {record.run}: {_verdict(record)}"
        )
        # One line per failure, whatever text the program under test produced.
        lines += [f"  - {' '.join(failure.split())}" for failure in record.failures]
    if not failed:
        lines.append("None.")
    lines += _left_out([record for record in everything if record.not_counted])
    lines += [
        "",
        "Read this with `notes.md`, beside it: how the exam was run, and what these "
        "figures cannot say.",
    ]
    return "\n".join(lines) + "\n"

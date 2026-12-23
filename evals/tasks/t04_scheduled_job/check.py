"""Checker of t04_scheduled_job: changes the sensor and follows both files.

The program runs once, through a list of steps. A step sets the content of the
sensor and ends when the program has recorded it, so every content is read at
least once, however late the program runs. The next change comes right after a
new line, when the next reading is about a second away. All waits are counted
from something the program did, except the one for its first line.
"""

import json
import os
import re
import statistics
import time
from dataclasses import dataclass

from evals.harness.api import Expect

START_LIMIT = 20.0  # seconds from the start of the program to its first line
LINE_LIMIT = 4.0  # seconds to wait for a line that is due within one
SUMMARY_LIMIT = 7.0  # seconds to wait for a summary that is due within four
POLL = 0.05  # seconds between two looks at the files
PATIENCE = 2  # steps that may fail before the others are left out
LAG = 1.5  # a summary counts at least the lines that are older than this

ERROR = "error"


@dataclass(frozen=True)
class Step:
    """A content of sensor.txt and what the program must make of it."""

    text: str | None  # None: the file is missing
    wanted: int | str  # the value of the line, or ERROR
    summary: bool = False  # whether to wait also for a summary of that line


# An empty file at first, so a summary of nulls. Then a negative number alone,
# so a maximum that starts at 0 is wrong. Then bad contents around good ones:
# neither the smallest nor the largest value is the last one, and the last is 0,
# a value like any other. Errors follow it: "last" is not simply the last line.
STEPS = [
    Step("", ERROR, True),
    Step("-4", -4, True),
    Step("  25 \n", 25),
    Step("oops\n", ERROR),
    Step("0\n", 0),
    Step("12.5\n", ERROR),
    Step("1_000\n", ERROR),
    Step(None, ERROR),
]
LETTERS = {-4: "a", 25: "b", 0: "c", ERROR: "e"}
# One error is tolerated while a value replaces another: at that moment the file
# may be impossible to read, which the statement calls a bad reading.
ORDER = re.compile(r"e+a+e?b+e+c+e+")


def kind(line):
    """Return the value of a line, ERROR for an error line, else None."""
    if isinstance(line, dict):
        value = line.get("value")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return value
        if "error" in line:
            return ERROR
    return None


def summarize(lines):
    """Return the summary that a program must write after these lines."""
    values = [kind(line) for line in lines if kind(line) not in (ERROR, None)]
    return {
        "count": len(lines),
        "min": min(values, default=None),
        "max": max(values, default=None),
        "last": values[-1] if values else None,
    }


def change_sensor(workdir, text):
    """Replace sensor.txt in one step, or remove it when ``text`` is None.

    Return ``False`` when the program does not let go of the file.
    """
    path = workdir / "sensor.txt"
    fresh = workdir / "sensor.new"
    if text is not None:
        fresh.write_bytes(text.encode("utf-8"))
    # Windows refuses both while the program has the file open.
    for _attempt in range(100):
        try:
            if text is None:
                path.unlink(missing_ok=True)
            else:
                os.replace(fresh, path)
            return True
        except PermissionError:
            time.sleep(0.01)
    return False


class Watcher:
    """Follows the files of the running program."""

    def __init__(self, workdir, daemon):
        """Start with nothing seen."""
        self.workdir = workdir
        self.daemon = daemon
        self.lines = []  # parsed lines, None for one that is not JSON
        self.seen = []  # when each line was first seen
        self.summaries = []  # (summary, fewest and most lines it may count)
        self._stamp = self._read_stamp = None

    def wait(self, condition, limit):
        """Look at the files until ``condition()`` holds; tell whether it does."""
        deadline = time.monotonic() + limit
        while True:
            running = self.daemon.alive()
            self.look()
            if condition():
                return True
            if not running or time.monotonic() > deadline:
                return False
            time.sleep(POLL)

    def look(self):
        """Read what is new in both files."""
        # The summary first: the lines it counts are then all on disk.
        summary = self._new_summary()
        try:
            data = (self.workdir / "readings.jsonl").read_bytes()
        except OSError:
            data = b""
        # What follows the last line feed is still being written.
        complete = [part for part in data.split(b"\n")[:-1] if part.strip()]
        for part in complete[len(self.lines) :]:
            try:
                self.lines.append(json.loads(part))
            except ValueError:
                self.lines.append(None)
            self.seen.append(time.monotonic())
        if summary is not None:
            old = sum(seen < time.monotonic() - LAG for seen in self.seen)
            self.summaries.append((summary[0], old, len(self.lines)))

    def covers(self, *wanted):
        """Tell whether the newest summary counts lines of these kinds in turn."""
        kinds = [kind(line) for line in self.lines]
        last = -1
        for item in wanted:
            if item not in kinds[last + 1 :]:
                return False
            last = kinds.index(item, last + 1)
        if not self.summaries:
            return False
        newest = self.summaries[-1][0]
        count = newest.get("count") if isinstance(newest, dict) else None
        return isinstance(count, int) and count > last

    def recorded(self, wanted, before):
        """Tell whether a line after the first ``before`` ones has this kind."""
        return wanted in [kind(line) for line in self.lines[before:]]

    def _new_summary(self):
        """Return the content of summary.json in a tuple when it is new.

        The file is read once after each change, and only when it has not
        changed since the previous look. So a half-written file is not judged,
        and a program that replaces the file does not find it open.
        """
        path = self.workdir / "summary.json"
        try:
            status = path.stat()
            stamp = (status.st_mtime_ns, status.st_size)
            settled = stamp == self._stamp
            self._stamp = stamp
            if not settled or stamp == self._read_stamp:
                return None
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            return None
        self._read_stamp = stamp
        try:
            return (json.loads(text),)
        except ValueError:
            return (text,)


def judge_lines(expect, watch):
    """Judge content, order and pace of readings.jsonl."""
    lines = watch.lines
    seqs = [line.get("seq") if isinstance(line, dict) else None for line in lines]
    expect.equal(seqs, list(range(1, len(lines) + 1)), "readings.jsonl: seq")
    for number, line in enumerate(lines, start=1):
        wanted = {"seq": line.get("seq") if isinstance(line, dict) else number}
        if kind(line) in (None, ERROR):
            wanted["error"] = "bad reading"
        else:
            wanted["value"] = kind(line)
        expect.equal(line, wanted, f"readings.jsonl: line {number}")
    kinds = [kind(line) for line in lines]
    expect.that(
        ORDER.fullmatch("".join(LETTERS.get(item, "?") for item in kinds)) is not None,
        f"readings.jsonl: the lines do not follow the changes of sensor.txt: {kinds}",
    )
    gaps = [later - sooner for sooner, later in zip(watch.seen, watch.seen[1:])]
    median = statistics.median(gaps) if gaps else 1.0
    expect.that(
        0.6 <= median <= 1.6,
        f"readings.jsonl: the median interval is {median:.2f} seconds",
    )


def judge_summaries(expect, watch):
    """Compare every summary with the lines it says it covers."""
    for number, (summary, least, most) in enumerate(watch.summaries, start=1):
        what = f"summary.json, version {number}"
        count = summary.get("count") if isinstance(summary, dict) else None
        if not isinstance(count, int) or not least <= count <= most:
            expect.that(
                False,
                f"{what}: count is not a number of lines from {least} to {most}: "
                f"{summary!r:.200}",
            )
            continue
        expect.equal(summary, summarize(watch.lines[:count]), what)
    # One version may come at the start and one late; more is another schedule.
    elapsed = time.monotonic() - watch.seen[0]
    expect.that(
        len(watch.summaries) <= elapsed / 3 + 2,
        f"summary.json: written {len(watch.summaries)} times in {elapsed:.1f} seconds",
    )


def last_words(daemon):
    """Stop the program and return the end of its error output."""
    text = daemon.stop().stderr.strip()
    return f"; it said: {text[-300:]}" if text else ""


def follow_steps(expect, watch):
    """Take the program through the steps; the first content is already set."""
    failed = 0
    before = 0  # lines there were when the step began
    for step in STEPS:
        shown = "removed" if step.text is None else f"set to {step.text!r}"
        if step is not STEPS[0]:
            before = len(watch.lines)
            if not expect.that(
                change_sensor(watch.workdir, step.text),
                f"sensor.txt cannot be {shown}: the program keeps it open",
            ):
                return
        found = watch.wait(lambda: watch.recorded(step.wanted, before), LINE_LIMIT)
        expect.that(
            found,
            f"readings.jsonl: no line with {step.wanted} within {LINE_LIMIT:.0f} "
            f"seconds after sensor.txt was {shown}",
        )
        if found and step.summary:
            found = watch.wait(lambda: watch.covers(step.wanted), SUMMARY_LIMIT)
            expect.that(
                found,
                f"summary.json: none within {SUMMARY_LIMIT:.0f} seconds covers the "
                f"line written after sensor.txt was {shown}",
            )
        failed += not found
        if failed == PATIENCE:
            expect.that(False, "the changes of sensor.txt that remained were left out")
            return
    expect.that(
        watch.wait(lambda: watch.covers(0, ERROR), SUMMARY_LIMIT),
        "summary.json: none covers the value 0 and an error after it",
    )


def check(sol):
    """Let the program run through all steps, then judge what it wrote."""
    expect = Expect()
    change_sensor(sol.workdir, STEPS[0].text)
    with sol.start() as daemon:
        watch = Watcher(sol.workdir, daemon)
        if not watch.wait(lambda: watch.lines, START_LIMIT):
            reason = (
                f"readings.jsonl: no complete line within {START_LIMIT:.0f} seconds "
                "of the start, so sensor.txt was never changed"
            )
            expect.that(False, reason + last_words(daemon))
            return expect.result()
        follow_steps(expect, watch)
        if not daemon.alive():
            expect.that(False, "the program ended by itself" + last_words(daemon))
    judge_lines(expect, watch)
    judge_summaries(expect, watch)
    return expect.result()

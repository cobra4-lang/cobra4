"""Checker of t04_scheduled_job: changes the sensor and follows both files.

The first run goes through a list of steps. A step sets the content of the
sensor and ends when the program has recorded it, so every content is read at
least once, however late the program runs. The next change comes right after a
new line, when the next reading is about a second away. All waits are counted
from something the program did, except the one for its first line. A short second
run shows a single positive number, which the first run cannot.
"""

import itertools
import json
import os
import statistics
import time
from dataclasses import dataclass

from evals.harness.api import CheckResult, Expect

START_LIMIT = 30.0  # seconds from the start of the program to its first line
LINE_LIMIT = 4.0  # seconds to wait for a line that is due within one
SUMMARY_LIMIT = 5.0  # seconds from a line to a summary, and between two summaries
# Seconds that summary.json may be empty without a break. A rewrite empties the
# file for an instant before it writes, and that is forgiven: one second is far
# more than a writer needs that is held up in between. It is far less than the
# three seconds between two summaries, so a program that keeps the file empty for
# a good part of that time, when a summary must be on disk, is not forgiven.
EMPTY_LIMIT = 1.0
POLL = 0.05  # seconds between two looks at the files
PATIENCE = 2  # steps that may fail before the others are left out
LAG = 1.5  # a summary counts at least the lines that are older than this

ERROR = "error"
DIRECTORY = "a directory"


@dataclass(frozen=True)
class Step:
    """A content of sensor.txt and what the program must make of it."""

    # None: the file is missing; DIRECTORY: it is a directory; bytes: not UTF-8.
    text: str | bytes | None
    wanted: int | str  # the value of the line, or ERROR
    counted: tuple = ()  # wait for a summary that counts such lines, in this order


# An empty file at first, so a summary of nulls. Then a negative number alone
# among errors until a summary shows it, so a maximum that starts at 0 is wrong.
# The last value, 0, is neither the smallest nor the largest, and errors follow
# it: "last" is not simply the last line. No value directly follows another one.
STEPS = [
    Step("", ERROR, (ERROR,)),
    Step("-4", -4),
    Step("oops\n", ERROR),
    Step("12.5\n", ERROR),
    Step("1_000\n", ERROR, (-4,)),
    Step("  25 \r\n", 25),
    Step("+5\n", ERROR),
    Step("0\n", 0),
    Step("1 2\n", ERROR),
    Step("\u0664\u0662\n", ERROR),
    Step(b"\xff7\n", ERROR),
    Step(DIRECTORY, ERROR),
    Step(None, ERROR, (0, ERROR)),
]
# A minimum that starts at 0 shows only when every value is positive.
SECOND_RUN = [Step("21\n", 21, (21,))]


def expected_order(steps):
    """Return the kinds of line that the steps produce, repetitions left out."""
    order = []
    for step in steps:
        if order[-1:] != [step.wanted]:
            order.append(step.wanted)
    return order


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


def remove(path):
    """Remove a file or an empty directory, if there is one."""
    if path.is_dir():
        path.rmdir()
    else:
        path.unlink(missing_ok=True)


def insist(action, *args):
    """Call something that Windows refuses while a file is open elsewhere.

    Return ``False`` when it is still refused after a second.
    """
    for _attempt in range(100):
        try:
            action(*args)
            return True
        except PermissionError:
            time.sleep(0.01)
    return False


def change_sensor(workdir, text):
    """Give sensor.txt a content, in one step when it is a file before and after.

    Return ``False`` when the program does not let go of the file.
    """
    path = workdir / "sensor.txt"
    if text is None:
        return insist(remove, path)
    if text == DIRECTORY:
        return insist(remove, path) and insist(path.mkdir)
    fresh = workdir / "sensor.new"
    fresh.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    return insist(os.replace, fresh, path)


def whole(value):
    """Return a whole number as an integer, None for anything else.

    ``4.0`` is a whole number: some languages write every number like that.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value) if value == value // 1 else None


class Watcher:
    """Follows the files of the running program."""

    def __init__(self, workdir, daemon):
        """Start with nothing seen."""
        self.workdir = workdir
        self.daemon = daemon
        self.lines = []  # parsed lines, None for one that is not JSON
        self.seen = []  # when each line was first seen
        self.summaries = []  # (summary, fewest and most lines it may count)
        self.noticed = []  # when each summary was first seen
        self.longest_empty = 0.0  # seconds summary.json was empty without a break
        self._empty_since = None  # the first look of the current stretch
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
            self.noticed.append(time.monotonic())

    def covers(self, wanted):
        """Tell whether the newest summary counts lines of these kinds in turn."""
        kinds = [kind(line) for line in self.lines]
        index = -1
        for item in wanted:
            if item not in kinds[index + 1 :]:
                return False
            index = kinds.index(item, index + 1)
        if not self.summaries:
            return False
        newest = self.summaries[-1][0]
        count = whole(newest.get("count")) if isinstance(newest, dict) else None
        return count is not None and count > index

    def recorded(self, wanted, before):
        """Tell whether a line after the first ``before`` ones has this kind."""
        return wanted in [kind(line) for line in self.lines[before:]]

    def _note_empty(self):
        """Count this look, which found an empty summary.json, to a stretch.

        The length is brought up to date at every such look, so a stretch that
        is still open when the watch ends counts too.
        """
        now = time.monotonic()
        if self._empty_since is None:
            self._empty_since = now
        self.longest_empty = max(self.longest_empty, now - self._empty_since)

    def _new_summary(self):
        """Return the content of summary.json in a tuple when it is new.

        The file is read once after each change, and only when it has not
        changed since the previous look. So a half-written file is not judged,
        and a program that replaces the file does not find it open.

        An empty file is never new: a program that rewrites the file empties it
        first, and may be held up before it writes. The content is read once it
        is there. This is forgiven for ``EMPTY_LIMIT`` seconds only: how long the
        file stays empty is measured here and judged with the summaries.
        """
        path = self.workdir / "summary.json"
        try:
            status = path.stat()
            stamp = (status.st_mtime_ns, status.st_size)
            settled = stamp == self._stamp
            self._stamp = stamp
            if not status.st_size:
                self._note_empty()
                return None
            self._empty_since = None
            if not settled or stamp == self._read_stamp:
                return None
            data = path.read_bytes()
            if not data:  # emptied since the look at its size
                self._note_empty()
                return None
            text = data.decode("utf-8-sig")
        except (OSError, UnicodeDecodeError):
            self._empty_since = None  # a file that is missing is not empty
            return None
        self._read_stamp = stamp
        try:
            return (json.loads(text),)
        except ValueError:
            return (text,)


def judge_lines(expect, watch, steps):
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
    found = [item for item, _group in itertools.groupby(kinds)]
    expect.equal(found, expected_order(steps), "readings.jsonl: order of the lines")
    gaps = [later - sooner for sooner, later in zip(watch.seen, watch.seen[1:])]
    median = statistics.median(gaps) if gaps else 1.0
    expect.that(
        0.6 <= median <= 1.6,
        f"readings.jsonl: the median interval is {median:.2f} seconds",
    )


def judge_summaries(expect, watch):
    """Compare every summary with the lines it covers, and judge the schedule."""
    for number, (summary, least, most) in enumerate(watch.summaries, start=1):
        what = f"summary.json, version {number}"
        count = whole(summary.get("count")) if isinstance(summary, dict) else None
        if count is None or not least <= count <= most:
            expect.that(
                False,
                f"{what}: count is not a number of lines from {least} to {most}: "
                f"{summary!r:.200}",
            )
            continue
        expect.equal(summary, summarize(watch.lines[:count]), what)
    expect.that(
        watch.longest_empty <= EMPTY_LIMIT,
        f"summary.json: empty for {watch.longest_empty:.1f} seconds, the limit is "
        f"{EMPTY_LIMIT:.0f}",
    )
    for sooner, later in itertools.pairwise(watch.noticed):
        expect.that(
            later - sooner <= SUMMARY_LIMIT,
            f"summary.json: {later - sooner:.1f} seconds between two versions, the "
            f"limit is {SUMMARY_LIMIT:.0f}",
        )
    # Between any two versions, not only over the whole run.
    for first, last in itertools.combinations(range(len(watch.noticed)), 2):
        stretch = watch.noticed[last] - watch.noticed[first]
        written = last - first + 1
        if not expect.that(
            written <= stretch / 3 + 2,
            f"summary.json: written {written} times in {stretch:.1f} seconds",
        ):
            break


def last_words(daemon):
    """Stop the program and return the end of its error output."""
    text = daemon.stop().stderr.strip()
    return f"; it said: {text[-300:]}" if text else ""


def follow_steps(expect, watch, steps):
    """Take the program through the steps; the first content is already set.

    Return ``False`` when steps were left out.
    """
    failed = 0
    before = 0  # lines there were when the step began
    for step in steps:
        shown = "removed" if step.text is None else f"set to {step.text!r}"
        if step is not steps[0]:
            before = len(watch.lines)
            if not expect.that(
                change_sensor(watch.workdir, step.text),
                f"sensor.txt cannot be {shown}: the program keeps it open",
            ):
                return False
        found = watch.wait(lambda: watch.recorded(step.wanted, before), LINE_LIMIT)
        expect.that(
            found,
            f"readings.jsonl: no line with {step.wanted} within {LINE_LIMIT:.0f} "
            f"seconds after sensor.txt was {shown}",
        )
        if found and step.counted:
            found = watch.wait(lambda: watch.covers(step.counted), SUMMARY_LIMIT)
            expect.that(
                found,
                f"summary.json: none within {SUMMARY_LIMIT:.0f} seconds covers a line "
                f"with {' and then '.join(map(str, step.counted))}",
            )
        failed += not found
        if failed == PATIENCE and step is not steps[-1]:
            expect.that(False, "the changes of sensor.txt that remained were left out")
            return False
    return True


def one_run(sol, steps):
    """Start the program, take it through steps, judge what it wrote.

    Return the result, and whether the program went through all the steps.
    """
    expect = Expect()
    change_sensor(sol.workdir, steps[0].text)
    with sol.start() as daemon:
        watch = Watcher(sol.workdir, daemon)
        if not watch.wait(lambda: watch.lines, START_LIMIT):
            reason = (
                f"readings.jsonl: no complete line within {START_LIMIT:.0f} seconds "
                "of the start, so sensor.txt was never changed"
            )
            expect.that(False, reason + last_words(daemon))
            return expect.result(), False
        complete = follow_steps(expect, watch, steps)
        if not daemon.alive():
            expect.that(False, "the program ended by itself" + last_words(daemon))
            complete = False
    judge_lines(expect, watch, steps)
    judge_summaries(expect, watch)
    return expect.result(), complete


def check(sol):
    """Run the program through all steps, then once more with one number.

    Each run gives its own verdict on what it expected; both must pass.
    """
    first, complete = one_run(sol, STEPS)
    if not complete:
        return CheckResult(False, (*first.failures, "the second run was not started"))
    # The statement promises a start without the files of an earlier run.
    for name in ("readings.jsonl", "summary.json", "sensor.txt"):
        if not insist(remove, sol.workdir / name):
            raise RuntimeError(f"{name} is still in use after the first run")
    second, _complete = one_run(sol, SECOND_RUN)
    later = [f"second run: {failure}" for failure in second.failures]
    return CheckResult(first.passed and second.passed, (*first.failures, *later))

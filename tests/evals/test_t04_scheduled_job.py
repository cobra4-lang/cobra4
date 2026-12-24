"""The checker of t04_scheduled_job accepts the reference, rejects wrong ones."""

import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest

from evals.harness.api import Expect
from evals.harness.tasks import load_checker, load_task
from evals.harness.testing import check_python_source, reference_source

ID = "t04_scheduled_job"

# What the checker says of a program that opens the sensor file once and keeps
# it. Windows does not let anyone replace an open file, so there the change
# itself is refused. Elsewhere it succeeds, and the program never sees it: what
# it holds open is the old file.
KEPT_OPEN = (
    "the program keeps it open"
    if os.name == "nt"
    else "no line with -4 within 4 seconds after sensor.txt was set to '-4'"
)


@dataclass(frozen=True)
class RefusedMedian:
    """A refusal of the pace of the readings, on one side of what is allowed.

    The median is measured, so its digits differ from run to run: a busy
    machine can see a line late, and the next one right after it.
    """

    too_short: bool

    def found_in(self, failures: str) -> bool:
        """Tell whether a median of this side is among the failures."""
        pattern = r"readings\.jsonl: the median interval is (\d+\.\d\d) seconds"
        # The checker allows 0.6 to 1.6 seconds. It prints two digits, so a
        # refused median can read as the limit itself.
        return any(
            median <= 0.6 if self.too_short else median >= 1.6
            for median in map(float, re.findall(pattern, failures))
        )


# name: (fragment of the reference, wrong replacement, word in the failures)
# A measured number has no fixed word: RefusedMedian stands in its place.
VARIANTS = {
    "stops_at_the_bad_reading": (
        'record = {"seq": seq, "error": "bad reading"}',
        "raise",
        "ValueError: not a whole number",
    ),
    "restarts_seq_at_every_run": (
        "seq = len(records) + 1",
        "seq = 1",
        "seq: value[1] is 1",
    ),
    "skips_the_bad_reading": (
        'record = {"seq": seq, "error": "bad reading"}',
        "if seq > 1:\n            return\n"
        '        record = {"seq": seq, "error": "bad reading"}',
        "set to 'oops",
    ),
    "stops_when_the_file_is_missing": (
        "except (OSError, ValueError):",
        "except (PermissionError, IsADirectoryError, ValueError):",
        "was removed",
    ),
    "rounds_a_decimal_number": (
        'raise ValueError("not a whole number")',
        "return int(float(text))",
        "set to '12.5",
    ),
    "keeps_records_in_memory": (
        'out.write(json.dumps(record) + "\\n")',
        'globals().setdefault("kept", []).append(record)',
        "no complete line within 30 seconds",
    ),
    "counts_only_valid_values": (
        '"count": len(records)',
        '"count": len(values)',
        "{'count': 0, 'min': None",
    ),
    "last_is_the_largest": ("values[-1]", "max(values)", "value.last is 25"),
    "last_is_taken_from_the_last_line": (
        "values[-1] if values",
        'records[-1].get("value") if records',
        "value.last is None",
    ),
    "summary_is_out_of_date": (
        'values = [record["value"] for record in records if "value" in record]',
        'records = globals()["records"][:-3]\n'
        '    values = [record["value"] for record in records if "value" in record]',
        "{'count': 1, 'min': None",
    ),
    "summary_at_every_reading": (
        "SUMMARY_PERIOD = 3.0",
        "SUMMARY_PERIOD = 1.0",
        "summary.json: written",
    ),
    "summary_written_once": (
        "next_summary += SUMMARY_PERIOD",
        "next_summary += 1e9",
        "covers a line with -4",
    ),
    "summary_left_empty": (
        "json.dumps(summary)",
        '""',
        "summary.json: none within 5 seconds covers a line with error",
    ),
    "summary_emptied_after_the_first": (
        "json.dumps(summary)",
        'json.dumps(summary) if len(records) < 3 else ""',
        "summary.json: none within 5 seconds covers a line with -4",
    ),
    "summary_emptied_between_two": (
        'Path("summary.json").write_text(json.dumps(summary), encoding="utf-8")',
        'Path("summary.json").write_text(json.dumps(summary), encoding="utf-8")\n'
        "    time.sleep(0.5)\n"
        '    Path("summary.json").write_text("", encoding="utf-8")',
        "summary.json: empty for",
    ),
    "accepts_other_spellings_of_numbers": (
        'raise ValueError("not a whole number")',
        "return int(text)",
        "set to '1_000",
    ),
    "accepts_a_plus_sign": ("-?[0-9]+", "[+-]?[0-9]+", "set to '+5"),
    "accepts_digits_of_other_scripts": ("-?[0-9]+", r"-?\d+", "set to '\u0664\u0662"),
    "stops_when_the_file_is_not_utf8": (
        "except (OSError, ValueError):",
        "except UnicodeDecodeError:\n        raise SystemExit(1)\n"
        "    except (OSError, ValueError):",
        "set to b'\\xff7",
    ),
    "drops_bytes_that_are_not_utf8": (
        'read_text(encoding="utf-8")',
        'read_text(encoding="utf-8", errors="ignore")',
        "set to b'\\xff7",
    ),
    "joins_two_numbers": (
        '.strip(" \\r\\n")',
        '.replace(" ", "").strip()',
        "set to '1 2",
    ),
    "takes_the_first_of_two_numbers": (
        '.strip(" \\r\\n")',
        '.strip().split(" ")[0]',
        "set to '1 2",
    ),
    "carriage_return_is_not_a_line_end": (
        'Path("sensor.txt").read_text(encoding="utf-8").strip(" \\r\\n")',
        'Path("sensor.txt").read_bytes().decode("utf-8").strip(" \\n")',
        "no line with 25 within",
    ),
    "stops_when_the_file_cannot_be_read": (
        "except (OSError, ValueError):",
        "except (FileNotFoundError, ValueError):",
        "set to 'a directory'",
    ),
    "minimum_starts_at_zero": (
        '"min": min(values, default=None)',
        '"min": min(values + [0]) if values else None',
        "second run: summary.json, version 1: value.min is 0",
    ),
    "summary_every_six_seconds": (
        "SUMMARY_PERIOD = 3.0",
        "SUMMARY_PERIOD = 6.0",
        "seconds between two versions",
    ),
    "summary_too_often": (
        "SUMMARY_PERIOD = 3.0",
        "SUMMARY_PERIOD = 2.0",
        "summary.json: written",
    ),
    "maximum_starts_at_zero": (
        '"max": max(values, default=None)',
        '"max": max(values + [0]) if values else None',
        "value.max is 0",
    ),
    "zero_is_not_a_value": (
        "return int(text)",
        "return int(text) or int('zero')",
        "no line with 0 within",
    ),
    "records_only_changes": (
        "    records.append(record)",
        "    records.append(record)\n"
        "    time.sleep(0.01)\n"
        '    now = Path("sensor.txt")\n'
        "    old = now.read_bytes() if now.exists() else None\n"
        "    while old == (now.read_bytes() if now.exists() else None):\n"
        "        time.sleep(0.2)",
        "covers a line with error",
    ),
    "keeps_the_sensor_file_open": (
        'Path("sensor.txt").read_text(encoding="utf-8")',
        'globals().setdefault("kept", open("sensor.txt")).read()',
        KEPT_OPEN,
    ),
    "reads_too_often": (
        "READING_PERIOD = 1.0",
        "READING_PERIOD = 0.4",
        RefusedMedian(too_short=True),
    ),
    "reads_too_seldom": (
        "READING_PERIOD = 1.0",
        "READING_PERIOD = 2.2",
        RefusedMedian(too_short=False),
    ),
}


def test_reference_solution_passes():
    """A correct program passes."""
    result = check_python_source(ID, reference_source(ID))
    assert result.passed, result.failures


def test_first_run_after_one_period_passes():
    """The first run of each job may also come one period after the start."""
    source = reference_source(ID)
    late = source.replace(
        "next_reading = next_summary = time.monotonic()",
        "next_reading = time.monotonic() + READING_PERIOD\n"
        "    next_summary = time.monotonic() + SUMMARY_PERIOD",
    )
    assert late != source
    result = check_python_source(ID, late)
    assert result.passed, result.failures


def test_summary_rewritten_slowly_passes():
    """A program may be held up between emptying the summary and writing it."""
    source = reference_source(ID)
    write = 'Path("summary.json").write_text(json.dumps(summary), encoding="utf-8")'
    # Without this line in the reference, nothing would be held up.
    assert source.count(write) == 1
    # Many looks of the checker find the file empty, for less than its limit.
    slow = source.replace(
        write,
        'Path("summary.json").write_text("", encoding="utf-8")\n'
        "    time.sleep(0.5)\n"
        f"    {write}",
    )
    result = check_python_source(ID, slow)
    assert result.passed, result.failures


def test_whole_numbers_written_as_floats_pass():
    """The statement makes 4 and 4.0 the same number."""
    source = reference_source(ID)
    floats = source.replace('"count": len(records)', '"count": float(len(records))')
    assert floats != source
    result = check_python_source(ID, floats)
    assert result.passed, result.failures


def test_empty_summary_is_not_a_version(tmp_path):
    """The file is empty between emptying and writing, however long that takes."""
    watch = load_checker(load_task(ID)).Watcher(tmp_path, daemon=None)
    path = tmp_path / "summary.json"
    path.write_bytes(b"")
    watch.look()
    watch.look()
    assert watch.summaries == []
    path.write_bytes(b'{"count": 0}')
    watch.look()
    watch.look()
    watch.look()
    assert [summary for summary, _least, _most in watch.summaries] == [{"count": 0}]


def test_summary_emptied_just_before_it_is_read_is_not_a_version(tmp_path, monkeypatch):
    """The program may empty the file after the look at its size."""
    checker = load_checker(load_task(ID))
    watch = checker.Watcher(tmp_path, daemon=None)
    path = tmp_path / "summary.json"
    path.write_bytes(b'{"count": 0}')
    watch.look()
    real_read = Path.read_bytes

    def empty_first(file):
        """Empty the summary, as the program would, then read what was asked."""
        if file == path:
            path.write_bytes(b"")
        return real_read(file)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", empty_first)
        watch.look()
    assert path.read_bytes() == b"" and watch.summaries == []
    path.write_bytes(b'{"count": 12}')
    watch.look()
    watch.look()
    assert [summary for summary, _least, _most in watch.summaries] == [{"count": 12}]


@pytest.mark.parametrize(
    ("looks", "failures"),
    [
        # Each look: the time, and what the file holds then (None: no file).
        ([(10, b""), (10.5, b""), (10.75, b"")], ()),
        # The stretch is still open at the last look.
        (
            [(10, b""), (11, b""), (12.5, b"")],
            ("summary.json: empty for 2.5 seconds, the limit is 1",),
        ),
        # Only the longest one is reported.
        (
            [(10, b""), (11.5, b""), (12, b"{"), (13, b""), (15, b""), (16, b"{}")],
            ("summary.json: empty for 2.0 seconds, the limit is 1",),
        ),
        # Content in between, or no file, ends a stretch.
        ([(10, b""), (10.75, b""), (11, b"{}"), (11.25, b""), (12, b"")], ()),
        ([(10, b""), (10.75, b""), (11, None), (11.25, b""), (12, b"")], ()),
        ([(10, None), (15, None)], ()),
    ],
    ids=["short", "long", "two long", "content between", "removed between", "missing"],
)
def test_summary_may_be_empty_only_for_an_instant(
    tmp_path, monkeypatch, looks, failures
):
    """The time a file stays empty is judged; no empty file is a version."""
    checker = load_checker(load_task(ID))
    clock = SimpleNamespace(now=0.0)
    # The module is a fresh copy, so only its own clock is replaced.
    fake_time = SimpleNamespace(monotonic=lambda: clock.now)
    monkeypatch.setattr(checker, "time", fake_time)
    watch = checker.Watcher(tmp_path, daemon=None)
    path = tmp_path / "summary.json"
    for clock.now, content in looks:
        if content is None:
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(content)
        watch.look()
    expect = Expect()
    checker.judge_summaries(expect, watch)
    assert watch.summaries == []
    assert tuple(expect.result().failures) == failures


def test_empty_program_fails():
    """A program that does nothing fails."""
    assert not check_python_source(ID, "").passed


@pytest.fixture(scope="module")
def verdicts():
    """Check the wrong variants a few at a time: they spend their time waiting."""
    pool = ThreadPoolExecutor(5)
    source = reference_source(ID)
    yield {
        name: pool.submit(check_python_source, ID, source.replace(right, changed))
        for name, (right, changed, _word) in VARIANTS.items()
    }
    pool.shutdown(cancel_futures=True)


@pytest.mark.parametrize("name", VARIANTS)
def test_wrong_variant_fails(name, verdicts):
    """Each wrong variant fails for the reason it is wrong."""
    right, changed, word = VARIANTS[name]
    assert right in reference_source(ID) and right != changed
    result = verdicts[name].result()
    failures = " ".join(result.failures)
    if isinstance(word, RefusedMedian):
        found = word.found_in(failures)
    else:
        found = word in failures
    assert not result.passed and found, result.failures

"""The checker of t04_scheduled_job accepts the reference, rejects wrong ones."""

import os
from concurrent.futures import ThreadPoolExecutor

import pytest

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

# name: (fragment of the reference, wrong replacement, word in the failures)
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
        "median interval is 0.4",
    ),
    "reads_too_seldom": (
        "READING_PERIOD = 1.0",
        "READING_PERIOD = 2.2",
        "median interval is 2.",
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


def test_whole_numbers_written_as_floats_pass():
    """The statement makes 4 and 4.0 the same number."""
    source = reference_source(ID)
    floats = source.replace('"count": len(records)', '"count": float(len(records))')
    assert floats != source
    result = check_python_source(ID, floats)
    assert result.passed, result.failures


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
    assert not result.passed and word in " ".join(result.failures), result.failures

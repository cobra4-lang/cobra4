"""The checker of t04_scheduled_job accepts the reference, rejects wrong ones."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from evals.harness.testing import check_python_source, reference_source

ID = "t04_scheduled_job"

# name: (fragment of the reference, wrong replacement, word in the failures)
VARIANTS = {
    "stops_at_the_bad_reading": (
        'record = {"seq": seq, "error": "bad reading"}',
        "raise",
        "readings",
    ),
    "restarts_seq_at_every_run": ("seq = len(records) + 1", "seq = 1", "seq"),
    "skips_the_bad_reading": (
        'record = {"seq": seq, "error": "bad reading"}',
        "return",
        "readings",
    ),
    "stops_when_the_file_is_missing": (
        "except (OSError, ValueError):",
        "except ValueError:",
        "was removed",
    ),
    "rounds_a_decimal_number": (
        'raise ValueError("not a whole number")',
        "return int(float(text))",
        "readings",
    ),
    "keeps_records_in_memory": (
        'out.write(json.dumps(record) + "\\n")',
        'globals().setdefault("kept", []).append(record)',
        "readings",
    ),
    "counts_only_valid_values": (
        '"count": len(records)',
        '"count": len(values)',
        "summary",
    ),
    "last_is_the_largest": ("values[-1]", "max(values)", "summary"),
    "last_is_taken_from_the_last_line": (
        "values[-1] if values",
        'records[-1].get("value") if records',
        "value.last",
    ),
    "summary_is_out_of_date": (
        'values = [record["value"] for record in records if "value" in record]',
        'records = globals()["records"][:-3]\n'
        '    values = [record["value"] for record in records if "value" in record]',
        "summary",
    ),
    "summary_at_every_reading": (
        "SUMMARY_PERIOD = 3.0",
        "SUMMARY_PERIOD = 1.0",
        "summary",
    ),
    "summary_written_once": (
        "next_summary += SUMMARY_PERIOD",
        "next_summary += 1e9",
        "summary",
    ),
    "accepts_other_spellings_of_numbers": (
        'raise ValueError("not a whole number")',
        "return int(text)",
        "1_000",
    ),
    "accepts_a_plus_sign": ("-?[0-9]+", "[+-]?[0-9]+", "readings"),
    "accepts_digits_of_other_scripts": ("-?[0-9]+", r"-?\d+", "readings"),
    "joins_two_numbers": (".strip()", '.replace(" ", "").strip()', "readings"),
    "takes_the_first_of_two_numbers": (
        ".strip()",
        '.strip().split(" ")[0]',
        "readings",
    ),
    "carriage_return_is_not_a_line_end": (
        'Path("sensor.txt").read_text(encoding="utf-8").strip()',
        'Path("sensor.txt").read_bytes().decode("utf-8").strip(" \\n")',
        "readings",
    ),
    "stops_when_the_file_cannot_be_read": (
        "except (OSError, ValueError):",
        "except (FileNotFoundError, ValueError):",
        "a directory",
    ),
    "minimum_starts_at_zero": (
        '"min": min(values, default=None)',
        '"min": min(values + [0]) if values else None',
        "second run",
    ),
    "summary_every_six_seconds": (
        "SUMMARY_PERIOD = 3.0",
        "SUMMARY_PERIOD = 6.0",
        "summary",
    ),
    "summary_too_often": ("SUMMARY_PERIOD = 3.0", "SUMMARY_PERIOD = 2.0", "summary"),
    "maximum_starts_at_zero": (
        '"max": max(values, default=None)',
        '"max": max(values + [0]) if values else None',
        "summary",
    ),
    "zero_is_not_a_value": (
        "return int(text)",
        "return int(text) or int('zero')",
        "readings",
    ),
    "records_only_changes": (
        "    records.append(record)",
        "    records.append(record)\n"
        "    time.sleep(0.01)\n"
        '    now = Path("sensor.txt")\n'
        "    old = now.read_bytes() if now.exists() else None\n"
        "    while old == (now.read_bytes() if now.exists() else None):\n"
        "        time.sleep(0.2)",
        "readings",
    ),
    "keeps_the_sensor_file_open": (
        'Path("sensor.txt").read_text(encoding="utf-8")',
        'globals().setdefault("kept", open("sensor.txt")).read()',
        "sensor.txt",
    ),
    "reads_too_often": ("READING_PERIOD = 1.0", "READING_PERIOD = 0.4", "interval"),
    "reads_too_seldom": ("READING_PERIOD = 1.0", "READING_PERIOD = 2.0", "interval"),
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

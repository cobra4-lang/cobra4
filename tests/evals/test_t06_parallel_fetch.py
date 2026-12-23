"""Tests of the exam task t06_parallel_fetch: what its checker accepts and rejects."""

import pytest

from evals.harness.testing import check_python_source, reference_source

ID = "t06_parallel_fetch"


def failures_of(fragment: str, wrong_fragment: str) -> str:
    """Check the reference with one fragment replaced; return the failures."""
    source = reference_source(ID)
    wrong = source.replace(fragment, wrong_fragment)
    assert wrong != source
    result = check_python_source(ID, wrong)
    assert not result.passed
    return " ".join(result.failures)


def test_reference_solution_passes():
    result = check_python_source(ID, reference_source(ID))
    assert result.passed, result.failures


def test_empty_program_fails():
    assert not check_python_source(ID, "").passed


@pytest.mark.parametrize(
    ("fragment", "wrong_fragment", "word"),
    [
        pytest.param(
            "max_workers=len(targets)",
            "max_workers=1",
            "seconds from the first request to the last",
            id="fetches_one_at_a_time",
        ),
        pytest.param(
            "max_workers=len(targets)",
            "max_workers=2",
            "seconds from the first request to the last",
            id="fetches_two_at_a_time",
        ),
        pytest.param(
            "max_workers=len(targets)",
            "max_workers=4",
            "seconds from the first request to the last",
            id="fetches_four_at_a_time",
        ),
        pytest.param(
            "max_workers=len(targets)",
            "max_workers=11",
            "seconds from the first request to the last",
            id="fetches_eleven_at_a_time",
        ),
        pytest.param(
            "json.dumps(results)",
            'json.dumps([entry for entry in results if entry["ok"]])',
            "results.json",
            id="drops_failed_targets",
        ),
        pytest.param(
            "timeout=3.0",
            "timeout=30",
            "seconds from the first request to the end",
            id="waits_for_the_slow_target",
        ),
        pytest.param(
            "timeout=3.0",
            "timeout=1.0",
            "results.json",
            id="gives_up_too_early",
        ),
        pytest.param(
            "timeout=3.0",
            "timeout=0.45",
            "results.json",
            id="gives_up_almost_at_once",
        ),
        pytest.param(
            "timeout=3.0",
            "timeout=6.5",
            "seconds from the first request to the end",
            id="gives_up_too_late",
        ),
        pytest.param(
            "json.dumps(results)",
            'json.dumps(sorted(results, key=lambda entry: not entry["ok"]))',
            "results.json",
            id="loses_the_input_order",
        ),
        pytest.param(
            '"error": reason',
            '"error": ""',
            "results.json",
            id="leaves_the_error_empty",
        ),
        pytest.param(
            "response.raise_for_status()",
            "response.ok or requests.get(API_URL + path, timeout=3.0)\n"
            "        response.raise_for_status()",
            "requests per target",
            id="repeats_failed_requests",
        ),
        pytest.param(
            '"ok": True,',
            '"ok": bool(response.json()["latency_ms"]),',
            "results.json",
            id="takes_a_latency_of_zero_for_a_failure",
        ),
        pytest.param(
            '"ok": True,',
            '"ok": response.json()["latency_ms"] < 2000,',
            "results.json",
            id="judges_by_the_reported_latency",
        ),
        pytest.param(
            'response.json()["latency_ms"]',
            "response.elapsed.total_seconds() * 1000",
            "results.json",
            id="measures_the_latency_itself",
        ),
        pytest.param(
            "response.raise_for_status()",
            "pass",
            "results.json",
            id="ignores_the_status",
        ),
    ],
)
def test_wrong_variant_fails(fragment, wrong_fragment, word):
    assert word in failures_of(fragment, wrong_fragment)


# Gives up /status/turin, a target that answers in time, when CONDITION holds.
GIVES_UP_A_GOOD_TARGET = """\
    seen = Path("seen.txt")
    if CONDITION:
        results[0] = {"path": targets[0], "ok": False, "error": "no answer"}
    seen.touch()
    Path("results.json")"""


def give_up_when(condition: str) -> str:
    """Return the reference, giving up a good target under ``condition``."""
    addition = GIVES_UP_A_GOOD_TARGET.replace("CONDITION", condition)
    source = reference_source(ID)
    changed = source.replace('    Path("results.json")', addition)
    assert changed != source
    return changed


@pytest.mark.parametrize("condition", ["not seen.exists()", "True"])
def test_a_good_target_given_up_fails_without_a_second_run(condition):
    result = check_python_source(ID, give_up_when(condition))
    assert not result.passed and "results.json" in " ".join(result.failures)

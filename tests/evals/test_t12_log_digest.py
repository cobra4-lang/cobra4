"""Tests of the exam task t12_log_digest: its checker and its reference."""

from evals.harness.testing import check_python_source, reference_source

ID = "t12_log_digest"


def failures_of(old: str, new: str) -> str:
    """Check the reference with one fragment replaced; return the failures."""
    source = reference_source(ID)
    wrong = source.replace(old, new)
    assert wrong != source
    result = check_python_source(ID, wrong)
    assert not result.passed
    return " ".join(result.failures)


def test_reference_solution_passes():
    result = check_python_source(ID, reference_source(ID))
    assert result.passed, result.failures


def test_empty_program_fails():
    assert not check_python_source(ID, "").passed


def test_taking_first_and_last_in_file_order_fails():
    found = failures_of(
        '"first": min(stamps),\n        "last": max(stamps),',
        '"first": stamps[0],\n        "last": stamps[-1],',
    )
    assert "first" in found


def test_counting_continuation_lines_as_malformed_fails():
    found = failures_of(
        "continue  # continuation", "malformed += 1\n                continue"
    )
    assert "malformed" in found


def test_leaving_ties_in_file_order_fails():
    found = failures_of("(-item[1], item[0])", "-item[1]")
    assert "top_error_components" in found


def test_replacing_each_digit_on_its_own_fails():
    found = failures_of('r"[0-9]+"', 'r"[0-9]"')
    assert "error_messages" in found


def test_omitting_unused_levels_fails():
    found = failures_of("dict.fromkeys(LEVELS, 0)", "collections.Counter()")
    assert "levels" in found


def test_listing_components_without_errors_fails():
    found = failures_of(
        'if level == "ERROR":',
        'errors[component] += 0\n        if level == "ERROR":',
    )
    assert "second log, top_error_components" in found

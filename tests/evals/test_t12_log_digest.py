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


def failures_with(*swaps: tuple[str, str]) -> str:
    """Check the reference with several fragments replaced; return the failures."""
    source = reference_source(ID)
    for old, new in swaps:
        assert old in source, old
        source = source.replace(old, new)
    result = check_python_source(ID, source)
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


STAMP = r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)"
FIELDS = " (DEBUG|INFO|WARN|ERROR) ([^ :]+): (.+)"
ANY_SPACE = r"\s+(DEBUG|INFO|WARN|ERROR)\s+([^\s:]+):\s+(.+)"
ALL_LAX = r"(\S+)\s+(DEBUG|INFO|WARN|ERROR)\s+([\w-]+):\s*(.*)"


def test_accepting_any_first_word_as_a_timestamp_fails():
    found = failures_with((STAMP, r"(\S+)"))
    assert "malformed" in found


def test_allowing_only_word_characters_in_a_component_fails():
    found = failures_with(("([^ :]+)", r"([\w-]+)"))
    assert "entries" in found


def test_allowing_only_lower_case_components_fails():
    found = failures_with(("([^ :]+)", "([a-z-]+)"))
    assert "entries" in found


def test_accepting_an_empty_message_fails():
    found = failures_with((": (.+)", ": (.*)"))
    assert "malformed" in found


def test_accepting_any_whitespace_between_fields_fails():
    found = failures_with((FIELDS, ANY_SPACE))
    assert "malformed" in found


def test_replacing_digits_of_every_script_fails():
    found = failures_with(('r"[0-9]+"', r'r"\d+"'))
    assert "error_messages" in found


def test_parsing_every_field_loosely_fails():
    found = failures_with(
        ('r"' + STAMP + FIELDS + '"', 'r"' + ALL_LAX + '"'),
        ('r"[0-9]+"', r'r"\d+"'),
    )
    assert "malformed" in found


def test_checking_only_the_length_of_a_timestamp_fails():
    found = failures_with((STAMP, r"(\S{10}T\S{8}Z)"))
    assert "malformed" in found


def test_sorting_every_capital_first_fails():
    found = failures_with(
        (
            "sorted(messages)",
            "sorted(messages, key=lambda text: (not text[0].isupper(), text))",
        )
    )
    assert "error_messages" in found


def test_a_run_that_hangs_skips_the_second_log():
    found = failures_with(
        ("def main():", "def main():\n    __import__('time').sleep(60)")
    )
    assert "second log, not run" in found

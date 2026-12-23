"""Tests of the exam task t09_validate_records: its checker and reference."""

from evals.harness.testing import check_python_source, reference_source

ID = "t09_validate_records"

AGE_RULE = "return type(value) is int and 18 <= value <= 120"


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


def test_accepting_true_as_an_age_fails():
    found = failures_of(
        AGE_RULE, AGE_RULE.replace("return ", "return value is True or ")
    )
    assert "rejected.jsonl" in found


def test_numbering_lines_from_zero_fails():
    found = failures_of("start=1", "start=0")
    assert "line numbers" in found


def test_not_counting_empty_lines_fails():
    found = failures_of(
        "enumerate(lines, start=1)", "enumerate(filter(None, lines), start=1)"
    )
    assert "line numbers" in found


def test_converting_a_string_age_fails():
    found = failures_of(
        AGE_RULE, "return str(value).isdigit() and 18 <= int(value) <= 120"
    )
    assert "rejected.jsonl" in found


def test_measuring_the_untrimmed_name_fails():
    found = failures_of("len(value.strip())", "len(value)")
    assert "rejected.jsonl" in found


def test_writing_trimmed_names_fails():
    found = failures_of(
        "valid.append(record)",
        'valid.append({**record, "name": record["name"].strip()})',
    )
    assert "valid.jsonl" in found

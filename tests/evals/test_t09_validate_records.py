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


def email_pattern(pattern: str) -> tuple[tuple[str, str], tuple[str, str]]:
    """Return the swaps that judge an address by a regular expression."""
    rule = (
        '"email": lambda value: isinstance(value, str)\n'
        f'    and re.fullmatch(r"{pattern}", value) is not None,'
    )
    return ("import json", "import json\nimport re"), ('"email": valid_email,', rule)


def test_requiring_text_around_the_dot_of_an_address_fails():
    found = failures_with(*email_pattern(r"[^@\s]+@[^@\s]+\.[^@\s]+"))
    assert "valid.jsonl lacks the record" in found


def test_allowing_only_usual_characters_in_an_address_fails():
    found = failures_with(*email_pattern(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"))
    assert "valid.jsonl lacks the record" in found


def test_allowing_only_letters_in_a_name_fails():
    found = failures_with(
        (
            '"name": valid_name,',
            '"name": lambda value: valid_name(value)\n'
            '    and all(c.isalpha() or c == " " for c in value.strip()),',
        )
    )
    assert "valid.jsonl lacks the record" in found


def test_looking_for_the_dot_anywhere_in_the_address_fails():
    found = failures_with(('"." in domain', '"." in value'))
    assert "rejected.jsonl" in found


def test_requiring_a_character_before_trimming_the_name_fails():
    found = failures_with(
        (
            "1 <= len(value.strip()) <= 50",
            "len(value) >= 1 and len(value.strip()) <= 50",
        )
    )
    assert "rejected.jsonl" in found

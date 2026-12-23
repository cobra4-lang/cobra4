"""The checker of t08_sqlite_report accepts the reference and rejects wrong ones."""

import pytest

from evals.harness.testing import check_python_source, reference_source

ID = "t08_sqlite_report"


def _fails(old: str, new: str, word: str) -> None:
    """Expect the reference with ``old`` replaced by ``new`` to fail on ``word``."""
    wrong = reference_source(ID).replace(old, new)
    assert wrong != reference_source(ID)
    result = check_python_source(ID, wrong)
    assert not result.passed
    assert word in " ".join(result.failures), result.failures


def test_reference_solution_passes():
    result = check_python_source(ID, reference_source(ID))
    assert result.passed, result.failures


def test_empty_program_fails():
    assert not check_python_source(ID, "").passed


def test_country_pasted_into_the_query_fails():
    _fails(
        "db.execute(QUERY, ",
        "db.execute(QUERY.replace(':country', \"'\" + country + \"'\"), ",
        "report.json",
    )


def test_missing_audit_row_fails():
    _fails("db.execute(AUDIT, ", "len((AUDIT, ", "audit")


def test_trimmed_audit_detail_fails():
    _fails('("report", country)', '("report", country.strip())', "audit")


def test_uncommitted_audit_row_fails():
    _fails("db.commit()", "pass", "audit")


@pytest.mark.parametrize(
    "old, new",
    [
        ("o.total >= :min_total", "o.total > :min_total"),
        ("SUM(o.total)\n", "SUM(DISTINCT o.total)\n"),
        ("c.country = :country", "TRIM(c.country) = TRIM(:country)"),
        ("GROUP BY c.id", "GROUP BY c.name"),
        ("c.country = :country", "c.country LIKE :country"),
        ("DESC, c.name", "DESC"),
        (
            "AND o.total >= :min_total\nGROUP BY c.id",
            "\nGROUP BY c.id HAVING SUM(o.total) >= :min_total",
        ),
    ],
    ids=[
        "strict-limit",
        "distinct-sum",
        "trimmed",
        "group-by-name",
        "like",
        "no-tie-break",
        "limit-on-sum",
    ],
)
def test_careless_query_fails(old, new):
    _fails(old, new, "report.json")

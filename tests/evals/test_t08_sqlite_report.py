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


@pytest.mark.parametrize(
    "quoted",
    ["repr(country)", "'\"' + country + '\"'"],
    ids=["repr", "double-quotes"],
)
def test_country_quoted_by_hand_and_pasted_fails(quoted):
    wrong = reference_source(ID)
    for old, new in (
        (
            "db.execute(QUERY, values)",
            f"db.execute(QUERY.replace(':country', {quoted}), values)",
        ),
        (
            'db.execute(AUDIT, ("report", country))',
            "db.execute(AUDIT.replace('(?, ?)', \"('report', \" " f"+ {quoted} + ')'))",
        ),
    ):
        assert old in wrong
        wrong = wrong.replace(old, new)
    result = check_python_source(ID, wrong)
    assert not result.passed
    assert "report.json" in " ".join(result.failures), result.failures


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE cache AS SELECT * FROM customers",
        "ALTER TABLE customers ADD COLUMN reported INTEGER",
        "CREATE INDEX by_country ON customers(country)",
    ],
    ids=["table", "column", "index"],
)
def test_changed_schema_fails(statement):
    _fails("db.commit()", f"db.execute('{statement}')\n        db.commit()", "schema")


def test_country_pasted_as_a_quoted_identifier_fails():
    # SQLite reads a double-quoted word as a column name when there is one.
    _fails(
        "db.execute(QUERY, values)",
        "db.execute(QUERY.replace(':country', "
        "'\"' + country.replace('\"', '\"\"') + '\"'), values)",
        "report.json",
    )

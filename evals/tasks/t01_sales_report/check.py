"""Checker of t01_sales_report: runs the program on unseen orders."""

from pathlib import Path

from evals.harness.api import Expect, load_json

DATA = Path(__file__).with_name("check_data")

# Seconds for one run, and for both together: a whole check must stay under 15.
RUN_LIMIT = 10
TOTAL_LIMIT = 14

# The report of check_data/orders.csv: skipped, then the countries in order.
SKIPPED = 4
COUNTRIES = (
    ("IT", 15, 1522.33, "Chiara Nicolò"),
    ("DE", 11, 912.75, "Jürgen Groß"),
    ("FR", 9, 912.75, "Hélène Dubois"),
)

# The report of check_data/orders_ties.csv. Its ties are arranged the other way
# round: the name that wins comes first in the file and has fewer orders.
TIES_SKIPPED = 2
TIES_COUNTRIES = (
    ("FR", 2, 900.50, "Anne Roy"),
    ("ES", 5, 800.00, "Zeno Riva"),
    ("IT", 9, 800.00, "Marco Vitale"),
    ("DE", 1, 120.25, "Hans Kurz"),
)
KEYS = ["country", "orders", "top_customer", "total"]


def check(sol):
    """Run the program on two order files and compare both reports."""
    expect = Expect()
    spent = _check_file(expect, sol, "orders.csv", SKIPPED, COUNTRIES, "", RUN_LIMIT)
    # A program that hung once is not run again.
    if spent is not None:
        _check_file(
            expect,
            sol,
            "orders_ties.csv",
            TIES_SKIPPED,
            TIES_COUNTRIES,
            "second file, ",
            min(RUN_LIMIT, TOTAL_LIMIT - spent),
        )
    return expect.result()


def _check_file(expect, sol, source, skipped, countries, prefix, limit):
    """Run on one file and compare report.json.

    Return the seconds the run took, or None when it did not end.
    """
    (sol.workdir / "orders.csv").write_bytes((DATA / source).read_bytes())
    report_path = sol.workdir / "report.json"
    report_path.unlink(missing_ok=True)

    outcome = sol.run(timeout=limit)
    expect.equal(outcome.returncode, 0, f"{prefix}exit status")
    spent = None if outcome.returncode is None else outcome.seconds

    report = load_json(report_path)
    if not expect.that(
        isinstance(report, dict),
        f"{prefix}report.json is missing or not a JSON object",
    ):
        return spent
    keys = ["countries", "skipped"]
    expect.equal(sorted(report), keys, f"{prefix}keys of report.json")
    expect.equal(report.get("skipped"), skipped, f"{prefix}skipped")
    _check_countries(expect, report.get("countries"), countries, prefix)
    return spent


def _check_countries(expect, countries, wanted, prefix):
    """Check the order of the list and every figure of every country."""
    if not expect.that(
        isinstance(countries, list)
        and all(isinstance(entry, dict) for entry in countries),
        f"{prefix}countries is not a list of objects",
    ):
        return
    codes = [entry.get("country") for entry in countries]
    expected_codes = [row[0] for row in wanted]
    expect.equal(codes, expected_codes, f"{prefix}country order in countries")

    # Figures are matched by code, so a wrong order does not hide them.
    for code, orders, total, top in wanted:
        found = [entry for entry in countries if entry.get("country") == code]
        if not expect.that(
            len(found) == 1, f"{prefix}countries: {code} is not listed once"
        ):
            continue
        entry = found[0]
        what = f"{prefix}countries, {code}"
        expect.equal(sorted(entry), KEYS, f"{what}: keys")
        expect.equal(entry.get("orders"), orders, f"{what}: orders")
        expect.close(entry.get("total"), total, f"{what}: total")
        expect.equal(entry.get("top_customer"), top, f"{what}: top_customer")

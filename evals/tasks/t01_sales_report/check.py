"""Checker of t01_sales_report: runs the program on unseen orders."""

from pathlib import Path

from evals.harness.api import Expect, load_json

DATA = Path(__file__).with_name("check_data")

# Seconds that each run of the program may take.
RUN_LIMIT = 10

# The report of check_data/orders.csv: skipped, then the countries in order.
SKIPPED = 4
COUNTRIES = (
    ("IT", 15, 1522.33, "Chiara Nicolò"),
    ("DE", 11, 912.75, "Jürgen Groß"),
    ("FR", 9, 912.75, "Hélène Dubois"),
)

# The report of check_data/orders_ties.csv. Its ties are arranged the other way
# round: the name that wins comes first in the file and has fewer orders.
# The tie in DE is exact in cents, but not when amounts are added in binary.
TIES_SKIPPED = 2
TIES_COUNTRIES = (
    ("FR", 2, 900.50, "Anne Roy"),
    ("ES", 5, 800.00, "Zeno Riva"),
    ("IT", 9, 800.00, "Marco Vitale"),
    ("DE", 4, 520.25, "de Santis Rita"),
)
KEYS = ["country", "orders", "top_customer", "total"]


def check(sol):
    """Run the program on two order files and compare both reports."""
    expect = Expect()
    ended = _check_file(expect, sol, "orders.csv", SKIPPED, COUNTRIES, "")
    # A program that hung once is not run again.
    if expect.that(ended, "second file, not run: the first run timed out"):
        _check_file(
            expect,
            sol,
            "orders_ties.csv",
            TIES_SKIPPED,
            TIES_COUNTRIES,
            "second file, ",
        )
    return expect.result()


def _check_file(expect, sol, source, skipped, countries, prefix):
    """Run on one file and compare report.json.

    Return False when the run did not end in time.
    """
    (sol.workdir / "orders.csv").write_bytes((DATA / source).read_bytes())
    report_path = sol.workdir / "report.json"
    report_path.unlink(missing_ok=True)

    outcome = sol.run(timeout=RUN_LIMIT)
    expect.equal(outcome.returncode, 0, f"{prefix}exit status")
    ended = outcome.returncode is not None

    report = load_json(report_path)
    if not expect.that(
        isinstance(report, dict),
        f"{prefix}report.json is missing or not a JSON object",
    ):
        return ended
    keys = ["countries", "skipped"]
    expect.equal(sorted(report), keys, f"{prefix}keys of report.json")
    expect.equal(report.get("skipped"), skipped, f"{prefix}skipped")
    _check_countries(expect, report.get("countries"), countries, prefix)
    return ended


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

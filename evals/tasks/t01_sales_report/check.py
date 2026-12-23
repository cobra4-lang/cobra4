"""Checker of t01_sales_report: runs the program on unseen orders."""

from pathlib import Path

from evals.harness.api import Expect, load_json

DATA = Path(__file__).with_name("check_data")

# The report of check_data/orders.csv, in the required order.
SKIPPED = 4
COUNTRIES = (
    ("IT", 14, 1405.99, "Chiara Nicolò"),
    ("DE", 11, 922.75, "Jürgen Groß"),
    ("FR", 9, 922.75, "Hélène Dubois"),
)
KEYS = ["country", "orders", "top_customer", "total"]


def check(sol):
    """Compare report.json, field by field, with the expected report."""
    expect = Expect()
    (sol.workdir / "orders.csv").write_bytes((DATA / "orders.csv").read_bytes())
    report_path = sol.workdir / "report.json"
    report_path.unlink(missing_ok=True)

    outcome = sol.run(timeout=10)
    expect.equal(outcome.returncode, 0, "exit status")

    report = load_json(report_path)
    if not expect.that(
        isinstance(report, dict), "report.json is missing or not a JSON object"
    ):
        return expect.result()
    expect.equal(sorted(report), ["countries", "skipped"], "keys of report.json")
    expect.equal(report.get("skipped"), SKIPPED, "skipped")
    _check_countries(expect, report.get("countries"))
    return expect.result()


def _check_countries(expect, countries):
    """Check the order of the list and every figure of every country."""
    if not expect.that(
        isinstance(countries, list)
        and all(isinstance(entry, dict) for entry in countries),
        "countries is not a list of objects",
    ):
        return
    codes = [entry.get("country") for entry in countries]
    expect.equal(codes, [row[0] for row in COUNTRIES], "country order in countries")

    # Figures are matched by code, so a wrong order does not hide them.
    for code, orders, total, top in COUNTRIES:
        found = [entry for entry in countries if entry.get("country") == code]
        if not expect.that(len(found) == 1, f"countries: {code} is not listed once"):
            continue
        entry = found[0]
        what = f"countries, {code}"
        expect.equal(sorted(entry), KEYS, f"{what}: keys")
        expect.equal(entry.get("orders"), orders, f"{what}: orders")
        expect.close(entry.get("total"), total, f"{what}: total")
        expect.equal(entry.get("top_customer"), top, f"{what}: top_customer")

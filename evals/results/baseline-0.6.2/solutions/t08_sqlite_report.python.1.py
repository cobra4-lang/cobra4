"""Build a per-customer sales report from shop.db and record the run in audit.

Reads params.json ({"country": text, "min_total": number}), writes report.json
and then appends exactly one row to the audit table. The schema is never touched.
The country value is untrusted and only ever reaches SQL as a bound parameter.
"""

import json
import sqlite3
from contextlib import closing
from decimal import Decimal

# One row per order of a customer in the requested country. BINARY collation
# forces an exact, case-sensitive match whatever the column declares.
ORDERS_QUERY = """
    SELECT c.id, c.name, o.total
    FROM customers AS c
    JOIN orders AS o ON o.customer_id = c.id
    WHERE c.country = ? COLLATE BINARY
"""


def load_params(path="params.json"):
    """Return (country, min_total) from the parameter file, checking their types."""
    with open(path, encoding="utf-8-sig") as handle:
        params = json.load(handle)
    country = params["country"]
    min_total = params["min_total"]
    if not isinstance(country, str):
        raise ValueError("country must be a text")
    if isinstance(min_total, bool) or not isinstance(min_total, (int, float)):
        raise ValueError("min_total must be a number")
    return country, min_total


def build_report(connection, country, min_total):
    """Return the report entries, already sorted."""
    # Group by customer id, since different customers may share a name.
    customers = {}
    for customer_id, name, total in connection.execute(ORDERS_QUERY, (country,)):
        # Filtering here keeps arbitrarily large integer thresholds valid.
        if total >= min_total:
            entry = customers.setdefault(customer_id, {"name": name, "totals": []})
            # Decimal addition of the shortest representation makes sums such as
            # 0.1 + 0.2 and 0.3 compare as equal, so the name tie-break applies.
            entry["totals"].append(Decimal(repr(total)))

    ranked = [
        (sum(entry["totals"]), entry["name"], len(entry["totals"]))
        for entry in customers.values()
    ]
    # Largest sum first; equal sums by name in code point order.
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [
        {"name": name, "orders": count, "sum": float(amount)}
        for amount, name, count in ranked
    ]


def main():
    """Write the report, then commit the single audit row."""
    country, min_total = load_params()
    with closing(sqlite3.connect("shop.db")) as connection:
        report = build_report(connection, country, min_total)
        with open("report.json", "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False)
        # The connection context manager commits on success, rolls back on error.
        with connection:
            connection.execute(
                "INSERT INTO audit (action, detail) VALUES (?, ?)",
                ("report", country),
            )


if __name__ == "__main__":
    main()

"""Summarise the paid orders of orders.csv per country into report.json."""

import csv
import json
from collections import defaultdict
from decimal import Decimal


def read_orders(path):
    """Return the counted orders grouped by country and the skipped number."""
    # Decimal keeps the sums exact, so that equal sums compare as equal.
    totals = defaultdict(lambda: defaultdict(Decimal))
    orders = defaultdict(int)
    skipped = 0
    with open(path, encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            if row["status"] != "paid":
                continue
            if row["amount"] == "":
                skipped += 1
                continue
            orders[row["country"]] += 1
            totals[row["country"]][row["customer"]] += Decimal(row["amount"])
    return totals, orders, skipped


def summarise(totals, orders):
    """Return the list of countries, sorted as the report requires."""
    countries = []
    for country, by_customer in totals.items():
        # Largest sum first, then the name.
        top = min(by_customer, key=lambda name: (-by_customer[name], name))
        countries.append(
            {
                "country": country,
                "orders": orders[country],
                "total": float(round(sum(by_customer.values()), 2)),
                "top_customer": top,
            }
        )
    countries.sort(key=lambda entry: (-entry["total"], entry["country"]))
    return countries


def main():
    """Read the orders and write the report."""
    totals, orders, skipped = read_orders("orders.csv")
    report = {"countries": summarise(totals, orders), "skipped": skipped}
    with open("report.json", "w", encoding="utf-8") as target:
        json.dump(report, target, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()

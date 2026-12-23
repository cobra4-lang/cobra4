"""Summarise the paid sales in orders.csv per country and write report.json.

An order counts when its status is "paid" and its amount is not empty.
Money is handled with Decimal so that equal sums compare as equal.
"""

import csv
import json
from collections import defaultdict
from decimal import Decimal

INPUT_PATH = "orders.csv"
OUTPUT_PATH = "report.json"


def read_orders(path):
    """Yield one dict per order; utf-8-sig also tolerates a leading BOM."""
    with open(path, encoding="utf-8-sig", newline="") as handle:
        yield from csv.DictReader(handle)


def summarise(orders):
    """Build the report structure from an iterable of order rows."""
    order_counts = defaultdict(int)
    # country -> customer -> exact sum of the orders that count
    customer_sums = defaultdict(lambda: defaultdict(Decimal))
    skipped = 0

    for order in orders:
        if order["status"] != "paid":
            continue
        if not order["amount"]:
            # Paid without an amount: reported, but left out of the figures.
            skipped += 1
            continue
        country = order["country"]
        order_counts[country] += 1
        customer_sums[country][order["customer"]] += Decimal(order["amount"])

    totals = {
        country: sum(sums.values(), Decimal(0))
        for country, sums in customer_sums.items()
    }

    countries = []
    # Largest total first; ties are broken by country code, A to Z.
    for country in sorted(totals, key=lambda code: (-totals[code], code)):
        sums = customer_sums[country]
        # Largest sum wins; ties go to the lowest name by code point, which
        # is the native ordering of Python strings.
        top_customer = min(sums, key=lambda name: (-sums[name], name))
        countries.append({
            "country": country,
            "orders": order_counts[country],
            "total": float(totals[country]),
            "top_customer": top_customer,
        })

    return {"countries": countries, "skipped": skipped}


def main():
    """Read the input file and write the JSON report."""
    report = summarise(read_orders(INPUT_PATH))
    with open(OUTPUT_PATH, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()

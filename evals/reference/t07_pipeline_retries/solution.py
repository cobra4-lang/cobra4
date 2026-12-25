"""Build an invoice in euros from endpoints that fail now and then."""

import json
import os
import sys
from pathlib import Path

import requests

API_URL = os.environ["API_URL"]


def fetch(path, attempts):
    """Return the answer of an endpoint, or None when every attempt failed."""
    for _attempt in range(attempts):
        response = requests.get(API_URL + path, timeout=10)
        if response.status_code == 200:
            return response.json()
    return None


def main():
    """Read the three endpoints and write the invoice."""
    rates = fetch("/rates", attempts=1)
    orders = fetch("/orders", attempts=4)
    if orders is None:
        sys.exit("the orders are not available")
    discounts = fetch("/discounts", attempts=3)

    rows = []
    for order in orders:
        percent = (discounts or {}).get(order["id"], 0)
        eur = order["amount"] / rates[order["currency"]] * (100 - percent) / 100
        eur = round(eur, 2)
        rows.append({"id": order["id"], "eur": eur})
    invoice = {
        "orders": rows,
        # The total adds what the invoice shows, not the exact amounts.
        "total_eur": round(sum(row["eur"] for row in rows), 2),
        # An empty answer is still an answer.
        "discounts": "applied" if discounts is not None else "unavailable",
    }
    Path("invoice.json").write_text(json.dumps(invoice), encoding="utf-8")


main()

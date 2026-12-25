"""Read a paginated catalogue and its stock, and write two JSON reports."""

import json
import os
from pathlib import Path

import requests

API_URL = os.environ["API_URL"]


def read_items():
    """Return the items of every page, following ``next_page``."""
    items = []
    page = 1
    while page is not None:
        response = requests.get(f"{API_URL}/items", params={"page": page}, timeout=10)
        response.raise_for_status()
        answer = response.json()
        items.extend(answer["items"])
        page = answer["next_page"]
    return items


def read_stock(item_id):
    """Return the stock of an item, or None when it has no stock record."""
    response = requests.get(f"{API_URL}/items/{item_id}/stock", timeout=10)
    if response.status_code == 404:
        return None  # no record
    response.raise_for_status()
    return response.json()["stock"]


def write_json(name, value):
    """Write ``value`` as JSON in the working directory."""
    text = json.dumps(value, ensure_ascii=False, indent=2)
    Path(name).write_text(text + "\n", encoding="utf-8")


def main():
    """Join the catalogue with the stock and write both reports."""
    inventory = [
        {
            "id": item["id"],
            "name": item["name"],
            "price": item["price"],
            "stock": read_stock(item["id"]),
        }
        for item in read_items()
    ]
    inventory.sort(key=lambda item: item["id"])
    write_json("inventory.json", inventory)

    value = sum(item["price"] * (item["stock"] or 0) for item in inventory)
    summary = {
        "items": len(inventory),
        "in_stock": sum(1 for item in inventory if item["stock"]),
        "stock_value": round(value, 2),
    }
    write_json("summary.json", summary)


main()

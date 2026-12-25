"""Read a paginated catalogue over HTTP and write inventory and summary reports.

The API address comes from the API_URL environment variable. Pages are read one
after another (each page names the next one), while the stock lookups run in a
thread pool so that the whole run stays well within the time limit.
"""

import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import requests

# Number of stock requests that may be in flight at the same time.
WORKERS = 32
# Upper bound for one request, so that a stalled server cannot hang the run.
TIMEOUT_SECONDS = 5
# Attempts per request when the connection itself fails.
ATTEMPTS = 3

# requests.Session is not guaranteed thread safe, so each thread owns one.
_local = threading.local()


def get(url):
    """GET a URL and return (status, decoded JSON), retrying dropped connections."""
    if not hasattr(_local, "session"):
        _local.session = requests.Session()
    for attempt in range(ATTEMPTS):
        try:
            response = _local.session.get(url, timeout=TIMEOUT_SECONDS)
            break
        except requests.ConnectionError:
            if attempt == ATTEMPTS - 1:
                raise
    # The API only ever answers 200 or 404; anything else is a real failure.
    if response.status_code not in (200, 404):
        raise RuntimeError(f"unexpected status {response.status_code} for {url}")
    # Decode the bytes as UTF-8 explicitly instead of trusting header guessing.
    return response.status_code, json.loads(response.content.decode("utf-8"))


def fetch_stock(base, item_id):
    """Return the stock of one item, or None when it has no stock record."""
    status, body = get(f"{base}/items/{item_id}/stock")
    if status == 404:
        return None
    stock = body["stock"]
    if type(stock) is not int or stock < 0:
        raise ValueError(f"invalid stock for item {item_id}")
    return stock


def fetch_catalogue(base, pool):
    """Walk all pages and return a list of (item, stock future) pairs."""
    entries = []
    seen_pages = set()
    page = 1
    # Only page 1 and pages announced by next_page are ever requested.
    while page is not None:
        if type(page) is not int or page in seen_pages:
            raise ValueError(f"invalid next_page: {page!r}")
        seen_pages.add(page)
        status, body = get(f"{base}/items?page={page}")
        if status != 200:
            raise RuntimeError(f"page {page} not found")
        for item in body["items"]:
            # The id is placed in a URL path, so it must really be an integer.
            if type(item["id"]) is not int:
                raise ValueError(f"invalid item id: {item['id']!r}")
            # Start the stock lookup right away, while later pages are read.
            entries.append((item, pool.submit(fetch_stock, base, item["id"])))
        page = body["next_page"]
    return entries


def write_json(path, data):
    """Write data to a UTF-8 JSON file."""
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)


def main():
    """Collect the catalogue and write both reports."""
    base = os.environ["API_URL"]
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        entries = fetch_catalogue(base, pool)
        inventory = [
            {
                "id": item["id"],
                "name": item["name"],
                "price": item["price"],
                "stock": future.result(),
            }
            for item, future in entries
        ]
    inventory.sort(key=lambda row: row["id"])

    # Decimal arithmetic avoids accumulating binary rounding errors in the total.
    stock_value = sum(
        (Decimal(str(row["price"])) * row["stock"]
         for row in inventory if row["stock"] is not None),
        Decimal(0),
    )
    summary = {
        "items": len(inventory),
        "in_stock": sum(1 for row in inventory if row["stock"]),
        "stock_value": float(stock_value),
    }

    write_json("inventory.json", inventory)
    write_json("summary.json", summary)


if __name__ == "__main__":
    main()

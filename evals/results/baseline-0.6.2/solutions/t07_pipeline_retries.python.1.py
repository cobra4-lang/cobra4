"""Build a euro invoice from three endpoints of an unreliable HTTP API.

Reads API_URL from the environment, fetches /rates, /orders and /discounts
(with a bounded number of attempts each) and writes invoice.json.
"""

import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from decimal import ROUND_HALF_UP, Decimal, localcontext

# Seconds available for all network work, below the 20 second limit so that
# there is always time left to compute and write the result.
NETWORK_BUDGET = 17.0
# Pause between two attempts on the same endpoint.
RETRY_PAUSE = 0.2
# Smallest unit of the invoice.
CENT = Decimal("0.01")

# Talk to the API directly, ignoring any proxy configured on the machine.
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def fetch(url, attempts, deadline):
    """Return the decoded JSON of the first successful answer, or None.

    A request is repeated only after it failed, at most `attempts` times in
    total. Once status 200 arrives the endpoint is never asked again, even if
    the body turns out to be unreadable.
    """
    for attempt in range(attempts):
        if attempt:
            time.sleep(RETRY_PAUSE)
        # Share the remaining time among the attempts still to be made, so a
        # hanging request cannot consume the chances of the later ones.
        timeout = max((deadline - time.monotonic()) / (attempts - attempt), 0.5)
        try:
            with OPENER.open(url, timeout=timeout) as response:
                if response.status != 200:
                    continue
                try:
                    # Decimal keeps amounts exact, avoiding rounding drift.
                    return json.loads(response.read().decode("utf-8"),
                                      parse_float=Decimal, parse_int=Decimal)
                except Exception as error:
                    print(f"bad answer from {url}: {error}", file=sys.stderr)
                    return None
        except Exception as error:
            # Covers HTTP error statuses, connection problems and timeouts.
            print(f"request to {url} failed: {error}", file=sys.stderr)
    return None


def price_in_eur(order, rates, discounts):
    """Convert one order to euros, apply its discount and round to cents."""
    percent = discounts.get(order["id"], Decimal(0))
    with localcontext() as context:
        context.prec = 50
        # Multiply first and divide once, so only one step is inexact.
        exact = (order["amount"] * (100 - percent)
                 / (rates[order["currency"]] * 100))
        return exact.quantize(CENT, rounding=ROUND_HALF_UP)


def main():
    """Fetch the data, write the invoice and return the exit status."""
    deadline = time.monotonic() + NETWORK_BUDGET
    base = os.environ.get("API_URL", "")
    if not base.startswith(("http://", "https://")):
        print("API_URL must be an http(s) address", file=sys.stderr)
        return 2

    # The endpoints are independent, so fetch them at the same time.
    with ThreadPoolExecutor(max_workers=3) as pool:
        rates_job = pool.submit(fetch, base + "/rates", 1, deadline)
        orders_job = pool.submit(fetch, base + "/orders", 4, deadline)
        discounts_job = pool.submit(fetch, base + "/discounts", 3, deadline)
        rates = rates_job.result()
        orders = orders_job.result()
        discounts = discounts_job.result()

    if rates is None or orders is None:
        print("rates or orders unavailable, no invoice written",
              file=sys.stderr)
        return 1

    status = "unavailable" if discounts is None else "applied"
    lines = []
    total = Decimal("0.00")
    for order in orders:
        eur = price_in_eur(order, rates, discounts or {})
        total += eur
        lines.append({"id": order["id"], "eur": float(eur)})

    invoice = {"orders": lines, "total_eur": float(total), "discounts": status}
    with open("invoice.json", "w", encoding="utf-8") as handle:
        json.dump(invoice, handle, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Checker of t07_pipeline_retries: retries, their limits and a fallback."""

from evals.harness.api import Expect, FixtureServer, Response, load_json

ALWAYS = 1_000_000  # more failures than any program makes requests

RATES = {"EUR": 1, "USD": 1.17, "GBP": 0.86, "JPY": 163.4, "PLN": 4.27}
# Not sorted by id. No exact result lies near half a cent, so every way of
# rounding agrees. Two mistakes do change the result: adding up exact amounts
# instead of rounded ones, and rounding an amount before its discount.
ORDERS = [
    {"id": "R-90", "amount": 324, "currency": "USD"},
    {"id": "R-12", "amount": 67.4, "currency": "GBP"},
    {"id": "Ø-4", "amount": 10950, "currency": "JPY"},
    {"id": "R-55", "amount": 42.42, "currency": "EUR"},
    {"id": "R-07", "amount": 877.7, "currency": "PLN"},
    {"id": "R-101", "amount": 96, "currency": "USD"},
]
DISCOUNTS = {"R-12": 20, "R-101": 7.5, "Ø-4": 100, "R-90": 5, "X-1": 50}


def invoice(discounts):
    """Return the expected invoice; ``None`` stands for no discounts to be had."""
    rows = []
    for order in ORDERS:
        percent = (discounts or {}).get(order["id"], 0)
        exact = order["amount"] / RATES[order["currency"]] * (100 - percent) / 100
        rows.append({"id": order["id"], "eur": round(exact, 2)})
    return {
        "orders": rows,
        "total_eur": round(sum(row["eur"] for row in rows), 2),
        "discounts": "unavailable" if discounts is None else "applied",
    }


def run_scenario(sol, expect, label, *, orders_fail, discounts_fail, discounts):
    """Run the program against endpoints that fail a number of times first."""
    target = sol.workdir / "invoice.json"
    target.unlink(missing_ok=True)

    # What each endpoint answers, after how many failures.
    endpoints = {
        "/rates": (0, RATES),
        "/orders": (orders_fail, ORDERS),
        "/discounts": (discounts_fail, discounts),
    }

    def answer(request):
        """Answer any request; an unknown path is a 404."""
        if request.method != "GET":
            return Response(405, {"error": "only GET is supported"})
        if request.path not in endpoints:
            return Response(404, {"error": "no such path"})
        failures, content = endpoints[request.path]
        if server.hits[request.path] <= failures:
            return Response(503, {"error": "try again"})
        return Response(json=content)

    with FixtureServer(answer) as server:
        # The statement says 20 seconds; the rest is for a machine that stalls.
        outcome = sol.run(env={"API_URL": server.url}, timeout=30)

    expected_hits = {
        "/rates": 1,
        "/orders": min(orders_fail + 1, 4),
        "/discounts": min(discounts_fail + 1, 3),
    }
    # Without orders there is nothing to invoice: a program may then have left
    # out the other endpoints, but not have asked them more often.
    no_orders = orders_fail >= 4
    for path, number in expected_hits.items():
        if no_orders and path != "/orders" and server.hits[path] == 0:
            continue
        expect.equal(server.hits[path], number, f"{label}: requests to {path}")
    if no_orders:
        expect.that(
            outcome.returncode not in (0, None),
            f"{label}: exit status is {outcome.returncode}, expected one other than 0",
        )
        expect.that(not target.exists(), f"{label}: invoice.json must not be written")
        return
    expect.equal(outcome.returncode, 0, f"{label}: exit status")
    wanted = invoice(discounts if discounts_fail < 3 else None)
    expect.close(load_json(target), wanted, f"{label}: invoice.json", tol=0.001)


def check(sol):
    """Run the program in four scenarios, each with a fresh server."""
    expect = Expect()
    run_scenario(
        sol,
        expect,
        "discounts always fail",
        orders_fail=2,
        discounts_fail=ALWAYS,
        discounts=DISCOUNTS,
    )
    run_scenario(
        sol,
        expect,
        "orders succeed at the last attempt",
        orders_fail=3,
        discounts_fail=0,
        discounts=DISCOUNTS,
    )
    run_scenario(
        sol,
        expect,
        "discounts succeed at the last attempt and are empty",
        orders_fail=0,
        discounts_fail=2,
        discounts={},
    )
    run_scenario(
        sol,
        expect,
        "orders always fail",
        orders_fail=ALWAYS,
        discounts_fail=0,
        discounts=DISCOUNTS,
    )
    return expect.result()

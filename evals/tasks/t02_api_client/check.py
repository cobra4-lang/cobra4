"""Checker of t02_api_client: a paginated catalogue joined with its stock."""

import re

from evals.harness.api import Expect, FixtureServer, Response, load_json

# Pages of (id, name, price, stock); a stock of None means "no stock record".
# In the middle, one page is short and one is empty. Two items share a name.
# Sorting the ids as text gives another order than sorting them as numbers.
MANY_PAGES = [
    [
        (205, "Brocca d'acqua", 18.35, 7),
        (17, "Käsereibe", 11.9, 0),
        (9, "Whisk", 6.05, 23),
        (1003, "Piñata", 14, 2),
    ],
    [(88, "Ladle", 4.49, None), (140, "Colander", 13.7, 5)],
    [],
    [
        (2, "Crêpe pan", 32.8, 1),
        (61, "Whisk", 9.99, 12),
        (310, "Mortaio di marmo", 27.45, None),
        (100, "Apron", 16.25, 0),
    ],
    [
        (73, "寿司 mat", 5.6, 31),
        (12, "Peeler", 3.15, 40),
        (450, "Oven glove", 7.8, 3),
        (39, "Sieve", 8.2, 6),
    ],
]
RUN_LIMIT = 10  # seconds a run may take, as the statement says

# A catalogue of one page, in which nothing is in stock.
ONE_PAGE = [[(41, "Éclair box", 2.3, None), (7, "Tongs", 5.1, 0)]]


def make_handler(pages):
    """Return a handler that serves ``pages`` as the statement describes."""
    stock = {item[0]: item[3] for page in pages for item in page}

    def answer(request):
        """Answer any request; what the statement does not define is a 404."""
        if request.method != "GET":
            return Response(405, {"error": "only GET is supported"})
        if request.path == "/items":
            wanted = request.query.get("page")
            for number, page in enumerate(pages, start=1):
                if wanted == str(number):
                    items = [
                        {"id": id_, "name": name, "price": price}
                        for id_, name, price, _stock in page
                    ]
                    following = number + 1 if number < len(pages) else None
                    return Response(json={"items": items, "next_page": following})
            return Response(404, {"error": "no such page"})
        match = re.fullmatch(r"/items/([0-9]{1,9})/stock", request.path)
        if match:
            id_ = int(match[1])
            if stock.get(id_) is None:
                return Response(404, {"error": "no stock record"})
            return Response(json={"id": id_, "stock": stock[id_]})
        return Response(404, {"error": "no such path"})

    return answer


def check_catalogue(sol, expect, pages, label):
    """Compare reports and requests of one run; tell whether it ended in time."""
    for name in ("inventory.json", "summary.json"):
        (sol.workdir / name).unlink(missing_ok=True)
    with FixtureServer(make_handler(pages)) as server:
        outcome = sol.run(env={"API_URL": server.url}, timeout=RUN_LIMIT)

    rows = sorted(item for page in pages for item in page)
    inventory = [
        dict(zip(("id", "name", "price", "stock"), row, strict=True)) for row in rows
    ]
    summary = {
        "items": len(rows),
        "in_stock": sum(1 for row in rows if row[3]),
        "stock_value": round(sum(row[2] * (row[3] or 0) for row in rows), 2),
    }
    in_time = expect.that(
        outcome.returncode is not None,
        f"{label}: the run took more than {RUN_LIMIT} seconds",
    )
    if in_time:
        expect.equal(outcome.returncode, 0, f"{label}: exit status")
    expect.close(
        load_json(sol.workdir / "inventory.json"), inventory, f"{label}: inventory.json"
    )
    expect.close(
        load_json(sol.workdir / "summary.json"), summary, f"{label}: summary.json"
    )
    # A request may be repeated, but none may be missing or go too far.
    asked = {r.query.get("page", "") for r in server.requests if r.path == "/items"}
    announced = [str(number) for number in range(1, len(pages) + 1)]
    expect.equal(sorted(asked), announced, f"{label}: pages requested")
    for row in rows:
        path = f"/items/{row[0]}/stock"
        expect.that(server.hits[path] > 0, f"{label}: {path} was never requested")
    return in_time


def check(sol):
    """Check the program on a catalogue of several pages and on one of one page."""
    expect = Expect()
    if check_catalogue(sol, expect, MANY_PAGES, "several pages"):
        check_catalogue(sol, expect, ONE_PAGE, "one page")
    else:
        expect.that(False, "one page: not run, because the run before took too long")
    return expect.result()

"""Checker of t06_parallel_fetch: twelve requests in flight together.

No answer of any kind leaves less than ANSWER seconds after its request. So when
the last target is requested before that time has passed since the first, all
requests were in flight together, and a program that has fewer workers than
targets cannot do it: its next request waits for an answer. A program could free
a worker by giving up sooner, but then it misses the targets that do answer.

The hanging targets would answer long after END_LIMIT, so a program that waits
for them ends too late. Times count from the first request received, because the
start of a program can take seconds; only RUN_LIMIT counts from the start.
"""

import time

from evals.harness.api import Expect, FixtureServer, Response, load_json

ANSWER = 1.5  # seconds before every answer, errors included
HANG = 10.0  # seconds before the answer of a target that hangs
END_LIMIT = 6.0  # seconds from the first request to the end of the program
RUN_LIMIT = 20  # seconds a run may take, as the statement says

BROKEN, HANGING = "broken", "hanging"  # status 500, or no answer in time
# In the order of targets.txt: the latency to report, or what goes wrong.
# A latency of zero and one of several seconds are as good as any other. The
# hanging targets are followed by others: completion order is not input order.
TARGETS = {
    "/status/turin": ("Torino", 41.5),
    "/status/malmo": ("Malmö", 12),
    "/status/perth": ("Perth", BROKEN),
    "/status/krakow": ("Kraków", 87.25),
    "/probe/eu/nice": ("Nice", HANGING),
    "/status/accra": ("Accra", 7200),
    "/status/osaka": ("大阪", 9.75),
    "/probe/us/reno": ("Reno", 0),
    "/status/hanoi": ("Hà Nội", 150.5),
    "/status/basel": ("Basel", BROKEN),
    "/status/leeds": ("Leeds", HANGING),
    "/probe/eu/bari": ("Bari", 5.25),
}


def answer(request):
    """Answer any request; a path that is not a target is a 404."""
    if request.method != "GET":
        return Response(405, {"error": "only GET is supported"}, delay=ANSWER)
    if request.path not in TARGETS:
        return Response(404, {"error": "no such target"}, delay=ANSWER)
    name, state = TARGETS[request.path]
    if state == BROKEN:
        return Response(500, {"error": "internal error"}, delay=ANSWER)
    if state == HANGING:
        return Response(json={"name": name, "latency_ms": 1}, delay=HANG)
    return Response(json={"name": name, "latency_ms": state}, delay=ANSWER)


def comparable(results):
    """Replace every acceptable error text, whose wording is free, by a mark."""
    if not isinstance(results, list):
        return results
    return [
        (
            {**entry, "error": "<text>"}
            if isinstance(entry, dict)
            and isinstance(entry.get("error"), str)
            and entry["error"].strip()
            else entry
        )
        for entry in results
    ]


def expected_entry(path):
    """Return the entry of the report for a target."""
    state = TARGETS[path][1]
    if state in (BROKEN, HANGING):
        return {"path": path, "ok": False, "error": "<text>"}
    return {"path": path, "ok": True, "latency_ms": state}


def check(sol):
    """Run the program once and judge its report, its requests and its times."""
    expect = Expect()
    text = "".join(f"{path}\n" for path in TARGETS)
    (sol.workdir / "targets.txt").write_text(text, encoding="utf-8", newline="\n")
    received = {}  # when each target was requested for the first time

    def timed_answer(request):
        """Note the time of a request for a target, then answer it."""
        if request.path in TARGETS:
            received.setdefault(request.path, time.perf_counter())
        return answer(request)

    with FixtureServer(timed_answer) as server:
        outcome = sol.run(env={"API_URL": server.url}, timeout=RUN_LIMIT)
        ended = time.perf_counter()

    if expect.that(
        outcome.returncode is not None, f"the run took more than {RUN_LIMIT} seconds"
    ):
        expect.equal(outcome.returncode, 0, "exit status")
    results = comparable(load_json(sol.workdir / "results.json"))
    expect.close(results, [expected_entry(path) for path in TARGETS], "results.json")
    hits = {path: server.hits[path] for path in TARGETS}
    expect.equal(hits, dict.fromkeys(TARGETS, 1), "requests per target")

    if expect.that(bool(received), "no target was requested"):
        first = min(received.values())
        sending = max(received.values()) - first
        expect.that(
            sending < ANSWER,
            f"{sending:.2f} seconds from the first request to the last: the first "
            f"answer leaves after {ANSWER:g}, so not all were in flight together",
        )
        whole = ended - first
        expect.that(
            whole < END_LIMIT,
            f"{whole:.2f} seconds from the first request to the end of the program, "
            f"expected less than {END_LIMIT:g}",
        )
    return expect.result()

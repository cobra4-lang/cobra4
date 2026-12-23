"""Checker of t06_parallel_fetch: twelve requests at once, some of which hang.

Nothing is measured from the launch of the program, which can take seconds on
a busy machine. The clock starts when the first target is requested. With
answers that take 0.4 s, a program that sends its requests one at a time needs
at least 11 x 0.4 = 4.4 s to send the last one, on any machine; one that sends
them together needs a small fraction of a second.

Two targets hang. A program that gives up too late receives the answer of the
first one and reports it, which shows in the report without a stopwatch. A
program that waits for the second one, even if only to discard its answer,
cannot end before 10 s; a correct one ends shortly after 2 s.

The 2 s after which a target is given up are far from the 0.4 s of a normal
answer. A machine that stalls for longer can still make a correct program give
up a good target; when that is all that is wrong, the program is run again. A
program that is wrong about a good target is wrong every time.
"""

import time

from evals.harness.api import Expect, FixtureServer, Response, load_json

ANSWER = 0.4  # seconds before a normal answer
LATE = 5.0  # seconds before the answer of a target that is only late
HANG = 10.0  # seconds before the answer of the other target that hangs
SEND_LIMIT = 3.0  # seconds from the first request to the last
END_LIMIT = 8.0  # seconds from the first request to the end of the program
RUNS = 3  # how often a program may run when only good targets were given up

# How a target fails: by status 500, or by an answer that comes too late.
BROKEN, TOO_LATE, HANGING = "broken", "too late", "hanging"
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
    "/status/leeds": ("Leeds", TOO_LATE),
    "/probe/eu/bari": ("Bari", 5.25),
}


def answer(request):
    """Answer any request; a path that is not a target is a 404."""
    if request.method != "GET":
        return Response(405, {"error": "only GET is supported"})
    if request.path not in TARGETS:
        return Response(404, {"error": "no such target"})
    name, state = TARGETS[request.path]
    if state == BROKEN:
        return Response(500, {"error": "internal error"}, delay=ANSWER)
    if state in (TOO_LATE, HANGING):
        delay = LATE if state == TOO_LATE else HANG
        return Response(json={"name": name, "latency_ms": delay * 1000}, delay=delay)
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
    if state in (BROKEN, TOO_LATE, HANGING):
        return failed_entry(path)
    return {"path": path, "ok": True, "latency_ms": state}


def failed_entry(path):
    """Return the entry of a target that failed or was given up."""
    return {"path": path, "ok": False, "error": "<text>"}


def excuse_given_up(results):
    """Return the report with every good target that was given up put right."""
    if not isinstance(results, list):
        return results
    good = {path: expected_entry(path) for path in TARGETS}
    return [
        next((good[path] for path in good if entry == failed_entry(path)), entry)
        for entry in results
    ]


def judge(outcome, results, hits, received, ended):
    """Return the expectations on one run, with ``results`` as its report."""
    expect = Expect()
    expect.equal(outcome.returncode, 0, "exit status")
    expect.close(results, [expected_entry(path) for path in TARGETS], "results.json")
    expect.equal(hits, dict.fromkeys(TARGETS, 1), "requests per target")
    if expect.that(bool(received), "no target was requested"):
        sending = received[-1] - received[0]
        expect.that(
            sending < SEND_LIMIT,
            f"{sending:.2f} seconds from the first request to the last, "
            f"expected less than {SEND_LIMIT:g}",
        )
        whole = ended - received[0]
        expect.that(
            whole < END_LIMIT,
            f"{whole:.2f} seconds from the first request to the end of the program, "
            f"expected less than {END_LIMIT:g}",
        )
    return expect.result()


def run_once(sol):
    """Run the program; return the verdict, and the one without given up targets."""
    report = sol.workdir / "results.json"
    report.unlink(missing_ok=True)
    received = []  # when each request for a target arrived

    def timed_answer(request):
        """Note the time of a request for a target, then answer it."""
        if request.path in TARGETS:
            received.append(time.monotonic())
        return answer(request)

    with FixtureServer(timed_answer) as server:
        outcome = sol.run(env={"API_URL": server.url}, timeout=30)
        ended = time.monotonic()
    hits = {path: server.hits[path] for path in TARGETS}
    results = comparable(load_json(report))
    return (
        judge(outcome, results, hits, received, ended),
        judge(outcome, excuse_given_up(results), hits, received, ended),
    )


def check(sol):
    """Judge the report, the requests and the times of the program."""
    text = "".join(f"{path}\n" for path in TARGETS)
    (sol.workdir / "targets.txt").write_text(text, encoding="utf-8", newline="\n")
    for _run in range(RUNS):
        verdict, excused = run_once(sol)
        # Another run could only change the verdict if nothing else is wrong.
        if verdict.passed or not excused.passed:
            break
    return verdict

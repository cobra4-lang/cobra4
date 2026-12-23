"""Checker of t05_job_queue: posts jobs, then follows the counters.

That work happens in the background is shown by the counters: after an answer
to a POST there are jobs still queued. That there is one worker is shown by
the lines written so far: never more than one per 0.3 seconds since the first
POST. A slow machine can only write fewer.
"""

import json
import time

from evals.harness.api import Expect, HttpResult, http_call, load_jsonl

START_LIMIT = 30.0  # seconds the service may need until it listens
REPLY_LIMIT = 3.0  # seconds for each answer
PATIENCE = 3  # requests without an answer in time before no more are sent
STALL_LIMIT = 3.0  # seconds without a finished job after which waiting ends
ANSWER_LIMIT = 0.25  # seconds; one job takes 0.3, so an answer that waits is slower
SLOW_ANSWERS = 2  # answers of each kind that may take longer, on a busy machine
AVERAGE_LIMIT = 0.7  # seconds per job, over all jobs of the first group
IDLE_SECONDS = 1.5  # seconds without any job before the second group
WORK_SECONDS = 0.3
CLOCK_SLACK = 0.1  # seconds, for the resolution of clocks
POLL = 0.05  # seconds between two looks at the counters

INVALID = "invalid n"
# Jobs as posted, with the outcome each must have. The ids are in no order.
BURST = [
    ({"id": "m-31", "n": 17}, 289),
    ({"id": "c-08", "n": -6}, 36),
    ({"id": "0042", "n": "7"}, INVALID),
    ({"id": "A 52/\u00e9", "n": 2.5}, 6.25),
    ({"id": "k-19", "n": 1203}, 1447209),
    ({"id": 'q"7\\x', "n": 40}, 1600),
    ({"id": "", "n": -0.5}, 0.25),
    ({"id": "e-90", "n": [3]}, INVALID),
    ({"id": "w-11", "n": None}, INVALID),
    ({"id": "f-66", "n": 9}, 81),
    ({"id": "p-05", "n": 12.0}, 144),
    ({"id": "b-40", "n": 1}, 1),
]
# Posted when the worker has been idle: it must still be there.
LATER = [
    ({"id": "y-02", "n": True}, INVALID),
    ({"id": "d-64"}, INVALID),
    ({"id": "h-15", "n": 0}, 0),
]


def result_line(job, outcome):
    """Return the line that a finished job must have."""
    if outcome == INVALID:
        return {"id": job["id"], "error": INVALID}
    return {"id": job["id"], "result": outcome}


class Client:
    """Talks to the service and remembers how many jobs it accepted."""

    def __init__(self, sol, expect):
        """Start without any job."""
        self.base = f"http://127.0.0.1:{sol.port}"
        self.results = sol.workdir / "results.jsonl"
        self.expect = expect
        self.late = 0  # requests that got no answer in time
        self.accepted = 0
        self.done = 0  # the highest number of finished jobs reported
        self.started = time.monotonic()  # just before the current group of jobs
        self.earlier = 0  # jobs that were finished before this group
        self.reported = set()  # what was already found wrong with /stats
        # Seconds until each answer to a request about the current group.
        self.seconds = {"POST /jobs": [], "GET /stats": []}

    def call(self, method, path, body=None):
        """Send a request, unless the service has stopped answering."""
        if self.late >= PATIENCE:
            return HttpResult(0, {}, b"", 0.0)
        got = http_call(method, self.base + path, json_body=body, timeout=REPLY_LIMIT)
        if got.status == 0 and got.seconds > REPLY_LIMIT / 2:
            self.late += 1
        self.seconds[f"{method} {path}"].append(got.seconds)
        return got

    def judge(self, got, status, what):
        """Check status and type of an answer; return its parsed body."""
        found = []
        body = None
        if got.status != status:
            found.append(f"status {got.status} (0: no answer), expected {status}")
        kind = got.headers.get("content-type", "").split(";")[0].strip().lower()
        if got.status and kind != "application/json":
            found.append(f"Content-Type {kind!r}, expected application/json")
        try:
            body = json.loads(got.body)
        except ValueError:
            found.append("the body is not JSON")
        self.expect.that(not found, f"{what}: {'; '.join(found)}")
        return body

    def post(self, job):
        """Post a job and expect it to be accepted."""
        got = self.call("POST", "/jobs", job)
        what = f"POST /jobs, job {job['id']}"
        self.expect.equal(self.judge(got, 202, what), {"queued": job["id"]}, what)
        self.accepted += 1

    def once(self, condition, topic, message):
        """Expect something of /stats, reporting each topic only once."""
        if not condition and topic not in self.reported:
            self.reported.add(topic)
            self.expect.that(False, f"GET /stats: {message}")

    def stats(self):
        """Read the counters, check them, return them or ``None``."""
        got = self.call("GET", "/stats")
        kind = got.headers.get("content-type", "").split(";")[0].strip().lower()
        self.once(got.status == 200, "status", f"status {got.status}, expected 200")
        self.once(kind == "application/json", "type", f"Content-Type is {kind!r}")
        try:
            body = json.loads(got.body)
        except ValueError:
            body = None
        good = (
            isinstance(body, dict)
            and body.keys() == {"queued", "done"}
            and all(type(value) in (int, float) for value in body.values())
        )
        self.once(good, "shape", f"not two numbers, queued and done: {body!r:.200}")
        if not good:
            return None
        queued, done = body["queued"], body["done"]
        self.once(
            queued + done == self.accepted and queued >= 0,
            "sum",
            f"queued plus done is not the {self.accepted} accepted jobs: {body}",
        )
        self.once(done >= self.done, "back", f"done went back from {self.done}")
        # Read after the counters, so the file can only be ahead of them.
        try:
            written = self.results.read_bytes().count(b"\n")
        except OSError:
            written = 0
        self.once(
            written >= done,
            "disk",
            f"done is {done}, but results.jsonl has {written} complete lines",
        )
        elapsed = time.monotonic() - self.started
        fresh = max(written, done) - self.earlier
        self.once(
            fresh * WORK_SECONDS <= elapsed + CLOCK_SLACK,
            "pace",
            f"{fresh} jobs were finished {elapsed:.2f} seconds after the first was "
            f"posted; one at a time, with {WORK_SECONDS} seconds each, takes longer",
        )
        self.done = max(self.done, done)
        return body

    def new_group(self):
        """Start the clock for a group of jobs, with the worker idle."""
        for seconds in self.seconds.values():
            seconds.clear()
        self.started = time.monotonic()
        self.earlier = self.done

    def wait_until_done(self, count):
        """Follow the counters until ``count`` jobs are done, or none moves."""
        progress = time.monotonic()
        while self.done < count:
            before = self.done
            self.stats()
            now = time.monotonic()
            if self.done > before:
                progress = now
            elif now - progress > STALL_LIMIT or self.late >= PATIENCE:
                break
            time.sleep(POLL)
        self.expect.that(
            self.done >= count,
            f"GET /stats: only {self.done} of {count} jobs were ever done",
        )


def last_words(daemon):
    """Stop the program and return the end of its error output."""
    text = daemon.stop().stderr.strip()
    return f"; it said: {text[-300:]}" if text else ""


def check(sol):
    """Post a burst of jobs, wait for them, then post some more."""
    expect = Expect()
    with sol.start() as service:
        client = Client(sol, expect)
        if not service.wait_for_port(sol.port, START_LIMIT):
            reason = (
                f"the service does not listen on port {sol.port} within "
                f"{START_LIMIT:.0f} seconds, so the requests were not sent"
            )
            expect.that(False, reason + last_words(service))
            return expect.result()

        client.stats()
        expect.that(client.done == 0, "GET /stats: done is not 0 before any job")
        client.new_group()
        waiting = []  # jobs queued right after each answer
        for job, _outcome in BURST:
            client.post(job)
            waiting.append((client.stats() or {}).get("queued", 0))
        # One look with a queued job is enough: on a slow machine the worker
        # may catch up now and then, but work in the request leaves none, ever.
        expect.that(
            max(waiting) > 0,
            "the work is not done in the background: no job was queued right "
            "after any answer to POST /jobs",
        )
        # A program that keeps a lock while it works makes one of the two wait.
        for request, seconds in client.seconds.items():
            slow = [round(value, 2) for value in seconds if value >= ANSWER_LIMIT]
            expect.that(
                len(slow) <= SLOW_ANSWERS,
                f"answers wait for the background work: {len(slow)} answers to "
                f"{request} took {ANSWER_LIMIT} seconds or more: {slow}",
            )
        client.wait_until_done(len(BURST))
        average = (time.monotonic() - client.started) / len(BURST)
        expect.that(
            client.done < len(BURST) or average <= AVERAGE_LIMIT,
            f"the jobs took {average:.2f} seconds each on average, the limit is "
            f"{AVERAGE_LIMIT}",
        )

        time.sleep(IDLE_SECONDS)
        client.new_group()
        for job, _outcome in LATER:
            client.post(job)
        client.wait_until_done(len(BURST) + len(LATER))
        lines = load_jsonl(sol.workdir / "results.jsonl")
        expect.that(service.alive(), "the service ended by itself")

    wanted = [result_line(*item) for item in BURST + LATER]
    if expect.that(lines is not None, "results.jsonl is missing or not JSON Lines"):
        expect.equal(len(lines), len(wanted), "results.jsonl: number of lines")
        for number, (line, right) in enumerate(zip(lines, wanted), start=1):
            expect.close(line, right, f"results.jsonl: line {number}")
    return expect.result()

"""Request every target of targets.txt in parallel and report to results.json."""

import json
import math
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

# Socket timeout of one request: longer than a normal answer (1.5 s),
# short enough to end well inside the 6 s budget.
REQUEST_TIMEOUT = 3.0

# Upper bound for all requests together. The socket timeout applies to each
# blocking operation separately, so it does not bound a whole request.
OVERALL_DEADLINE = 3.5

# A valid answer is tiny; never read an unbounded body into memory.
MAX_BODY_BYTES = 65536

# Opener that ignores proxy settings, so requests go straight to the API.
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def failure(path, reason):
    """Build the report entry of a target that did not succeed."""
    return {"path": path, "ok": False, "error": reason}


def fetch(base_url, path):
    """Request one target exactly once and return its report entry."""
    url = base_url + urllib.parse.quote(path, safe="/?&=%")
    try:
        with OPENER.open(url, timeout=REQUEST_TIMEOUT) as response:
            if response.status != 200:
                return failure(path, "status %d" % response.status)
            body = response.read(MAX_BODY_BYTES)
        latency = json.loads(body.decode("utf-8"))["latency_ms"]
        # bool is a subclass of int, so it has to be rejected explicitly.
        if (isinstance(latency, bool) or not isinstance(latency, (int, float))
                or not math.isfinite(latency) or latency < 0):
            return failure(path, "invalid latency_ms")
        return {"path": path, "ok": True, "latency_ms": latency}
    except urllib.error.HTTPError as exc:
        # urllib raises for 4xx and 5xx answers.
        return failure(path, "status %d" % exc.code)
    except Exception as exc:
        # Timeouts, connection errors and malformed answers only fail
        # this one target.
        return failure(path, "request failed: %s" % type(exc).__name__)


def main():
    """Start all requests at once, wait with a deadline and write the report."""
    base_url = os.environ["API_URL"]
    with open("targets.txt", encoding="utf-8-sig") as handle:
        paths = [line.strip() for line in handle if line.strip()]

    # Each slot starts as "timed out" and is replaced when its thread finishes.
    results = [failure(path, "no answer in time") for path in paths]

    def worker(index, path):
        """Store the outcome of one target in its slot."""
        results[index] = fetch(base_url, path)

    # Daemon threads cannot keep the process alive past the deadline.
    threads = [
        threading.Thread(target=worker, args=(index, path), daemon=True)
        for index, path in enumerate(paths)
    ]
    deadline = time.monotonic() + OVERALL_DEADLINE
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))

    # Snapshot, so a late thread cannot change the list while it is written.
    report = list(results)
    with open("results.json", "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()

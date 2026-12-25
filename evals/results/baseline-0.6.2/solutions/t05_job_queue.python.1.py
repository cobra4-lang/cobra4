"""A small HTTP job queue.

POST /jobs accepts a job and answers immediately. A single background thread
works on the jobs in acceptance order and appends one line per job to
results.jsonl. GET /stats reports how many jobs are queued and finished.
"""

import json
import math
import os
import queue
import socketserver
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
PORT = 18104
RESULTS_PATH = "results.jsonl"
JOB_SECONDS = 0.3
# Upper bound on a request body, so that a client cannot exhaust memory.
MAX_BODY_BYTES = 1024 * 1024


class JobStore:
    """Holds the pending jobs and the counters shared between threads."""

    def __init__(self):
        self._lock = threading.Lock()
        self._jobs = queue.Queue()
        self._queued = 0
        self._done = 0

    def accept(self, job):
        """Count a job as accepted and put it at the end of the queue."""
        # Counting and enqueuing share the lock, so the worker can never
        # finish a job before it has been counted.
        with self._lock:
            self._queued += 1
            self._jobs.put(job)

    def next_job(self):
        """Block until a job is available and return it."""
        return self._jobs.get()

    def finish(self):
        """Move one job from queued to done in a single step."""
        with self._lock:
            self._queued -= 1
            self._done += 1

    def stats(self):
        """Return a consistent snapshot of both counters."""
        with self._lock:
            return {"queued": self._queued, "done": self._done}


def result_record(job):
    """Build the result object for a job: the square of n, or an error."""
    n = job.get("n")
    invalid = {"id": job["id"], "error": "invalid n"}
    # bool is a subclass of int in Python but is not a JSON number.
    if isinstance(n, bool) or not isinstance(n, (int, float)):
        return invalid
    if isinstance(n, float):
        # NaN and Infinity are not JSON numbers and cannot be written back.
        if not math.isfinite(n):
            return invalid
        square = n * n
        if math.isinf(square):
            # A float this large is integral, so square it exactly instead.
            square = int(n) ** 2
    else:
        square = n * n
    return {"id": job["id"], "result": square}


def encode_line(job):
    """Serialise the result of a job as one line ending in a line feed."""
    try:
        text = json.dumps(result_record(job))
    except ValueError:
        # Raised for integers too long to be converted to text.
        text = json.dumps({"id": job["id"], "error": "invalid n"})
    return (text + "\n").encode("ascii")


def append_durably(path, data):
    """Append data to a file and return only once it has reached the disk."""
    # Unbuffered binary mode: no newline translation, and nothing is left in
    # user space when the process is killed.
    with open(path, "ab", buffering=0) as handle:
        view = memoryview(data)
        while view:
            view = view[handle.write(view):]
        os.fsync(handle.fileno())


def work(store):
    """Process jobs one at a time, in the order in which they were accepted."""
    while True:
        job = store.next_job()
        # The sleep stands for the real work. Re-check the clock so that a
        # timer waking slightly early never shortens a job.
        deadline = time.perf_counter() + JOB_SECONDS
        remaining = JOB_SECONDS
        while remaining > 0:
            time.sleep(remaining)
            remaining = deadline - time.perf_counter()
        line = encode_line(job)
        # A job must not count as done until its line is stored, so retry
        # (for example while another program has the file locked).
        while True:
            try:
                append_durably(RESULTS_PATH, line)
                break
            except OSError as error:
                print(f"cannot write results: {error}", file=sys.stderr)
                time.sleep(0.1)
        store.finish()


class Handler(BaseHTTPRequestHandler):
    """Serves the two endpoints of the job queue."""

    protocol_version = "HTTP/1.1"
    # Drop connections that stay idle instead of keeping their threads forever.
    timeout = 30
    # Send headers and body without waiting for the peer's delayed ACK.
    disable_nagle_algorithm = True
    wbufsize = -1

    def do_GET(self):
        """Answer GET /stats."""
        if self.path.split("?", 1)[0] == "/stats":
            self.reply(200, self.server.store.stats())
        else:
            self.reply(404, {"error": "not found"})

    def do_POST(self):
        """Accept a job sent to POST /jobs."""
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY_BYTES:
            # The body cannot be skipped safely, so give up the connection.
            self.close_connection = True
            self.reply(400, {"error": "bad content length"})
            return
        body = self.rfile.read(length)
        if self.path.split("?", 1)[0] != "/jobs":
            self.reply(404, {"error": "not found"})
            return
        try:
            job = json.loads(body.decode("utf-8"))
        except (ValueError, RecursionError):
            job = None
        if not isinstance(job, dict) or not isinstance(job.get("id"), str):
            self.reply(400, {"error": "invalid job"})
            return
        self.server.store.accept(job)
        self.reply(202, {"queued": job["id"]})

    def reply(self, status, payload):
        """Send a JSON response with an explicit length."""
        data = json.dumps(payload).encode("ascii")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):
        """Silence the per-request log so a full pipe can never block."""


class Server(ThreadingHTTPServer):
    """Threaded HTTP server that owns the job store."""

    daemon_threads = True
    # Allow bursts of connections to wait instead of being refused.
    request_queue_size = 128

    def __init__(self, address, store):
        self.store = store
        super().__init__(address, Handler)

    def server_bind(self):
        """Bind without the reverse DNS lookup done by HTTPServer."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def main():
    """Start the worker thread and serve requests until stopped."""
    store = JobStore()
    server = Server((HOST, PORT), store)
    threading.Thread(target=work, args=(store,), daemon=True).start()
    server.serve_forever()


if __name__ == "__main__":
    main()

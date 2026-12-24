"""Reference solution of t05_job_queue: a worker thread behind HTTP."""

import json
import os
import queue
import socketserver
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

WORK_SECONDS = 0.3

jobs = queue.Queue()
lock = threading.Lock()  # guards the two counters
accepted = 0
done = 0


def finish(job):
    """Work on one job: pause, write its line, count it."""
    global done
    time.sleep(WORK_SECONDS)
    n = job.get("n")
    # In Python a boolean is an integer; in JSON it is not a number.
    if isinstance(n, (int, float)) and not isinstance(n, bool):
        line = {"id": job["id"], "result": n * n}
    else:
        line = {"id": job["id"], "error": "invalid n"}
    # Closing the file hands the line over before the job counts as done.
    with open("results.jsonl", "a", encoding="utf-8") as out:
        out.write(json.dumps(line) + "\n")
    with lock:
        done += 1


def worker():
    """Finish the jobs one at a time, in the order of their arrival."""
    while True:
        finish(jobs.get())


class Service(BaseHTTPRequestHandler):
    """Accepts jobs and reports the counters."""

    def reply(self, status, body):
        """Send a status with a JSON body."""
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        """Answer /stats."""
        if self.path != "/stats":
            self.reply(404, {"error": "not found"})
            return
        with lock:
            stats = {"queued": accepted - done, "done": done}
        self.reply(200, stats)

    def do_POST(self):
        """Accept a job on /jobs."""
        global accepted
        size = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(size)
        if self.path != "/jobs":
            self.reply(404, {"error": "not found"})
            return
        try:
            job = json.loads(raw)
        except ValueError:
            job = None
        if not isinstance(job, dict) or not isinstance(job.get("id"), str):
            self.reply(400, {"error": "not a job"})
            return
        with lock:
            accepted += 1
        jobs.put(job)
        self.reply(202, {"queued": job["id"]})

    def log_message(self, format, *args):
        """Keep the console quiet."""


class Server(ThreadingHTTPServer):
    """A threaded server that listens without asking for its own name."""

    def server_bind(self):
        """Bind the socket and note its address."""
        # The plain server also looks up the name of the address before it
        # listens; a slow resolver would keep clients out all that time.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


if __name__ == "__main__":
    threading.Thread(target=worker, daemon=True).start()
    address = ("127.0.0.1", int(os.environ["PORT"]))
    Server(address, Service).serve_forever()

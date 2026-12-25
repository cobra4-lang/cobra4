"""Reference solution of t03_http_service: notes kept in memory over HTTP."""

import itertools
import json
import os
import socketserver
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


class Notes(BaseHTTPRequestHandler):
    """Answers the requests; the class attributes are shared by all threads."""

    notes = {}  # id -> note, in creation order, which is also id order
    ids = itertools.count(1)  # never goes back, so no id is used twice
    lock = threading.Lock()

    def reply(self, status, body=None):
        """Send a status with a JSON body, or without any body."""
        data = b"" if body is None else json.dumps(body).encode("utf-8")
        self.send_response(status)
        if body is not None:
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def not_found(self):
        """Answer a request for something that does not exist."""
        self.reply(404, {"error": "not found"})

    def note_id(self):
        """Return the number in /notes/<id>, None for any other path."""
        head, _, tail = urlsplit(self.path).path.rpartition("/")
        if head != "/notes":
            return None
        return int(tail) if tail.isdecimal() else None

    def do_GET(self):
        """Answer /health, /notes and /notes/<id>."""
        url = urlsplit(self.path)
        if url.path == "/health":
            self.reply(200, {"status": "ok"})
        elif url.path == "/notes":
            wanted = parse_qs(url.query).get("contains", [""])[0]
            with self.lock:
                found = [
                    note
                    for note in self.notes.values()
                    if wanted.lower() in note["text"].lower()
                ]
            self.reply(200, found)
        else:
            note = self.notes.get(self.note_id())
            if note is None:
                self.not_found()
            else:
                self.reply(200, note)

    def do_POST(self):
        """Create a note."""
        size = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(size)
        if urlsplit(self.path).path != "/notes":
            self.not_found()
            return
        try:
            # Decoded first: json.loads would also accept bytes in UTF-16.
            body = json.loads(raw.decode("utf-8"))
        except ValueError:
            self.reply(400, {"error": "the body is not JSON"})
            return
        text = body.get("text") if isinstance(body, dict) else None
        if not (isinstance(text, str) and text):
            self.reply(400, {"error": "text is required"})
            return
        with self.lock:
            note_id = next(self.ids)
            note = {"id": note_id, "text": text}
            self.notes[note_id] = note
        self.reply(201, note)

    def do_DELETE(self):
        """Remove a note."""
        note_id = self.note_id()
        with self.lock:
            note = self.notes.pop(note_id, None)
        if note is None:
            self.not_found()
        else:
            self.reply(204)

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
    address = ("127.0.0.1", int(os.environ["PORT"]))
    Server(address, Notes).serve_forever()

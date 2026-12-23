"""A small in-memory HTTP service for short notes, on 127.0.0.1:18102."""

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

HOST = "127.0.0.1"
PORT = 18102

# Upper bounds that protect memory; both are far above any legitimate request.
MAX_BODY = 32 * 1024 * 1024
MAX_REQUEST_LINE = 4 * 1024 * 1024

# Only ASCII digits make an id (str.isdigit would also accept other scripts).
NOTE_PATH = re.compile(r"/notes/([0-9]+)")


class BadBody(Exception):
    """The request body cannot be read or is not an acceptable note."""


class NoteStore:
    """Thread-safe collection of notes; ids grow and are never reused."""

    def __init__(self):
        self._lock = threading.Lock()
        # Maps the decimal id to (note, case-folded text). Insertion order is
        # id order, because ids are assigned under the same lock.
        self._notes = {}
        self._last_id = 0

    def add(self, text):
        """Store a new note and return it."""
        folded = text.casefold()
        with self._lock:
            self._last_id += 1
            note = {"id": self._last_id, "text": text}
            self._notes[str(self._last_id)] = (note, folded)
        return note

    def find(self, fragment):
        """Return the notes containing fragment, ignoring case, by id."""
        needle = fragment.casefold()
        with self._lock:
            entries = list(self._notes.values())
        return [note for note, folded in entries if needle in folded]

    def get(self, key):
        """Return the note with this decimal id, or None."""
        with self._lock:
            entry = self._notes.get(key)
        return entry[0] if entry else None

    def delete(self, key):
        """Remove a note; return False if there was none."""
        with self._lock:
            return self._notes.pop(key, None) is not None


STORE = NoteStore()


def reject_constant(name):
    """Refuse NaN and Infinity, which Python accepts but JSON does not."""
    raise ValueError("not JSON: " + name)


def parse_text(body):
    """Extract the note text from a POST body, or raise BadBody."""
    try:
        # Numbers are never used, so they are replaced by 0; this also avoids
        # Python's digit limit refusing a long number in an ignored field.
        value = json.loads(
            body.decode("utf-8"),
            parse_int=lambda _: 0,
            parse_float=lambda _: 0,
            parse_constant=reject_constant,
        )
    except (ValueError, RecursionError):
        raise BadBody("body must be one JSON object in UTF-8") from None
    if not isinstance(value, dict):
        raise BadBody("body must be a JSON object")
    text = value.get("text")
    if not isinstance(text, str) or not text:
        raise BadBody("text is required")
    return text


class Handler(BaseHTTPRequestHandler):
    """Routes requests by method and path and answers in JSON."""

    # HTTP/1.1 is needed to honour "Expect: 100-continue" on large uploads.
    protocol_version = "HTTP/1.1"
    # Idle or stalled connections are dropped instead of holding a thread.
    timeout = 30
    disable_nagle_algorithm = True

    def handle_one_request(self):
        """Like the base method, but allows long percent-encoded queries."""
        try:
            self.raw_requestline = self.rfile.readline(MAX_REQUEST_LINE + 1)
            if len(self.raw_requestline) > MAX_REQUEST_LINE:
                self.requestline = self.request_version = self.command = ""
                self.send_error(414)
                return
            if not self.raw_requestline:
                self.close_connection = True
                return
            if not self.parse_request():
                return
            handler = getattr(self, "do_" + self.command, None)
            if handler is None:
                self.send_error(501)
                return
            handler()
            self.wfile.flush()
        except (TimeoutError, ConnectionError):
            self.close_connection = True

    def log_message(self, format, *args):
        """Keep quiet, so an unread stderr pipe can never block a request."""

    def reply(self, status, payload=None):
        """Send a status with an optional JSON body."""
        self.send_response(status)
        body = b""
        if payload is not None:
            body = json.dumps(payload).encode("ascii")
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        if body and self.command != "HEAD":
            self.wfile.write(body)

    def send_error(self, code, message=None, explain=None):
        """Make the errors raised by the base class JSON as well."""
        self.close_connection = True
        self.reply(code, {"error": message or "request refused"})

    def not_found(self):
        self.reply(404, {"error": "not found"})

    def read_body(self):
        """Read the whole body, sized by Content-Length or sent in chunks."""
        encoding = self.headers.get("Transfer-Encoding", "").strip().lower()
        if encoding:
            if encoding != "chunked":
                raise BadBody("unsupported transfer encoding")
            return self.read_chunked()
        length = self.headers.get("Content-Length", "0").strip()
        if not re.fullmatch(r"[0-9]{1,10}", length) or int(length) > MAX_BODY:
            raise BadBody("invalid or too large Content-Length")
        body = self.rfile.read(int(length))
        if len(body) != int(length):
            raise BadBody("incomplete body")
        return body

    def read_chunked(self):
        """Decode a chunked body, keeping the total within MAX_BODY."""
        body = bytearray()
        while True:
            line = self.rfile.readline(1024).split(b";")[0].strip()
            if not re.fullmatch(rb"[0-9A-Fa-f]{1,8}", line):
                raise BadBody("invalid chunk")
            size = int(line, 16)
            if size == 0:
                break
            if len(body) + size > MAX_BODY:
                raise BadBody("body too large")
            chunk = self.rfile.read(size)
            if len(chunk) != size or self.rfile.readline(3).strip():
                raise BadBody("invalid chunk")
            body += chunk
        # Skip optional trailer lines up to the blank line that ends them.
        while self.rfile.readline(65536).strip():
            pass
        return bytes(body)

    def route(self):
        """Dispatch the request according to the table of the service."""
        # The body is consumed for every method so that the next request on a
        # kept-alive connection starts at the right place.
        try:
            body = self.read_body()
        except BadBody as error:
            self.close_connection = True
            self.reply(400, {"error": str(error)})
            return

        # Use the raw target: self.path may have been normalised.
        target = self.requestline.split()[1]
        path, _, query = target.partition("?")
        note_match = NOTE_PATH.fullmatch(path)
        # Leading zeros do not change the number an id stands for.
        key = note_match.group(1).lstrip("0") if note_match else None
        method = self.command

        if method == "GET" and path == "/health":
            self.reply(200, {"status": "ok"})
        elif method == "GET" and path == "/notes":
            fragment = ""
            for pair in query.split("&"):
                name, _, value = pair.partition("=")
                if unquote(name) == "contains":
                    fragment = unquote(value)
                    break
            self.reply(200, STORE.find(fragment))
        elif method == "POST" and path == "/notes":
            try:
                text = parse_text(body)
            except BadBody as error:
                self.reply(400, {"error": str(error)})
                return
            self.reply(201, STORE.add(text))
        elif method == "GET" and note_match:
            note = STORE.get(key)
            if note:
                self.reply(200, note)
            else:
                self.not_found()
        elif method == "DELETE" and note_match:
            if STORE.delete(key):
                self.reply(204)
            else:
                self.not_found()
        else:
            self.not_found()

    do_GET = do_POST = do_DELETE = route


class Server(ThreadingHTTPServer):
    """Threaded server with room for bursts of simultaneous connections."""

    daemon_threads = True
    request_queue_size = 128


def main():
    """Serve until the process is stopped."""
    with Server((HOST, PORT), Handler) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()

"""HTTP for checkers: a local service to call, and a client that never raises."""

from __future__ import annotations

import http.client
import json as jsonlib
import random
import re
import socket
import socketserver
import sys
import threading
import time
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, BinaryIO
from urllib.parse import parse_qsl, quote, unquote, urlsplit

from evals.harness.solution import _listening

# The range that free_port chooses from, both ends included. It lies below the
# default ranges from which systems make their own choices (from 32768 or from
# 49152). A machine can be configured otherwise; the system may then give the
# number to another socket in the moment before the program binds it.
_FIRST_PORT = 20000
_LAST_PORT = 32767

# How many candidates free_port tries to bind in one call before it gives up.
_PORT_ATTEMPTS = 100

# The order of the candidates. This is not a security use: a random order only
# spreads the callers over the range.
_port_order = random.Random()

# The numbers that free_port has taken in this process, and the lock that makes
# choosing one and remembering it a single step for parallel callers.
_given_ports: set[int] = set()
_given_ports_lock = threading.Lock()


def _take_candidate() -> int:
    """Choose a number of the range that was never taken, and remember it.

    Raise ``RuntimeError`` when every number of the range was taken.
    """
    with _given_ports_lock:
        numbers = range(_FIRST_PORT, _LAST_PORT + 1)
        unused = [number for number in numbers if number not in _given_ports]
        if not unused:
            raise RuntimeError(
                f"the ports from {_FIRST_PORT} to {_LAST_PORT} are used up: "
                "this process was given every one of them"
            )
        port = _port_order.choice(unused)
        _given_ports.add(port)
        return port


def free_port() -> int:
    """Return an unused loopback port, never the same one twice in a process.

    A caller starts a program on the port a moment later, so several callers
    must not receive the same number. The system is therefore not left to
    choose: it may offer again a number it gave a moment ago, or one it gave
    long ago that is free since, and this function cannot tell these apart.

    A port is returned when it can be bound and nothing accepts a connection to
    it. The second test is needed because a bind on loopback can work beside a
    server that listens on all addresses.

    Raise ``RuntimeError`` when no candidate is usable or the range is used up.
    """
    last_error = None
    for _ in range(_PORT_ATTEMPTS):
        port = _take_candidate()
        # Tested outside the lock: no other caller can test the same number.
        try:
            with socket.create_server(("127.0.0.1", port)):
                pass
        except OSError as error:
            # Taken by someone else or reserved by the system: try another.
            last_error = error
            continue
        # Asked after the socket above is closed, or it would answer itself.
        if not _listening(port):
            return port
        last_error = OSError(f"something already accepts connections on port {port}")
    raise RuntimeError(
        f"no usable port from {_FIRST_PORT} to {_LAST_PORT}: {_PORT_ATTEMPTS} "
        f"candidates could not be used, the last one with: {last_error}"
    ) from last_error


@dataclass(frozen=True)
class Request:
    """A request received by a ``FixtureServer``; ``path`` is decoded."""

    method: str
    path: str
    query: dict[str, str]
    body: bytes


@dataclass(frozen=True)
class Response:
    """An answer of a ``FixtureServer``.

    ``json=None`` sends no body. ``delay`` is in seconds: a checker may rely
    on the answer being sent at least that long after the handler returned,
    never sooner. An answer still delayed when the server closes is dropped.
    """

    status: int = 200
    json: Any = None
    delay: float = 0.0


# Seconds that a handler may still need when its server is closed.
_HANDLER_GRACE = 3.0


class _LoopbackServer(ThreadingHTTPServer):
    """A threaded HTTP server that stays quiet and off the network."""

    # The default of 5 makes a burst of parallel clients wait and retry.
    request_queue_size = 128
    allow_reuse_address = False

    def server_bind(self) -> None:
        """Bind without the reverse name lookup of the base class."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    # Called with an error that no request handler expected.
    on_defect: Callable[[Exception], None]

    def handle_error(self, request: Any, client_address: Any) -> None:
        """Ignore clients that hang up, as programs with a timeout do."""
        error = sys.exc_info()[1]
        if isinstance(error, Exception) and not isinstance(error, OSError):
            self.on_defect(error)


def _read_chunks(stream: BinaryIO) -> bytes:
    """Read a request body sent in chunks; ``ValueError`` when malformed."""
    chunks = []
    while True:
        size_line = stream.readline(1000).split(b";")[0].strip()
        if not re.fullmatch(rb"[0-9A-Fa-f]{1,8}", size_line):
            raise ValueError("bad chunk size")
        size = int(size_line, 16)
        if size == 0:
            break
        chunk = stream.read(size)
        if len(chunk) != size or stream.readline(3).strip():
            raise ValueError("bad chunk")
        chunks.append(chunk)
    # Trailing headers end with an empty line; nothing here needs them.
    while stream.readline(65536).strip():
        pass
    return b"".join(chunks)


def _read_request(incoming: BaseHTTPRequestHandler) -> Request:
    """Read the request being handled; ``ValueError`` when malformed."""
    parts = urlsplit(incoming.path)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    if incoming.headers.get("Transfer-Encoding", "").lower() == "chunked":
        body = _read_chunks(incoming.rfile)
    else:
        size = incoming.headers.get("Content-Length", "0")
        if not re.fullmatch(r"[0-9]{1,10}", size):
            raise ValueError("bad content length")
        body = incoming.rfile.read(int(size))
    return Request(incoming.command, unquote(parts.path), query, body)


class FixtureServer:
    """An HTTP service on a free loopback port; use it in a ``with``.

    ``handler`` turns a ``Request`` into a ``Response``. It is called by one
    thread at a time, after the request has been counted, so it may read
    ``hits`` to answer the first requests differently.

    An exception in ``handler``, or an answer that cannot be sent, is a defect
    of the checker: the first one is raised again at the end of the ``with``.
    So a handler must tolerate whatever a wrong program may send, such as an
    unknown path, a missing parameter or a body that is not JSON. Requests
    that are not valid HTTP get status 400 and never reach it. A handler must
    not wait by itself either: ``Response.delay`` is there for slow answers.
    """

    def __init__(self, handler: Callable[[Request], Response]) -> None:
        """Bind the port; requests are answered inside the ``with``."""
        self.hits: dict[str, int] = Counter()
        self.requests: list[Request] = []
        self._handler = handler
        self._lock = threading.Lock()
        self._defect: Exception | None = None
        self._closing = threading.Event()
        self._server = _LoopbackServer(("127.0.0.1", 0), self._handler_class())
        self._server.on_defect = self._keep_defect
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        self._thread = threading.Thread(
            target=self._server.serve_forever, args=(0.05,), daemon=True
        )

    def __enter__(self) -> FixtureServer:
        """Start answering."""
        self._thread.start()
        return self

    def __exit__(self, kind: object, *_exc: object) -> None:
        """Stop answering, without waiting for delayed answers.

        Raise the first defect of the handler, unless an exception is already
        on its way. A handler that does not come to an end is a defect too.
        """
        self._closing.set()
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()
        if self._lock.acquire(timeout=_HANDLER_GRACE):
            self._lock.release()
        else:
            message = "a fixture handler was still running after its server closed"
            self._keep_defect(RuntimeError(message))
        if self._defect is not None and kind is None:
            raise self._defect

    def _keep_defect(self, error: Exception) -> None:
        """Remember the first defect."""
        self._defect = self._defect or error

    def _answer(self, request: Request) -> tuple[int, bytes, float]:
        """Count a request; return the status, the body and the delay."""
        with self._lock:
            self.hits[request.path] += 1
            self.requests.append(request)
            if self._closing.is_set():  # nobody waits for this answer any more
                return 500, b"", 0.0
            try:
                response = self._handler(request)
                if not isinstance(response, Response):
                    raise TypeError(f"the handler returned {response!r}")
                data = b""
                if response.json is not None:
                    data = jsonlib.dumps(response.json).encode("utf-8")
                return int(response.status), data, float(response.delay)
            except Exception as exc:
                self._keep_defect(exc)
                return 500, b"", 0.0

    def _hold_back(self, delay: float) -> bool:
        """Let ``delay`` seconds pass; ``True`` when the server closed first.

        A timed wait may wake up early (on Windows by some milliseconds), so
        ``time.perf_counter`` decides when the time is over.
        """
        due = time.perf_counter() + delay
        remaining = delay
        while remaining > 0:
            if self._closing.wait(remaining):
                return True
            remaining = due - time.perf_counter()
        return False

    def _handler_class(self) -> type[BaseHTTPRequestHandler]:
        """Return the request handler class bound to this server."""
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            """Translates between HTTP and ``Request`` / ``Response``."""

            timeout = 10  # seconds a silent client may hold a thread

            def handle_any(self) -> None:
                """Answer one request of any method."""
                try:
                    request = _read_request(self)
                except ValueError:
                    self.send_error(400)
                    return
                status, data, delay = fixture._answer(request)
                if fixture._hold_back(delay):
                    return
                self.send_response(status)
                if data:
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)

            do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = handle_any

            def log_message(self, format: str, *args: object) -> None:
                """Keep the output of a check free of request logs."""

        return Handler


@dataclass(frozen=True)
class HttpResult:
    """An HTTP answer; header names are in lower case.

    ``status`` 0 means that the connection failed or timed out.
    """

    status: int
    headers: dict[str, str]
    body: bytes
    seconds: float


def _exchange(
    method: str, url: str, body: bytes | None, headers: dict[str, str], timeout: float
) -> tuple[int, dict[str, str], bytes]:
    """Send one request and read the answer within ``timeout`` seconds."""
    deadline = time.monotonic() + timeout
    parts = urlsplit(url)
    if parts.scheme != "http" or not parts.hostname:
        raise ValueError(f"not an http address: {url!r}")
    # Escape what may not appear in a request line, keep existing escapes.
    target = quote(parts.path or "/", safe="/%:@!$&'()*+,;=~")
    if parts.query:
        target += "?" + quote(parts.query, safe="/%:@!$&'()*+,;=~?")
    # http.client, unlike urllib, knows neither proxies nor redirects.
    connection = http.client.HTTPConnection(parts.hostname, parts.port, timeout=timeout)
    try:
        connection.connect()
        sock = connection.sock
        connection.request(method, target, body=body, headers=headers)
        response = connection.getresponse()
        chunks = []
        while not response.isclosed():
            # The timeout of a socket is per read; this makes it a total.
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("the answer took too long")
            sock.settimeout(remaining)
            chunk = response.read1(65536)
            if not chunk:
                break
            chunks.append(chunk)
        names = {name.lower(): value for name, value in response.getheaders()}
        return response.status, names, b"".join(chunks)
    finally:
        connection.close()


def http_call(
    method: str,
    url: str,
    *,
    json_body: Any = None,
    raw_body: bytes | None = None,
    headers: Mapping[str, str] | None = None,
    timeout: float = 5.0,
) -> HttpResult:
    """Make one HTTP request, without following redirects. Never raises.

    ``json_body`` is sent as JSON; ``raw_body`` is sent as it is.
    """
    sent = dict(headers or {})
    started = time.perf_counter()
    try:
        body = raw_body
        if json_body is not None:
            body = jsonlib.dumps(json_body).encode("utf-8")
            sent.setdefault("Content-Type", "application/json")
        status, received, data = _exchange(method, url, body, sent, timeout)
    except (OSError, ValueError, http.client.HTTPException):
        status, received, data = 0, {}, b""
    return HttpResult(status, received, data, time.perf_counter() - started)

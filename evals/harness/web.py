"""HTTP for checkers: a local service to call, and a client that never raises."""

from __future__ import annotations

import http.client
import json as jsonlib
import socket
import socketserver
import threading
import time
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qsl, quote, unquote, urlsplit


def free_port() -> int:
    """Return a loopback port that nothing uses at this moment."""
    with socket.create_server(("127.0.0.1", 0)) as server:
        return server.getsockname()[1]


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

    ``json=None`` sends no body. ``delay`` is in seconds.
    """

    status: int = 200
    json: Any = None
    delay: float = 0.0


class _LoopbackServer(ThreadingHTTPServer):
    """A threaded HTTP server that stays quiet and off the network."""

    # The default of 5 makes a burst of parallel clients wait and retry.
    request_queue_size = 128
    allow_reuse_address = False

    def server_bind(self) -> None:
        """Bind without the reverse name lookup of the base class."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request: Any, client_address: Any) -> None:
        """Ignore clients that hang up, as programs with a timeout do."""


class FixtureServer:
    """An HTTP service on a free loopback port; use it in a ``with``.

    ``handler`` turns a ``Request`` into a ``Response``. It is called by one
    thread at a time, after the request has been counted, so it may read
    ``hits`` to answer the first requests differently.
    """

    def __init__(self, handler: Callable[[Request], Response]) -> None:
        """Bind the port; requests are answered inside the ``with``."""
        self.hits: dict[str, int] = Counter()
        self.requests: list[Request] = []
        self._handler = handler
        self._lock = threading.Lock()
        self._closing = threading.Event()
        self._server = _LoopbackServer(("127.0.0.1", 0), self._handler_class())
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        self._thread = threading.Thread(
            target=self._server.serve_forever, args=(0.05,), daemon=True
        )

    def __enter__(self) -> FixtureServer:
        """Start answering."""
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        """Stop answering, without waiting for delayed answers."""
        self._closing.set()
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()

    def _answer(self, request: Request) -> Response:
        """Count a request and ask the handler for the answer."""
        with self._lock:
            self.hits[request.path] += 1
            self.requests.append(request)
            try:
                return self._handler(request)
            except Exception as exc:  # shown to the client, which reports it
                return Response(500, {"error": f"fixture handler failed: {exc!r}"})

    def _handler_class(self) -> type[BaseHTTPRequestHandler]:
        """Return the request handler class bound to this server."""
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            """Translates between HTTP and ``Request`` / ``Response``."""

            timeout = 10  # seconds a silent client may hold a thread

            def handle_any(self) -> None:
                """Answer one request of any method."""
                parts = urlsplit(self.path)
                size = self.headers.get("Content-Length", "0")
                body = self.rfile.read(int(size)) if size.isdecimal() else b""
                query = dict(parse_qsl(parts.query, keep_blank_values=True))
                request = Request(self.command, unquote(parts.path), query, body)
                response = fixture._answer(request)
                if response.delay and fixture._closing.wait(response.delay):
                    return
                data = b""
                self.send_response(response.status)
                if response.json is not None:
                    data = jsonlib.dumps(response.json).encode("utf-8")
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

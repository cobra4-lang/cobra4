"""Tests of the fixture server and of the HTTP client."""

import json
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from evals.harness import web
from evals.harness.web import FixtureServer, Response, free_port, http_call


def test_fixture_server_counts_hits_and_honours_delay():
    def handler(request):
        """Fail the first request to /flaky, answer slowly on /slow."""
        if request.path == "/flaky" and server.hits["/flaky"] == 1:
            return Response(503)
        if request.path == "/slow":
            return Response(json={"q": request.query}, delay=0.4)
        return Response(201, {"got": request.body.decode("utf-8")})

    with FixtureServer(handler) as server:
        url = server.url
        assert http_call("GET", f"{url}/flaky", timeout=30).status == 503
        assert http_call("GET", f"{url}/flaky", timeout=30).status == 201
        slow = http_call("GET", f"{url}/slow?a=1&b=", timeout=30)
        assert json.loads(slow.body) == {"q": {"a": "1", "b": ""}}
        assert slow.headers["content-type"] == "application/json"
        assert slow.seconds >= 0.35
        posted = http_call("POST", f"{url}/new", json_body={"x": 1}, timeout=30)
        assert posted.status == 201 and json.loads(posted.body) == {"got": '{"x": 1}'}
        assert server.hits == {"/flaky": 2, "/slow": 1, "/new": 1}
        assert server.hits["/never"] == 0
        assert [r.method for r in server.requests] == ["GET", "GET", "GET", "POST"]
    assert http_call("GET", f"{url}/flaky").status == 0


def test_fixture_server_answers_slow_requests_in_parallel():
    with FixtureServer(lambda request: Response(json=1, delay=2)) as server:
        started = time.monotonic()
        threads = [
            threading.Thread(
                target=http_call,
                args=("GET", f"{server.url}/{n}"),
                kwargs={"timeout": 30},
            )
            for n in range(12)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert len(server.requests) == 12 and time.monotonic() - started < 15


class EarlyWakingEvent(threading.Event):
    """An event whose timed waits give up too soon, as coarse timers do."""

    def wait(self, timeout=None):
        """Wait at most 10 ms; ``True`` only when the event is set."""
        return super().wait(0.01 if timeout is None else min(timeout, 0.01))


def test_delayed_answer_is_not_early_when_the_wait_wakes_early():
    returned = []

    def handler(request):
        """Note when the delay begins, then ask for it."""
        returned.append(time.perf_counter())
        return Response(delay=0.3)

    server = FixtureServer(handler)
    server._closing = EarlyWakingEvent()
    with server:
        assert http_call("GET", server.url, timeout=30).status == 200
        answered = time.perf_counter()
    assert answered - returned[0] >= 0.3


def test_closing_during_a_delay_drops_the_answer_at_once():
    delaying = threading.Event()
    results = []

    def handler(request):
        """Report that the request is in, then ask for a very long delay."""
        delaying.set()
        return Response(delay=60)

    with FixtureServer(handler) as server:
        client = threading.Thread(
            target=lambda: results.append(http_call("GET", server.url, timeout=30))
        )
        client.start()
        assert delaying.wait(30)
    client.join(30)
    assert results[0].status == 0 and results[0].seconds < 20


def test_http_call_never_raises():
    with FixtureServer(lambda request: Response(delay=60)) as server:
        late = http_call("GET", f"{server.url}/", timeout=0.3)
        assert late.status == 0 and late.seconds < 20
    assert http_call("GET", "not a url").status == 0
    assert http_call("GET", "http://127.0.0.1:99999/").status == 0


def broken_handler(request):
    """Fail as a defective checker does."""
    raise KeyError("checker bug")


@pytest.mark.parametrize(
    ("handler", "error"),
    [
        (broken_handler, KeyError),
        (lambda request: Response(json={1, 2}), TypeError),
        (lambda request: {"status": 200}, TypeError),
        (lambda request: Response(status="ok"), ValueError),
    ],
)
def test_defect_of_a_handler_reaches_the_checker(handler, error):
    with pytest.raises(error):
        with FixtureServer(handler) as server:
            assert http_call("GET", server.url, timeout=30).status == 500
            assert http_call("GET", server.url, timeout=30).status == 500
    # An exception already on its way is the more useful one.
    with pytest.raises(ZeroDivisionError):
        with FixtureServer(handler) as server:
            http_call("GET", server.url, timeout=30)
            raise ZeroDivisionError


def exchange(url: str, data: bytes) -> bytes:
    """Send raw bytes to a server and return its whole answer."""
    port = int(url.rsplit(":", 1)[1])
    with socket.create_connection(("127.0.0.1", port), timeout=30) as connection:
        connection.sendall(data)
        connection.shutdown(socket.SHUT_WR)
        return b"".join(iter(lambda: connection.recv(4096), b""))


def test_fixture_server_decodes_chunked_bodies():
    head = b"POST /x HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n"
    with FixtureServer(lambda request: Response()) as server:
        body = b"4;note=1\r\nab\r\n\r\nA\r\n0123456789\r\n0\r\nTrailer: 1\r\n\r\n"
        assert b" 200 " in exchange(server.url, head + body)
        assert server.requests[0].body == b"ab\r\n0123456789"


@pytest.mark.parametrize(
    "data",
    [
        b"POST /x HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\nzz\r\n",
        b"POST /x HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n-5\r\nabc",
        b"POST /x HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n9\r\nabc",
        b"GET http://[ HTTP/1.1\r\n\r\n",
        b"GET /x HTTP/1.1\r\nContent-Length: " + b"9" * 5000 + b"\r\n\r\n",
    ],
)
def test_malformed_request_is_the_fault_of_the_client(data):
    # Leaving the block without an exception is part of the expectation.
    with FixtureServer(lambda request: Response()) as server:
        assert b" 400 " in exchange(server.url, data)
        assert server.requests == []


def test_client_that_hangs_up_is_not_a_defect():
    with FixtureServer(lambda request: Response(json="x" * 5_000_000)) as server:
        for _ in range(3):
            connection = socket.create_connection(("127.0.0.1", int(server.url[17:])))
            connection.sendall(b"GET / HTTP/1.0\r\n\r\n")
            connection.close()
        assert http_call("GET", server.url, timeout=30).status == 200


def test_handler_that_does_not_return_is_a_defect(monkeypatch):
    monkeypatch.setattr("evals.harness.web._HANDLER_GRACE", 0.3)
    release = threading.Event()

    def handler(request):
        """Block until the test is over."""
        release.wait(60)
        return Response()

    started = time.monotonic()
    try:
        with pytest.raises(RuntimeError, match="handler was still running"):
            with FixtureServer(handler) as server:
                assert http_call("GET", server.url, timeout=0.5).status == 0
        assert time.monotonic() - started < 30
    finally:
        release.set()


def offer_ports(monkeypatch, *ports):
    """Make the system offer ``ports`` in turn, then the last one for ever.

    Return the list of the ports offered so far.
    """
    offered = []

    def create_server(address):
        """Stand in for a listening socket bound to the next port."""
        port = ports[min(len(offered), len(ports) - 1)]
        offered.append(port)
        server = MagicMock()
        server.__enter__.return_value.getsockname.return_value = (address[0], port)
        return server

    # Only the module under test sees the stand-in, and it starts with no
    # port given, whatever the tests before this one asked for.
    stand_in = SimpleNamespace(create_server=create_server)
    monkeypatch.setattr(web, "socket", stand_in)
    monkeypatch.setattr(web, "_given_ports", set(), raising=False)
    return offered


def test_free_port_skips_a_port_that_was_already_given(monkeypatch):
    """A port offered a second time is not returned a second time."""
    offer_ports(monkeypatch, 5001, 5001, 5002)
    assert [free_port(), free_port()] == [5001, 5002]


def test_free_port_gives_up_when_only_given_ports_are_offered(monkeypatch):
    """The search for an unused number ends, with an error that says why."""
    offered = offer_ports(monkeypatch, 5001)
    assert free_port() == 5001
    with pytest.raises(RuntimeError, match="already given"):
        free_port()
    assert len(offered) == 1 + web._PORT_ATTEMPTS


def test_free_port_gives_different_ports_to_parallel_callers():
    """Threads that ask at the same time never receive the same port."""
    with ThreadPoolExecutor(8) as pool:
        ports = list(pool.map(lambda _: free_port(), range(400)))
    assert len(set(ports)) == len(ports)

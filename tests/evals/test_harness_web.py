"""Tests of the fixture server and of the HTTP client."""

import itertools
import json
import random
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


def stand_in_binds(monkeypatch, failures=0, served=0):
    """Replace the sockets of the module; return the addresses asked for.

    The first ``failures`` binds raise ``OSError``, every later one works. The
    first ``served`` connection tests find a server, every later one none. For
    port 0 the stand-in answers as a system that offers closed numbers again:
    400 numbers, over and over. The module starts with no port given.
    """
    asked = []
    tried = []
    offers = itertools.cycle(range(40000, 40400))

    def create_server(address):
        """Stand in for a listening socket bound to ``address``."""
        asked.append(address)
        if len(asked) <= failures:
            raise OSError("the stand-in refuses this port")
        host, port = address
        server = MagicMock()
        server.__enter__.return_value.getsockname.return_value = (
            host,
            port or next(offers),
        )
        return server

    def listening(port):
        """Stand in for the test that connects to the port."""
        tried.append(port)
        return len(tried) <= served

    # Only the module under test sees the stand-ins.
    monkeypatch.setattr(web, "_listening", listening, raising=False)
    stand_in = SimpleNamespace(create_server=create_server)
    monkeypatch.setattr(web, "socket", stand_in)
    monkeypatch.setattr(web, "_given_ports", set())
    return asked


def test_free_port_never_asks_the_system_to_choose(monkeypatch):
    """Every bind names a port of the range on loopback, never port 0."""
    asked = stand_in_binds(monkeypatch)
    for _ in range(50):
        free_port()
    assert len(asked) == 50
    assert all(host == "127.0.0.1" for host, _ in asked)
    assert all(20000 <= port <= 32767 for _, port in asked)


def test_free_port_skips_a_candidate_that_cannot_be_bound(monkeypatch):
    """The first candidate that binds is the one returned."""
    asked = stand_in_binds(monkeypatch, failures=3)
    port = free_port()
    assert len(asked) == 4 and port == asked[3][1]


def test_free_port_skips_a_candidate_that_is_already_served(monkeypatch):
    """A bind can work beside a server, so an answered port is not returned."""
    asked = stand_in_binds(monkeypatch, served=1)
    port = free_port()
    assert len(asked) == 2 and port == asked[1][1] != asked[0][1]


def test_free_port_gives_up_when_every_candidate_is_served(monkeypatch):
    """Served ports count towards the limit, and the error says what failed."""
    asked = stand_in_binds(monkeypatch, served=10**6)
    with pytest.raises(RuntimeError, match="accepts connections") as raised:
        free_port()
    assert len(asked) == web._PORT_ATTEMPTS
    assert isinstance(raised.value.__cause__, OSError)


def test_free_port_passes_over_a_port_with_a_real_listener(monkeypatch):
    """A number that a real server holds is not returned, even when first."""
    taken = free_port()

    def choose(unused):
        """Choose the taken number as long as it is a candidate."""
        return taken if taken in unused else random.choice(unused)

    # The number has to be a candidate again, and then the first one.
    monkeypatch.setattr(web, "_given_ports", set())
    monkeypatch.setattr(web, "_port_order", SimpleNamespace(choice=choose))
    with socket.create_server(("127.0.0.1", taken)):
        assert free_port() != taken
    assert taken in web._given_ports


def test_free_port_never_returns_a_port_twice(monkeypatch):
    """A range of five numbers serves five calls, then it is used up."""
    stand_in_binds(monkeypatch)
    monkeypatch.setattr(web, "_FIRST_PORT", 20000)
    monkeypatch.setattr(web, "_LAST_PORT", 20004)
    assert sorted(free_port() for _ in range(5)) == list(range(20000, 20005))
    with pytest.raises(RuntimeError, match="used up"):
        free_port()


def test_free_port_gives_up_when_no_candidate_can_be_bound(monkeypatch):
    """The search ends after a fixed number of candidates and says where."""
    asked = stand_in_binds(monkeypatch, failures=10**6)
    with pytest.raises(RuntimeError, match="20000 to 32767") as raised:
        free_port()
    assert len(asked) == web._PORT_ATTEMPTS
    assert isinstance(raised.value.__cause__, OSError)


def test_free_port_still_serves_after_many_ports_were_given(monkeypatch):
    """Ports of finished callers do not stand in the way of later ones."""
    stand_in_binds(monkeypatch)
    given = {free_port() for _ in range(400)}
    assert free_port() not in given


def test_free_port_gives_different_ports_to_parallel_callers():
    """Threads that ask at the same time never receive the same port."""
    # Few calls: the numbers taken here are lost to the rest of the session.
    with ThreadPoolExecutor(8) as pool:
        ports = list(pool.map(lambda _: free_port(), range(64)))
    assert len(set(ports)) == len(ports)
    assert all(20000 <= port <= 32767 for port in ports)


def test_free_port_returns_a_port_that_a_server_can_use():
    """A real server listens on the port and a client reaches it."""
    port = free_port()
    with socket.create_server(("127.0.0.1", port)) as server:
        with socket.create_connection(("127.0.0.1", port), timeout=30):
            connection, _ = server.accept()
            connection.close()

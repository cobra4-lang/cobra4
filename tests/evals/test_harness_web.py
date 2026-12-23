"""Tests of the fixture server and of the HTTP client."""

import json
import threading
import time

from evals.harness.web import FixtureServer, Response, http_call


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
        assert http_call("GET", f"{url}/flaky").status == 503
        assert http_call("GET", f"{url}/flaky").status == 201
        slow = http_call("GET", f"{url}/slow?a=1&b=")
        assert json.loads(slow.body) == {"q": {"a": "1", "b": ""}}
        assert slow.headers["content-type"] == "application/json"
        assert slow.seconds >= 0.35
        posted = http_call("POST", f"{url}/new", json_body={"x": 1})
        assert posted.status == 201 and json.loads(posted.body) == {"got": '{"x": 1}'}
        assert server.hits == {"/flaky": 2, "/slow": 1, "/new": 1}
        assert server.hits["/never"] == 0
        assert [r.method for r in server.requests] == ["GET", "GET", "GET", "POST"]
    assert http_call("GET", f"{url}/flaky").status == 0


def test_fixture_server_answers_slow_requests_in_parallel():
    with FixtureServer(lambda request: Response(json=1, delay=0.4)) as server:
        started = time.monotonic()
        threads = [
            threading.Thread(target=http_call, args=("GET", f"{server.url}/{n}"))
            for n in range(12)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert len(server.requests) == 12 and time.monotonic() - started < 2


def test_http_call_never_raises():
    with FixtureServer(lambda request: Response(delay=5)) as server:
        late = http_call("GET", f"{server.url}/", timeout=0.3)
        assert late.status == 0 and late.seconds < 2
    assert http_call("GET", "not a url").status == 0
    assert http_call("GET", "http://127.0.0.1:99999/").status == 0

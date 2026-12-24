"""Tests of ``tests/programs.py``: a wrong answer of a daemon must not pass."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from tests import programs
from tests.programs import LOOPBACK, Request


class _Answer(BaseHTTPRequestHandler):
    """Gives the same JSON object to every request."""

    def do_GET(self) -> None:
        """Send one name with a null value and one with a number."""
        body = b'{"empty": null, "count": 1}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        """Keep the output of the tests free of one line per request."""


@pytest.fixture
def port() -> Iterator[int]:
    """Run the server on a free loopback port; the value is its port."""
    with ThreadingHTTPServer((LOOPBACK, 0), _Answer) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


def test_an_answer_with_the_expected_values_is_accepted(port: int) -> None:
    """A null value is a value, and names that nobody asked about may be there."""
    programs._send(Request("GET", "/", 200, {"empty": None}), port)


@pytest.mark.parametrize("expected", [{"missing": None}, {"count": 2}])
def test_a_missing_name_and_another_value_are_refused(
    port: int, expected: dict[str, object]
) -> None:
    """A name that is not in the answer is not the same as a null value."""
    with pytest.raises(AssertionError, match="GET /: 200"):
        programs._send(Request("GET", "/", 200, expected), port)

"""Tests for the per-launch token of Cobra4 Studio."""

from __future__ import annotations

import http.client
import json
import re
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from cobra4 import cli, idle
from cobra4.idle import IdleServer, _html, _IdleHandler

TOKEN = "t0k3n"


def _start(cwd: Path, **options: Any) -> tuple[IdleServer, threading.Thread]:
    """Start a Studio server on a free port and return it with its thread."""
    server = IdleServer(("127.0.0.1", 0), _IdleHandler, cwd=str(cwd), **options)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def _stop(server: IdleServer, thread: threading.Thread) -> None:
    """Stop the server, close its listening socket and wait for its thread."""
    server.shutdown()
    server.server_close()
    thread.join(timeout=10)
    assert not thread.is_alive()


def _request(
    host_header: str,
    method: str,
    path: str,
    *,
    token: bool | str = True,
    host: str | None = None,
    origin: str | None = None,
    content_type: str | None = "application/json",
    body: Any = None,
    extra: list[tuple[str, str]] | None = None,
) -> tuple[int, http.client.HTTPMessage, bytes]:
    """Send one request whose headers are fully controlled by the caller.

    `token` is True for the right token, False for none, or the value to
    send. `host` replaces the Host header; an empty string leaves it out.
    A `body` that is not bytes is sent as JSON.
    """
    conn = http.client.HTTPConnection(host_header, timeout=20)
    try:
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        if host != "":
            conn.putheader("Host", host_header if host is None else host)
        if token is not False:
            conn.putheader("X-C4-Studio-Token", TOKEN if token is True else token)
        if origin is not None:
            conn.putheader("Origin", origin)
        for name, value in extra or []:
            conn.putheader(name, value)
        payload = b""
        if body is not None:
            payload = body if isinstance(body, bytes) else json.dumps(body).encode()
            if content_type is not None:
                conn.putheader("Content-Type", content_type)
            conn.putheader("Content-Length", str(len(payload)))
        conn.endheaders(payload or None)
        response = conn.getresponse()
        return response.status, response.headers, response.read()
    finally:
        conn.close()


@pytest.fixture
def studio(tmp_path: Path) -> Iterator[tuple[str, str]]:
    """Run a server with a known token; yield its base URL and Host value."""
    server, thread = _start(tmp_path, token=TOKEN)
    host_header = f"127.0.0.1:{server.server_address[1]}"
    try:
        yield f"http://{host_header}", host_header
    finally:
        _stop(server, thread)


def test_page_is_served_with_the_token_and_safe_headers(studio) -> None:
    status, headers, body = _request(studio[1], "GET", "/?token=t0k3n", token=False)
    page = body.decode("utf-8")
    assert status == 200
    assert 'const STUDIO_TOKEN = "t0k3n";' in page
    assert 'src="/assets/logo-128.png?token=t0k3n"' in page
    assert "__C4_STUDIO_TOKEN" not in page
    assert headers["Cache-Control"] == "no-store"
    assert headers["Referrer-Policy"] == "no-referrer"


def test_page_sends_the_token_with_every_request() -> None:
    page = _html()
    # One wrapper owns the only direct fetch call and adds the header there.
    assert len(re.findall(r"\bfetch\(", page)) == 1
    assert '"X-C4-Studio-Token": STUDIO_TOKEN' in page
    assert 'history.replaceState(null, "", location.pathname)' in page


def test_custom_token_cannot_break_out_of_the_page(tmp_path: Path) -> None:
    token = "</script><img src=x>\"'\\&__C4_STUDIO_TOKEN_URL__"
    server, thread = _start(tmp_path, token=token)
    try:
        host_header = f"127.0.0.1:{server.server_address[1]}"
        status, _, body = _request(host_header, "GET", "/", token=token)
    finally:
        _stop(server, thread)
    page = body.decode("utf-8")
    assert status == 200
    assert token not in page and "<img src=x>" not in page
    literal = re.search(r"const STUDIO_TOKEN = (.*);", page)
    assert literal is not None and json.loads(literal.group(1)) == token


@pytest.mark.parametrize("token", ["", b"bytes", 7])
def test_unusable_custom_token_is_rejected(tmp_path: Path, token: Any) -> None:
    with pytest.raises(ValueError):
        IdleServer(("127.0.0.1", 0), _IdleHandler, cwd=str(tmp_path), token=token)


def test_default_token_is_new_for_each_server(tmp_path: Path) -> None:
    tokens = set()
    for _ in range(2):
        with IdleServer(("127.0.0.1", 0), _IdleHandler, cwd=str(tmp_path)) as server:
            tokens.add(server.token)
    assert len(tokens) == 2
    assert all(len(token) >= 43 for token in tokens)


def test_token_stays_out_of_logs_and_error_bodies(tmp_path: Path, capsys) -> None:
    server, thread = _start(tmp_path, token=TOKEN, verbose=True)
    port = server.server_address[1]
    host_header = f"127.0.0.1:{port}"
    try:
        assert _request(host_header, "GET", "/?token=t0k3n", token=False)[0] == 200
        # The parameter name may be percent-encoded, and so may the value.
        encoded = "/api/tree?%74oken=t0k3%6e"
        assert _request(host_header, "GET", encoded, token=False)[0] == 200
        status, _, body = _request(host_header, "GET", "/none?token=t0k3n")
        assert status == 404 and b"t0k3n" not in body
    finally:
        _stop(server, thread)
    log = capsys.readouterr().err
    assert "GET /" in log and " 200 " in log
    assert "t0k3" not in log


class _LoopbackOnlyServer(IdleServer):
    """Stand-in for `serve` tests: binds to loopback and returns at once.

    The tests ask for other addresses, but must never open a port on them.
    """

    def __init__(self, address: tuple[str, int], *args: Any, **options: Any) -> None:
        """Keep the requested port and replace the requested host."""
        super().__init__(("127.0.0.1", address[1]), *args, **options)

    def serve_forever(self, poll_interval: float = 0.5) -> None:
        """Return without serving."""


def test_non_loopback_host_needs_the_flag(monkeypatch, capsys) -> None:
    monkeypatch.setattr(idle, "IdleServer", _LoopbackOnlyServer)
    for host in ["0.0.0.0", "", "192.0.2.1", "localhost.evil.example"]:
        assert idle.serve(host=host, open_browser=False) == 2
        assert "--allow-remote" in capsys.readouterr().err


def test_allow_remote_starts_with_a_warning(monkeypatch, capsys) -> None:
    monkeypatch.setattr(idle, "IdleServer", _LoopbackOnlyServer)
    assert idle.serve(host="0.0.0.0", open_browser=False, allow_remote=True) == 0
    captured = capsys.readouterr()
    assert "warning" in captured.err and "controls this account" in captured.err
    assert re.search(r"http://0\.0\.0\.0:\d+/\?token=[\w-]{20,}", captured.out)


def test_serve_prints_a_link_with_the_token(monkeypatch, capsys) -> None:
    monkeypatch.setattr(IdleServer, "serve_forever", lambda self: None)
    assert idle.serve(open_browser=False) == 0
    captured = capsys.readouterr()
    assert re.search(r"http://127\.0\.0\.1:\d+/\?token=[\w-]{20,}", captured.out)
    assert captured.err == ""


def test_command_line_forwards_allow_remote(monkeypatch) -> None:
    seen: list[bool] = []

    def fake_serve(**options: Any) -> int:
        """Record the flag instead of starting a server."""
        seen.append(options["allow_remote"])
        return 0

    monkeypatch.setattr(idle, "serve", fake_serve)
    for command in ["idle", "studio"]:
        assert cli.main([command, "--allow-remote"]) == 0
        assert cli.main([command]) == 0
    assert idle.main(["--allow-remote"]) == 0
    assert seen == [True, False, True, False, True]

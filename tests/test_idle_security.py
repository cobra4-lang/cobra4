"""Tests for the request gate and the file access of Cobra4 Studio.

Each test talks to a real server on a free loopback port, because the gate
works on raw request data (method, headers, query string and body).
Test servers listen on loopback only, because Studio runs commands and must
never be reachable from the network, not even for the length of a test.
"""

from __future__ import annotations

import html
import http.client
import http.server
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import threading
from collections.abc import Callable, Iterator
from concurrent import futures
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace
from typing import Any
from urllib.parse import quote, urlparse
from urllib.request import url2pathname

import pytest

from cobra4 import cli, idle
from cobra4.idle import IdleServer, _html, _IdleHandler

TOKEN = "t0k3n"
FORBIDDEN = {"ok": False, "error": "forbidden"}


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


@pytest.fixture
def call(studio: tuple[str, str]) -> Callable[..., tuple[int, bytes]]:
    """Return a function that sends a request and gives (status, body)."""

    def send(method: str, path: str, **options: Any) -> tuple[int, bytes]:
        """Send one request to the running server."""
        status, _, body = _request(studio[1], method, path, **options)
        return status, body

    return send


def test_request_without_token_is_refused(call) -> None:
    for method, path in [
        ("GET", "/api/tree"),
        ("POST", "/api/terminal"),
        ("POST", "/"),
    ]:
        status, body = call(method, path, token=False, body={"command": "echo hi"})
        assert status == 403
        assert json.loads(body) == FORBIDDEN


@pytest.mark.parametrize(
    "path", ["/assets/logo-128.png", "/api/sample", "/api/none", "/none", "//["]
)
def test_every_path_is_behind_the_gate(call, path: str) -> None:
    status, body = call("GET", path, token=False)
    assert status == 403
    assert json.loads(body) == FORBIDDEN


@pytest.mark.parametrize("value", ["", "wrong", "t0k3n0", "t0k3", "\u00e9t\u00e9"])
def test_wrong_token_looks_like_a_missing_one(call, value: str) -> None:
    missing = call("GET", "/api/tree", token=False)
    assert call("GET", "/api/tree", token=value) == missing
    assert missing[0] == 403


@pytest.mark.parametrize("path", ["/", "/assets/logo-128.png"])
def test_page_and_logo_take_the_token_from_the_query(call, path: str) -> None:
    assert call("GET", f"{path}?token=t0k3n", token=False)[0] == 200
    for query in ["token=wrong", "token=%C3%A9", "token=", "token=t0k3n&token=t0k3n"]:
        assert call("GET", f"{path}?{query}", token=False)[0] == 403
    # The header decides when both are present.
    assert call("GET", f"{path}?token=t0k3n", token="wrong")[0] == 403


def test_api_takes_the_token_from_the_header_only(call) -> None:
    for method, path in [
        ("GET", "/api/tree"),
        ("GET", "/api/file"),
        ("GET", "/none"),
        ("POST", "/api/compile"),
        ("POST", "/"),
    ]:
        body = {"source": ""} if method == "POST" else None
        in_query = call(method, f"{path}?token=t0k3n", token=False, body=body)
        assert in_query == call(method, path, token=False, body=body)
        assert in_query[0] == 403 and json.loads(in_query[1]) == FORBIDDEN


@pytest.mark.parametrize("path", ["/", "//", "/?token=wrong", "/?x=<b>"])
def test_page_without_the_token_is_a_fixed_help_page(studio, path: str) -> None:
    status, headers, body = _request(studio[1], "GET", path, token=False)
    assert status == 403
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert headers["Cache-Control"] == "no-store"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    # The body is a constant, so it holds no token and no request data.
    assert body == idle._REOPEN_PAGE.encode("utf-8")
    assert TOKEN.encode() not in body
    assert b'"cobra4-studio-token"' in body


def test_help_page_is_only_for_the_page_itself(studio, call) -> None:
    for options in [{"host": "evil.example"}, {"origin": "https://evil.example"}]:
        status, headers, body = _request(studio[1], "GET", "/", token=False, **options)
        assert status == 403 and json.loads(body) == FORBIDDEN
        assert headers["Content-Type"].startswith("application/json")


def test_reload_leads_back_to_the_page(studio) -> None:
    """Follow a reload: the script of the help page adds the stored token."""
    steps = [("/?token=t0k3n", 200), ("/", 403), ("/?token=t0k3n", 200)]
    for path, expected in steps:
        status, headers, _ = _request(studio[1], "GET", path, token=False)
        assert status == expected
        assert headers["Content-Type"].startswith("text/html")


def test_foreign_host_is_refused(studio, call) -> None:
    port = studio[1].rpartition(":")[2]
    for host in [
        "evil.example",
        f"evil.example:{port}",
        "127.0.0.1",
        "127.0.0.1:1",
        f"127.0.0.1:{port}.evil.example",
        "",
    ]:
        assert call("GET", "/api/tree", host=host)[0] == 403


def test_host_must_name_the_bound_address(studio, call) -> None:
    port = studio[1].rpartition(":")[2]
    for name in ["127.0.0.1", "localhost", "LocalHost"]:
        assert call("GET", "/api/tree", host=f"{name}:{port}")[0] == 200
    # The server does not listen on these.
    for name in ["[::1]", "127.0.0.2"]:
        assert call("GET", "/api/tree", host=f"{name}:{port}")[0] == 403


def test_only_the_usual_loopback_address_is_called_localhost(
    monkeypatch, tmp_path: Path
) -> None:
    # Not every system has 127.0.0.2, so nothing is really bound here.
    monkeypatch.setattr(http.server.HTTPServer, "server_bind", lambda self: None)
    monkeypatch.setattr(IdleServer, "server_activate", lambda self: None)
    for port, expected in [
        (4321, {"127.0.0.2:4321"}),
        (80, {"127.0.0.2:80", "127.0.0.2"}),
    ]:
        address = ("127.0.0.2", port)
        with IdleServer(address, _IdleHandler, cwd=str(tmp_path)) as server:
            assert server.allowed_hosts == expected


def test_foreign_origin_is_refused(studio, call) -> None:
    body = {"source": ""}
    for origin in [
        "https://evil.example",
        "null",
        "",
        f"https://{studio[1]}",
        f"{studio[0]}/",
        "http://127.0.0.1",
    ]:
        assert call("POST", "/api/compile", origin=origin, body=body)[0] == 403
    assert call("POST", "/api/compile", origin=studio[0], body=body)[0] == 200


def test_repeated_headers_are_refused(call) -> None:
    for name in ["Host", "Origin", "X-C4-Studio-Token"]:
        extra = [(name, "other")]
        if name == "Origin":
            extra = extra * 2
        assert call("GET", "/api/tree", extra=extra)[0] == 403


def test_plain_text_post_never_runs_a_command(call, tmp_path: Path) -> None:
    marker = tmp_path / "ran.txt"
    cmd = f"python -c \"open(r'{marker}', 'w').close()\""
    status, _ = call(
        "POST",
        "/api/terminal",
        token=False,
        origin="https://evil.example",
        content_type="text/plain",
        body={"command": cmd},
    )
    assert status == 403 and not marker.exists()
    for content_type in ["text/plain", None, "application/jsonp"]:
        status, _ = call(
            "POST", "/api/terminal", content_type=content_type, body={"command": cmd}
        )
        assert status == 415
    assert not marker.exists()


def test_content_type_parameters_and_case_are_accepted(call) -> None:
    for content_type in ["application/json; charset=utf-8", "Application/JSON ;x=y"]:
        status, _ = call(
            "POST", "/api/compile", content_type=content_type, body={"source": ""}
        )
        assert status == 200


@pytest.mark.parametrize(
    "body", [b"", b"[]", b'"x"', b"null", b"{", b"\xff\xfe", b"[" * 200_000]
)
def test_body_must_be_a_json_object(call, body: bytes) -> None:
    status, answer = call("POST", "/api/compile", body=body)
    assert status == 400
    assert json.loads(answer) == FORBIDDEN


@pytest.mark.parametrize("length", ["-1", "abc", "+2", "9" * 5000, "9" * 30])
def test_malformed_content_length_is_refused(call, length: str) -> None:
    headers = [("Content-Type", "application/json"), ("Content-Length", length)]
    assert call("POST", "/api/compile", extra=headers)[0] == 400


def test_valid_request_is_served(call) -> None:
    assert call("GET", "/api/tree")[0] == 200
    status, body = call("POST", "/api/compile", body={"source": "x = 1\n"})
    assert status == 200 and json.loads(body)["ok"] is True


def test_page_is_served_with_the_token_and_safe_headers(studio) -> None:
    status, headers, body = _request(studio[1], "GET", "/?token=t0k3n", token=False)
    page = body.decode("utf-8")
    assert status == 200
    assert 'const STUDIO_TOKEN = "t0k3n";' in page
    assert 'src="/assets/logo-128.png?token=t0k3n"' in page
    assert "__C4_STUDIO_TOKEN" not in page
    assert headers["Cache-Control"] == "no-store"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"


def test_page_sends_the_token_with_every_request() -> None:
    page = _html()
    # One wrapper owns the only direct fetch call and adds the header there.
    assert len(re.findall(r"\bfetch\(", page)) == 1
    assert '"X-C4-Studio-Token": STUDIO_TOKEN' in page
    assert 'history.replaceState(null, "", location.pathname)' in page
    assert 'sessionStorage.setItem("cobra4-studio-token", STUDIO_TOKEN)' in page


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


def test_default_http_port_may_be_left_out_of_host(tmp_path: Path) -> None:
    with IdleServer(("127.0.0.1", 0), _IdleHandler, cwd=str(tmp_path)) as server:
        assert "localhost" not in server.allowed_hosts
        # Binding port 80 needs privileges on some systems, so only pretend.
        server.server_address = ("127.0.0.1", 80)
        assert {"localhost", "localhost:80"} <= server._host_values()


def test_other_methods_are_rejected(call) -> None:
    for method in ["PUT", "DELETE", "PATCH", "OPTIONS", "HEAD", "TRACE", "ODD"]:
        for token in [True, False]:
            assert call(method, "/api/tree", token=token)[0] == 405


def test_token_stays_out_of_logs_and_error_bodies(tmp_path: Path, capsys) -> None:
    server, thread = _start(tmp_path, token=TOKEN, verbose=True)
    port = server.server_address[1]
    host_header = f"127.0.0.1:{port}"
    try:
        assert _request(host_header, "GET", "/?token=t0k3n", token=False)[0] == 200
        # The parameter name may be percent-encoded, and so may the value.
        encoded = "/?%74oken=t0k3%6e"
        assert _request(host_header, "GET", encoded, token=False)[0] == 200
        status, _, body = _request(host_header, "GET", "/none?token=t0k3n")
        assert status == 404 and b"t0k3n" not in body
        # A malformed request line is refused by the HTTP layer itself.
        with socket.create_connection(("127.0.0.1", port), timeout=20) as raw:
            raw.sendall(b"GET /?token=t0k3n HTTP/1.1 extra\r\n\r\n")
            answer = b"".join(iter(lambda: raw.recv(4096), b""))
        assert b"bad request" in answer and b"t0k3n" not in answer
    finally:
        _stop(server, thread)
    log = capsys.readouterr().err
    assert "GET /" in log and " 200 " in log and "Bad request" in log
    assert "t0k3" not in log


def _exchange_old_style(port: int, request: bytes, *, end: bool = False) -> bytes:
    """Send a request of HTTP/0.9 as it is and return the whole answer.

    With `end` the client says that nothing more will come. The time limit is
    never part of a result: a server that does not answer fails the test.
    """
    with socket.create_connection(("127.0.0.1", port), timeout=20) as raw:
        raw.sendall(request)
        if end:
            raw.shutdown(socket.SHUT_WR)
        # That version has no status line; the answer ends with the connection.
        return b"".join(iter(lambda: raw.recv(4096), b""))


@pytest.mark.parametrize("line", [b"GET /", b"GET /?token=t0k3n"])
def test_request_without_headers_is_refused(studio, call, capsys, line: bytes) -> None:
    """A request of HTTP/0.9 names no host, so it is never served."""
    port = urlparse(studio[0]).port
    # Before Python 3.13 the HTTP layer looks for headers even after such a line,
    # and rightly waits for them until the client has ended its request.
    answer = _exchange_old_style(port, line + b"\r\n", end=True)
    assert json.loads(answer) == FORBIDDEN
    assert call("GET", "/api/tree")[0] == 200
    assert "Traceback" not in capsys.readouterr().err


@pytest.mark.parametrize("headers", ["none", "host", "host and token"])
@pytest.mark.parametrize("path", ["/", "/?token=t0k3n", "/api/tree"])
def test_headers_do_not_help_a_request_without_a_version(
    studio, call, capsys, path: str, headers: str
) -> None:
    """A first line of HTTP/0.9 is refused whatever follows it.

    Before Python 3.13 the headers after such a line are read like any others.
    So a valid host and the right token arrive, and must not be enough.
    """
    lines = [f"GET {path}"]
    if headers != "none":
        lines.append(f"Host: {studio[1]}")
    if headers == "host and token":
        lines.append(f"X-C4-Studio-Token: {TOKEN}")
    # The empty line at the end completes the request on every version.
    request = "\r\n".join([*lines, "", ""]).encode("ascii")
    answer = _exchange_old_style(urlparse(studio[0]).port, request)
    assert json.loads(answer) == FORBIDDEN
    assert call("GET", "/api/tree")[0] == 200
    assert "Traceback" not in capsys.readouterr().err


class _LoopbackOnlyServer(IdleServer):
    """Stand-in for `serve` tests: binds to loopback and returns at once.

    The tests ask for other addresses, but must never open a port on them. The
    server then reports the address it was asked for, as a real one would.
    """

    def __init__(self, address: tuple[str, int], *args: Any, **options: Any) -> None:
        """Keep the requested port and bind loopback for the requested host."""
        super().__init__(("127.0.0.1", address[1]), *args, **options)
        self.server_address = (address[0], self.server_address[1])

    def serve_forever(self, poll_interval: float = 0.5) -> None:
        """Return without serving."""


def _fail_to_bind(self: Any) -> None:
    """Fail the test instead of opening a port; replaces `server_bind`."""
    pytest.fail("the server tried to bind")


def test_non_loopback_host_needs_the_flag(monkeypatch, capsys) -> None:
    monkeypatch.setattr(http.server.HTTPServer, "server_bind", _fail_to_bind)
    # What counts is the address, so no name is loopback by itself.
    monkeypatch.setattr(socket, "gethostbyname", lambda name: "192.0.2.1")
    for host in ["192.0.2.1", "studio.example", "localhost"]:
        assert idle.serve(host=host, open_browser=False) == 2
        captured = capsys.readouterr()
        assert "--allow-remote" in captured.err and captured.out == ""


def test_name_is_resolved_once(monkeypatch, capsys) -> None:
    names: list[str] = []

    def resolve(name: str) -> str:
        """Answer loopback first and another address ever after."""
        names.append(name)
        return "127.0.0.1" if len(names) == 1 else "192.0.2.1"

    monkeypatch.setattr(socket, "gethostbyname", resolve)
    monkeypatch.setattr(IdleServer, "serve_forever", lambda self: None)
    assert idle.serve(host="localhost", open_browser=False) == 0
    assert names == ["localhost"]
    assert "running at http://127.0.0.1:" in capsys.readouterr().out


@pytest.mark.parametrize("allow_remote", [False, True])
@pytest.mark.parametrize("host", ["0.0.0.0", "::", "0:0:0:0:0:0:0:0", ""])
def test_wildcard_host_is_refused(
    monkeypatch, capsys, host: str, allow_remote: bool
) -> None:
    monkeypatch.setattr(idle, "IdleServer", _LoopbackOnlyServer)
    code = idle.serve(host=host, open_browser=False, allow_remote=allow_remote)
    captured = capsys.readouterr()
    assert code == 2 and captured.out == ""
    assert "concrete address" in captured.err
    assert captured.err.count("\n") == 1


def test_name_that_resolves_to_the_wildcard_is_never_bound(monkeypatch, capsys) -> None:
    monkeypatch.setattr(http.server.HTTPServer, "server_bind", _fail_to_bind)
    # What a name such as "0" resolves to depends on the system.
    monkeypatch.setattr(socket, "gethostbyname", lambda name: "0.0.0.0")
    assert idle.serve(host="0", open_browser=False, allow_remote=True) == 2
    captured = capsys.readouterr()
    assert "concrete address" in captured.err
    assert captured.out == "" and captured.err.count("\n") == 1


def test_address_that_cannot_be_bound_is_a_short_error(
    studio, monkeypatch, capsys
) -> None:
    used_port = int(studio[1].rpartition(":")[2])
    # 192.0.2.1 is reserved for documentation, so no machine has it.
    for options in [
        {"host": "::1"},
        {"port": used_port},
        {"port": 70000},
        {"host": "192.0.2.1", "allow_remote": True},
        {"host": "a..b", "allow_remote": True},
    ]:
        with monkeypatch.context() as patch:
            # Should a bind succeed after all, fail instead of serving forever.
            patch.setattr(IdleServer, "serve_forever", lambda self: None)
            assert idle.serve(open_browser=False, **options) == 2, options
        captured = capsys.readouterr()
        assert captured.err.startswith("error: ") and captured.out == ""
        assert captured.err.count("\n") == 1


def test_allow_remote_starts_with_a_warning(monkeypatch, capsys) -> None:
    monkeypatch.setattr(idle, "IdleServer", _LoopbackOnlyServer)
    assert idle.serve(host="192.0.2.1", open_browser=False, allow_remote=True) == 0
    captured = capsys.readouterr()
    assert "warning" in captured.err and "controls this account" in captured.err
    assert re.search(r"http://192\.0\.2\.1:\d+/\?token=[\w-]{20,}", captured.out)


def test_serve_prints_a_link_with_the_token(monkeypatch, capsys) -> None:
    monkeypatch.setattr(IdleServer, "serve_forever", lambda self: None)
    for host in ["127.0.0.1", "localhost"]:
        assert idle.serve(host=host, open_browser=False) == 0
        captured = capsys.readouterr()
        assert re.search(r"http://127\.0\.0\.1:\d+/\?token=[\w-]{20,}", captured.out)
        assert captured.err == ""


@pytest.mark.parametrize("ending", [None, KeyboardInterrupt, RuntimeError])
def test_browser_is_opened_on_a_private_file(monkeypatch, capsys, ending) -> None:
    opened: list[str] = []
    called = threading.Event()
    seen: dict[str, Any] = {}

    def record_open(address: str) -> bool:
        """Record the address instead of starting a browser."""
        opened.append(address)
        called.set()
        return True

    def look_at_the_file(self: IdleServer) -> None:
        """Stand in for the server loop: inspect the file, then end."""
        assert called.wait(timeout=10)
        path = Path(url2pathname(urlparse(opened[0]).path))
        seen.update(path=path, page=path.read_text(encoding="utf-8"))
        seen.update(mode=path.stat().st_mode, dir_mode=path.parent.stat().st_mode)
        seen.update(token=self.token)
        if ending is not None:
            raise ending

    monkeypatch.setattr(idle.webbrowser, "open", record_open)
    monkeypatch.setattr(IdleServer, "serve_forever", look_at_the_file)
    if ending is RuntimeError:
        with pytest.raises(RuntimeError):
            idle.serve()
    else:
        assert idle.serve() == 0

    link = re.search(r"http://\S+", capsys.readouterr().out)
    assert link is not None and seen["token"] in link.group()
    assert len(opened) == 1 and opened[0].startswith("file:")
    assert seen["token"] not in opened[0]
    assert f'location.replace("{link.group()}")' in seen["page"]
    assert f'href="{link.group()}"' in seen["page"]
    assert f'content="0; url={link.group()}"' in seen["page"]
    assert '<meta name="referrer" content="no-referrer">' in seen["page"]
    if os.name == "posix":
        assert stat.S_IMODE(seen["mode"]) == 0o600
        assert stat.S_IMODE(seen["dir_mode"]) == 0o700
    assert not seen["path"].exists() and not seen["path"].parent.exists()


def test_no_file_is_created_without_a_browser(monkeypatch) -> None:
    def fail(*args: Any, **options: Any) -> None:
        """Fail the test when a directory or a browser is asked for."""
        pytest.fail("nothing must be created or opened")

    monkeypatch.setattr(idle.tempfile, "mkdtemp", fail)
    monkeypatch.setattr(idle.webbrowser, "open", fail)
    monkeypatch.setattr(IdleServer, "serve_forever", lambda self: None)
    assert idle.serve(open_browser=False) == 0


def test_studio_runs_when_the_file_cannot_be_written(monkeypatch, capsys) -> None:
    def refuse(*args: Any, **options: Any) -> None:
        """Behave like a full or read-only disk."""
        raise OSError("disk full")

    def fail_to_open(address: str) -> None:
        """Fail the test instead of starting a real browser."""
        pytest.fail("no browser must be opened")

    monkeypatch.setattr(idle.tempfile, "mkdtemp", refuse)
    monkeypatch.setattr(idle.webbrowser, "open", fail_to_open)
    monkeypatch.setattr(IdleServer, "serve_forever", lambda self: None)
    assert idle.serve() == 0
    captured = capsys.readouterr()
    assert "?token=" in captured.out and "disk full" in captured.err


def test_browser_gets_an_absolute_address_from_a_relative_directory(
    monkeypatch, tmp_path: Path
) -> None:
    """Python 3.11 can give a temporary directory as a relative path."""
    opened: list[str] = []
    called = threading.Event()

    def make_directory(prefix: str) -> str:
        """Create the directory and return it as a relative path."""
        (tmp_path / prefix).mkdir()
        return prefix

    def record_open(address: str) -> None:
        """Record the address instead of starting a browser."""
        opened.append(address)
        called.set()

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(idle.tempfile, "mkdtemp", make_directory)
    monkeypatch.setattr(idle.webbrowser, "open", record_open)
    monkeypatch.setattr(IdleServer, "serve_forever", lambda self: called.wait(10))
    assert idle.serve() == 0
    page = tmp_path / "cobra4-studio-" / "studio.html"
    assert opened == [page.as_uri()]
    assert not page.parent.exists()


def test_link_is_escaped_in_the_private_file(tmp_path: Path) -> None:
    link = "http://127.0.0.1:1/?token=\"'</script><b>&"
    page = idle._write_link_page(tmp_path, link).read_text(encoding="utf-8")
    assert "<b>" not in page and page.count("</script>") == 1
    literal = re.search(r"location\.replace\((.*)\);", page)
    assert literal is not None and json.loads(literal.group(1)) == link
    href = re.search(r'href="([^"]*)"', page)
    assert href is not None and html.unescape(href.group(1)) == link
    # An existing file is never reused.
    with pytest.raises(FileExistsError):
        idle._write_link_page(tmp_path, link)


def test_command_line_forwards_allow_remote(monkeypatch) -> None:
    seen: list[bool] = []

    def fake_serve(**options: Any) -> int:
        """Record the flag instead of starting a server."""
        seen.append(options["allow_remote"])
        return 0

    monkeypatch.setattr(idle, "serve", fake_serve)
    assert cli.main(["studio", "--allow-remote"]) == 0
    assert cli.main(["studio"]) == 0
    assert idle.main(["--allow-remote"]) == 0
    assert seen == [True, False, True]


OUTSIDE = {"ok": False, "error": "path is outside the project"}
# The two answers for a directory that Studio does not copy.
LINK_IN_COPY = {
    "ok": False,
    "error": "directory contains a link, and Studio does not copy through links",
}
COPY_INTO_ITSELF = {"ok": False, "error": "cannot copy a directory into itself"}
NEW_FILE_TEXT = "x = 1\n"


def _link_directory(link: Path, target: Path) -> None:
    """Link to a directory: a junction on Windows, which needs no privilege."""
    if os.name == "nt":
        command = ["cmd", "/c", "mklink", "/J", str(link), str(target)]
        subprocess.run(command, check=True, capture_output=True)
    else:
        link.symlink_to(target, target_is_directory=True)


def _link_file(link: Path, target: Path) -> str:
    """Link to `target` and return the path, from the link on, that leads to it.

    Without the right to create a symbolic link (the usual case on Windows),
    the link leads to the directory of the target instead.
    """
    try:
        link.symlink_to(target)
    except OSError:
        _link_directory(link, target.parent)
        return f"{link.name}/{target.name}"
    return link.name


def _files(directory: Path) -> dict[str, bytes | str | None]:
    """Return everything below `directory` without going through any link.

    A file has its content as value, a directory None and a link the text of
    its target. So a tree can be compared whose links form a cycle or lead to
    nothing, and a link that was made to lead elsewhere shows. What a link leads
    to does not: a test that cares lists that directory too.
    """
    found: dict[str, bytes | str | None] = {}
    pending = [directory]
    while pending:
        current = pending.pop()
        for name in os.listdir(current):
            entry = current / name
            info = entry.lstat()
            attributes = getattr(info, "st_file_attributes", 0)
            key = str(entry.relative_to(directory))
            if stat.S_ISLNK(info.st_mode) or (
                attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
            ):
                found[key] = f"link to {os.readlink(entry)}"
            elif stat.S_ISDIR(info.st_mode):
                found[key] = None
                pending.append(entry)
            else:
                found[key] = entry.read_bytes()
    return found


def test_listing_does_not_go_through_links(tmp_path: Path) -> None:
    """Also not through one whose target is gone, which cannot be opened."""
    project, outside = tmp_path / "project", tmp_path / "outside"
    for directory in [project / "sub", outside / "gone"]:
        directory.mkdir(parents=True)
    (project / "sub" / "a.txt").write_bytes(b"inside")
    (outside / "keep.txt").write_bytes(b"outside")
    _link_directory(project / "sub" / "broken", outside / "gone")
    _link_directory(project / "link", outside)
    (outside / "gone").rmdir()
    found = _files(project)
    broken = found.pop(os.path.join("sub", "broken"))
    link = found.pop("link")
    assert found == {"sub": None, os.path.join("sub", "a.txt"): b"inside"}
    # Two links differ when their targets do.
    assert isinstance(broken, str) and broken.endswith("gone")
    assert isinstance(link, str) and link.endswith("outside")


def _uses_of(path: Any) -> list[tuple[str, str, dict[str, Any] | None]]:
    """Return one request for each place of the API that takes a path.

    The project of the test must contain `a.txt`.
    """
    actions = [
        {"action": action, "path": path}
        for action in ["new_file", "new_dir", "duplicate", "delete"]
    ]
    actions += [
        {"action": "rename", "path": path, "newPath": "b.txt"},
        {"action": "rename", "path": "a.txt", "newPath": path},
        {"action": "duplicate", "path": path, "newPath": "b.txt"},
    ]
    empty = isinstance(path, str) and not path.strip()
    if not empty:
        # Without a new path, a duplicate gets a name chosen by the server.
        actions.append({"action": "duplicate", "path": "a.txt", "newPath": path})
    uses: list[tuple[str, str, dict[str, Any] | None]] = [
        ("POST", "/api/file-action", action) for action in actions
    ]
    if isinstance(path, str):
        uses.insert(0, ("GET", "/api/file?path=" + quote(path), None))
    if not empty:
        # Left empty, the path means the scratch file for these routes.
        for route in ["save", "compile", "run", "format"]:
            uses.append(
                ("POST", f"/api/{route}", {"path": path, "source": NEW_FILE_TEXT})
            )
    return uses


def _assert_refused(call, project: Path, path: Any, outside: Path) -> None:
    """Check that every use of `path` is refused and changes no file."""
    before = _files(project), _files(outside)
    for method, route, body in _uses_of(path):
        status, answer = call(method, route, body=body)
        assert (status, json.loads(answer)) == (400, OUTSIDE), (route, body)
        assert (_files(project), _files(outside)) == before, (route, body)


@pytest.fixture
def outside(tmp_path: Path, tmp_path_factory) -> Path:
    """Fill the project with `a.txt`; return a directory next to it."""
    (tmp_path / "a.txt").write_text("inside", encoding="utf-8")
    directory = tmp_path_factory.mktemp("outside").resolve()
    (directory / "keep.txt").write_text("needle TOP SECRET", encoding="utf-8")
    return directory


@pytest.mark.parametrize("name", ["keep.txt", "new/new.txt"])
@pytest.mark.parametrize(
    "spelling", ["absolute", "slashes", "device", "dot-device", "share", "parent"]
)
def test_absolute_paths_outside_are_refused(
    call, tmp_path: Path, outside: Path, spelling: str, name: str
) -> None:
    # All of them name a file in the temporary directory of this test.
    target = outside / name
    drive, rest = os.path.splitdrive(target)
    path = {
        "absolute": str(target),
        "slashes": target.as_posix(),
        "device": "\\\\?\\" + str(target),
        "dot-device": "\\\\.\\" + str(target),
        "share": f"\\\\127.0.0.1\\{drive[:1] or 'x'}${rest}",
        "parent": str(tmp_path / ".." / outside.name / name),
    }[spelling]
    _assert_refused(call, tmp_path, path, outside)
    if spelling in {"device", "dot-device", "share"}:
        _assert_refused(call, tmp_path, path.replace("\\", "/"), outside)


def test_share_is_refused_before_it_is_contacted(monkeypatch, tmp_path: Path) -> None:
    def fail(*args: Any) -> None:
        """Fail the test instead of letting the system look up a server."""
        pytest.fail("the path must not be looked up")

    monkeypatch.setattr(idle, "_confine", fail)
    for path in ["\\\\server.invalid\\share\\x", "//server.invalid/share/x", "//x"]:
        with pytest.raises(PermissionError, match="^path is outside the project$"):
            idle._resolve_user_path(path, str(tmp_path))


def test_drive_relative_path_is_refused(call, tmp_path: Path, outside: Path) -> None:
    # The drive of the project, so that the name could only mean a file in it.
    drive = os.path.splitdrive(tmp_path)[0] or "C:"
    for path in [f"{drive}a.txt", f"{drive}new.txt", drive]:
        _assert_refused(call, tmp_path, path, outside)


@pytest.mark.parametrize("name", ["keep.txt", "new.txt"])
def test_parent_traversal_is_refused(
    call, tmp_path: Path, outside: Path, name: str
) -> None:
    up = os.path.relpath(outside, tmp_path.resolve()).replace("\\", "/")
    assert up.startswith("../")
    for path in [f"{up}/{name}", f"./{up}/{name}", f"no/../{up}/{name}"]:
        _assert_refused(call, tmp_path, path, outside)
        _assert_refused(call, tmp_path, path.replace("/", "\\"), outside)


def test_directory_link_out_of_the_project_is_refused(
    call, tmp_path: Path, outside: Path
) -> None:
    (outside / "sub").mkdir()
    _link_directory(tmp_path / "link", outside)
    for path in ["link", "link/keep.txt", "link/new.txt", "link/sub", "link/no/new"]:
        _assert_refused(call, tmp_path, path, outside)
    assert (tmp_path / "link").exists()


def test_link_to_a_missing_directory_outside_is_refused(
    call, tmp_path: Path, outside: Path
) -> None:
    (outside / "gone").mkdir()
    _link_directory(tmp_path / "link", outside / "gone")
    (outside / "gone").rmdir()
    for path in ["link", "link/new.txt"]:
        _assert_refused(call, tmp_path, path, outside)


def test_file_link_out_of_the_project_is_refused(
    call, tmp_path: Path, outside: Path
) -> None:
    path = _link_file(tmp_path / "link.txt", outside / "keep.txt")
    _assert_refused(call, tmp_path, path, outside)


def test_home_directory_is_not_expanded(
    call, monkeypatch, tmp_path: Path, outside: Path
) -> None:
    home = outside / "me"
    for directory in [home, outside / "other"]:
        directory.mkdir()
        (directory / "x.txt").write_text("TOP SECRET", encoding="utf-8")
    for variable in ["HOME", "USERPROFILE"]:
        monkeypatch.setenv(variable, str(home))
    monkeypatch.setenv("USERNAME", "me")
    before = _files(outside)
    for name in ["~", "~other"]:
        # The name is that of an ordinary directory, which does not exist yet.
        status, body = call("GET", f"/api/file?path={name}/x.txt")
        assert status == 400 and b"SECRET" not in body
        body = {"path": f"{name}/x.txt", "source": "mine"}
        assert call("POST", "/api/save", body=body)[0] == 200
        assert (tmp_path / name / "x.txt").read_text(encoding="utf-8") == "mine"
        action = {"action": "delete", "path": name}
        assert call("POST", "/api/file-action", body=action)[0] == 200
        assert not (tmp_path / name).exists()
    assert _files(outside) == before


@pytest.mark.parametrize(
    "path",
    ["a.txt\0", "a\n.txt", "\x01", "a\x7f", "a\x85b"]
    + ["a.txt.", "a.txt. .", "...", "new./b.txt", "new /b.txt", ".. /a", " "]
    + ["", None, 7, ["a.txt"]],
)
def test_ambiguous_and_empty_names_are_refused(
    call, tmp_path: Path, outside: Path, path: Any
) -> None:
    if path is None:
        # A missing path is refused where a file must be named.
        assert call("GET", "/api/file")[0] == 400
        for body in [{"action": "delete"}, {"action": "rename", "path": "a.txt"}]:
            status, answer = call("POST", "/api/file-action", body=body)
            assert (status, json.loads(answer)) == (400, OUTSIDE)
        assert (tmp_path / "a.txt").exists()
        return
    _assert_refused(call, tmp_path, path, outside)


@pytest.mark.only_on("windows", reason="ordinary file names elsewhere")
def test_windows_streams_and_devices_are_refused(
    call, tmp_path: Path, outside: Path
) -> None:
    for path in ["a.txt:x", "a.txt::$DATA", "NUL", "new/nul", "new::$INDEX_ALLOCATION"]:
        _assert_refused(call, tmp_path, path, outside)


@pytest.mark.only_on("windows", reason="no network paths elsewhere")
def test_project_on_a_share_accepts_its_own_paths() -> None:
    root = PureWindowsPath("//server/share/project")
    for path in ["//server/share/project/a", "\\\\SERVER\\share\\project\\a", "a"]:
        assert idle._is_plain_path(path, root)
    for path in ["//server/share/project2/a", "//server/other/a", "//server/share"]:
        assert not idle._is_plain_path(path, root)


def test_terminal_ignores_a_directory_in_the_request(
    call, tmp_path: Path, outside: Path
) -> None:
    before = _files(outside)
    body = {"command": "echo x> made.txt", "cwd": str(outside), "path": str(outside)}
    assert call("POST", "/api/terminal", body=body)[0] == 200
    assert (tmp_path / "made.txt").exists() and _files(outside) == before


def test_only_the_exact_project_directory_counts(monkeypatch, tmp_path: Path) -> None:
    # Windows can hold directories whose names differ in case only.
    root = (tmp_path / "project").resolve()
    other = root.with_name("PROJECT") / "a.txt"
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False: other)
    with pytest.raises(PermissionError):
        idle._confine(root / "a.txt", root)


def test_project_root_is_never_changed(call, tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "a.txt").write_text("inside", encoding="utf-8")
    _link_directory(tmp_path / "self", tmp_path)
    spellings = [".", "./", "sub/..", "sub/../", str(tmp_path), "self"]
    for path in spellings:
        requests = [
            ("/api/file-action", {"action": "delete", "path": path}),
            ("/api/file-action", {"action": "new_file", "path": path}),
            ("/api/file-action", {"action": "new_dir", "path": path}),
            ("/api/file-action", {"action": "duplicate", "path": path}),
            ("/api/file-action", {"action": "rename", "path": path, "newPath": "b"}),
            ("/api/file-action", {"action": "rename", "path": "sub", "newPath": path}),
            ("/api/save", {"path": path, "source": ""}),
            ("/api/run", {"path": path, "source": ""}),
        ]
        for route, body in requests:
            assert call("POST", route, body=body)[0] == 400, (route, body)
    assert sorted(entry.name for entry in tmp_path.iterdir()) == ["self", "sub"]
    assert (tmp_path / "sub" / "a.txt").read_text(encoding="utf-8") == "inside"


@pytest.mark.parametrize(
    "name", ["a.c4", "src/deep/a.c4", "with space.c4", "citt\u00e0 \u65e5.c4", ".env"]
)
def test_files_of_the_project_keep_working(call, tmp_path: Path, name: str) -> None:
    """Save, open, rename and delete the way the page does."""
    root = tmp_path.resolve()
    save = {"path": name, "source": NEW_FILE_TEXT}
    status, answer = call("POST", "/api/save", body=save)
    # The page keeps the absolute path of the answer for its next requests.
    absolute = json.loads(answer)["path"]
    assert status == 200 and Path(absolute) == root / name
    spellings = [name, absolute, f"src/../{name}", str(tmp_path / name)]
    if os.name == "nt":
        spellings += [name.replace("/", "\\"), absolute.replace("\\", "/")]
        spellings += [absolute.upper(), absolute.lower()]
    for path in spellings:
        status, answer = call("GET", "/api/file?path=" + quote(path))
        assert status == 200, path
        assert json.loads(answer) == {
            "ok": True,
            "source": NEW_FILE_TEXT,
            "path": absolute,
        }
        for route in ["compile", "format"]:
            assert call("POST", f"/api/{route}", body={**save, "path": path})[0] == 200
    assert call("POST", "/api/save", body={"path": absolute, "source": "y"})[0] == 200
    assert (root / name).read_text(encoding="utf-8") == "y"

    for action, answered in [
        ({"action": "rename", "path": name, "newPath": f"to/{name}"}, f"to/{name}"),
        ({"action": "duplicate", "path": f"to/{name}", "newPath": "b"}, "b"),
        ({"action": "delete", "path": "b"}, "b"),
        ({"action": "delete", "path": f"to/{name}"}, f"to/{name}"),
    ]:
        status, answer = call("POST", "/api/file-action", body=action)
        assert (status, json.loads(answer)) == (200, {"ok": True, "path": answered})
    assert not [value for value in _files(root).values() if value is not None]


def test_run_takes_a_path_of_the_project(call, tmp_path: Path) -> None:
    for path in ["src/main.c4", str(tmp_path / "main.c4"), ""]:
        body = {"path": path, "source": 'print("hi")\n'}
        status, answer = call("POST", "/api/run", body=body)
        assert status == 200 and json.loads(answer)["stdout"].strip() == "hi"
    assert _files(tmp_path) == {}


def test_error_of_a_file_does_not_repeat_the_resolved_path(
    call, tmp_path: Path
) -> None:
    status, answer = call("GET", "/api/file?path=missing.c4")
    assert status == 400 and tmp_path.name.encode() not in answer
    assert json.loads(answer)["error"] != OUTSIDE["error"]


@pytest.mark.parametrize("source", ["x = '\ud800'\n", None, 7])
def test_save_that_is_not_text_leaves_the_file_as_it_is(
    call, tmp_path: Path, source: Any
) -> None:
    """Nothing is written, and no directory is made, for such a source."""
    (tmp_path / "keep.txt").write_bytes(b"mine\n")
    for path in ["keep.txt", "new/x.txt"]:
        body = {"path": path, "source": source}
        status, answer = call("POST", "/api/save", body=body)
        error = "source cannot be written as UTF-8 text"
        assert (status, json.loads(answer)) == (400, {"ok": False, "error": error})
        assert _files(tmp_path) == {"keep.txt": b"mine\n"}
    body = {"path": "keep.txt", "source": "changed"}
    assert call("POST", "/api/save", body=body)[0] == 200


def test_file_that_is_not_text_is_not_opened(call, tmp_path: Path) -> None:
    """The answer says why, and the next request is served."""
    (tmp_path / "data.bin").write_bytes(b"\xff\xfe\x00")
    (tmp_path / "a.txt").write_bytes(b"mine")
    status, answer = call("GET", "/api/file?path=data.bin")
    error = "file is not UTF-8 text"
    assert (status, json.loads(answer)) == (400, {"ok": False, "error": error})
    status, answer = call("GET", "/api/file?path=a.txt")
    assert (status, json.loads(answer)["source"]) == (200, "mine")


@pytest.mark.parametrize("route", ["save", "open"])
def test_path_is_decided_before_the_text(call, outside: Path, route: str) -> None:
    """A path outside the project gets the same answer whatever the text is."""
    path = str(outside / "data.bin")
    (outside / "data.bin").write_bytes(b"\xff")
    if route == "save":
        body = {"path": path, "source": "\ud800"}
        status, answer = call("POST", "/api/save", body=body)
    else:
        status, answer = call("GET", f"/api/file?path={quote(path)}")
    assert (status, json.loads(answer)) == (400, OUTSIDE)


def test_tree_and_search_stay_in_the_project(
    call, tmp_path: Path, outside: Path
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.c4").write_text("needle\n", encoding="utf-8")
    _link_directory(tmp_path / "src" / "out", outside)
    _link_directory(tmp_path / "again", tmp_path / "src")
    _link_file(tmp_path / "link.txt", outside / "keep.txt")
    tree = json.loads(call("GET", "/api/tree")[1])["tree"]
    found = {child["path"]: child for child in tree["children"]}
    # Links that stay in the project are listed, the others are left out.
    assert set(found) == {"a.txt", "again", "src"}
    # The directory has its content under its own name, not under the link's,
    # although the link comes first in the list.
    assert [child["path"] for child in found["src"]["children"]] == ["src/main.c4"]
    assert found["again"]["children"] == []
    status, answer = call("GET", "/api/search?q=needle")
    assert status == 200 and b"SECRET" not in answer
    results = [item["path"] for item in json.loads(answer)["results"]]
    assert results == ["src/main.c4"]


def test_duplicate_never_copies_files_from_outside(
    call, tmp_path: Path, outside: Path
) -> None:
    (tmp_path / "real").mkdir()
    _link_directory(tmp_path / "real" / "out", outside)
    (tmp_path / "src").mkdir()
    # The way out is behind a link that itself stays in the project.
    _link_directory(tmp_path / "src" / "in", tmp_path / "real")
    for path in ["real", "src"]:
        action = {"action": "duplicate", "path": path, "newPath": "copy"}
        status, answer = call("POST", "/api/file-action", body=action)
        # A directory with a link is not copied, wherever the link leads.
        assert (status, json.loads(answer)) == (400, LINK_IN_COPY)
        assert not (tmp_path / "copy").exists()


@pytest.mark.parametrize(
    ("new_path", "answered"),
    # The second name starts like the source without being below it.
    [(None, "src copy"), ("src2/new/copy", "src2/new/copy")],
)
def test_directory_without_links_is_duplicated(
    call, tmp_path: Path, new_path: str | None, answered: str
) -> None:
    """A tree of real directories and files is copied whole."""
    (tmp_path / "src" / "deep" / "deeper").mkdir(parents=True)
    (tmp_path / "src" / "deep" / "empty").mkdir()
    (tmp_path / "src" / "top.txt").write_text("top", encoding="utf-8")
    (tmp_path / "src" / "deep" / "a b.txt").write_text("a", encoding="utf-8")
    (tmp_path / "src" / "deep" / "deeper" / "c.txt").write_bytes(b"\x00c\r\n")
    expected = {
        "top.txt": b"top",
        "deep": None,
        os.path.join("deep", "a b.txt"): b"a",
        os.path.join("deep", "empty"): None,
        os.path.join("deep", "deeper"): None,
        os.path.join("deep", "deeper", "c.txt"): b"\x00c\r\n",
    }
    action = {"action": "duplicate", "path": "src", "newPath": new_path}
    status, answer = call("POST", "/api/file-action", body=action)
    assert (status, json.loads(answer)) == (200, {"ok": True, "path": answered})
    # Every directory and every file is there, with the same content.
    assert _files(tmp_path / answered) == expected
    assert _files(tmp_path / "src") == expected


def test_automatic_name_of_a_duplicate_is_checked_too(
    call, tmp_path: Path, outside: Path
) -> None:
    (outside / "gone").mkdir()
    _link_directory(tmp_path / "a copy.txt", outside / "gone")
    (outside / "gone").rmdir()
    before = _files(outside)
    action = {"action": "duplicate", "path": "a.txt"}
    status, answer = call("POST", "/api/file-action", body=action)
    assert (status, json.loads(answer)) == (400, OUTSIDE)
    assert _files(outside) == before


def test_deleting_a_directory_keeps_what_its_links_lead_to(
    call, tmp_path: Path, outside: Path
) -> None:
    (tmp_path / "src").mkdir()
    _link_directory(tmp_path / "src" / "out", outside)
    before = _files(outside)
    action = {"action": "delete", "path": "src"}
    assert call("POST", "/api/file-action", body=action)[0] == 200
    assert not (tmp_path / "src").exists() and _files(outside) == before


def test_snippets_file_must_be_in_the_project(
    call, tmp_path: Path, outside: Path
) -> None:
    snippets = [{"title": "SECRET", "code": "x"}]
    stored = outside / "snippets.json"
    stored.write_text(json.dumps(snippets), encoding="utf-8")
    before = _files(outside)
    _link_file(tmp_path / "cobra4.snippets.json", stored)
    # The built-in snippets are still there, those behind the link are not.
    status, answer = call("GET", "/api/snippets")
    assert status == 200 and b"SECRET" not in answer
    assert json.loads(answer)["snippets"]
    status, answer = call("POST", "/api/snippets", body={"snippets": snippets})
    assert (status, json.loads(answer)) == (400, OUTSIDE)
    assert _files(outside) == before


def _symlink(link: Path, target: str, *, directory: bool = False) -> None:
    """Create a symbolic link, or skip the test where that is not allowed."""
    try:
        link.symlink_to(target, target_is_directory=directory)
    except OSError as error:
        pytest.skip(f"symbolic links are not available to this user: {error}")


def _chained_link(project: Path, outside: Path, shape: str) -> str:
    """Build a link to a missing target behind a second link that leads outside.

    Returns the path to request. The project must not contain `way` or `link`.
    """
    way, link = project / "way", project / "link"
    if shape == "only symbolic links":
        up = os.path.relpath(outside, project.resolve())
        _symlink(way, up, directory=True)
        _symlink(link, os.path.join("way", "new.txt"))
        return "link"
    _link_directory(way, outside)
    if shape.startswith("junction"):
        _link_directory(link, way / "gone")
    elif shape.startswith("directory link"):
        _symlink(link, os.path.join("way", "gone"), directory=True)
    elif shape == "absolute link":
        _symlink(link, str(way / "new.txt"))
    elif shape == "link to a link":
        _symlink(project / "first", os.path.join("way", "new.txt"))
        _symlink(link, "first")
    else:
        _symlink(link, os.path.join("way", "new.txt"))
    return "link/x.txt" if shape.endswith("file below") else "link"


@pytest.mark.parametrize(
    "shape",
    [
        "junction",
        "junction, file below",
        "relative link",
        "absolute link",
        "link to a link",
        "directory link",
        "directory link, file below",
        "only symbolic links",
    ],
)
def test_chain_of_links_out_of_the_project_is_refused(
    call, tmp_path: Path, outside: Path, shape: str
) -> None:
    path = _chained_link(tmp_path, outside, shape)
    _assert_refused(call, tmp_path, path, outside)


@pytest.mark.parametrize(
    ("name", "route", "body"),
    [
        ("link", "save", {"path": "link", "source": "x"}),
        ("link", "file-action", {"action": "new_file", "path": "link"}),
        ("link", "file-action", {"action": "new_dir", "path": "link"}),
        (
            "link",
            "file-action",
            {"action": "duplicate", "path": "a.txt", "newPath": "link"},
        ),
        (
            "link",
            "file-action",
            {"action": "rename", "path": "a.txt", "newPath": "link"},
        ),
        ("cobra4.snippets.json", "snippets", {"snippets": [{"code": "x"}]}),
        ("a copy.txt", "file-action", {"action": "duplicate", "path": "a.txt"}),
        ("idle_scratch.c4", "save", {"source": "x"}),
    ],
)
def test_nothing_is_created_through_a_chain_of_links(
    call, tmp_path: Path, outside: Path, name: str, route: str, body: dict[str, Any]
) -> None:
    _link_directory(tmp_path / "way", outside)
    _link_directory(tmp_path / name, tmp_path / "way" / "gone")
    before = _files(outside)
    status, answer = call("POST", f"/api/{route}", body=body)
    assert _files(outside) == before
    assert (status, json.loads(answer)) == (400, OUTSIDE)
    assert (tmp_path / "a.txt").exists()


def test_tree_and_search_leave_out_a_chain_of_links(
    call, tmp_path: Path, outside: Path
) -> None:
    _link_directory(tmp_path / "way", outside)
    _link_directory(tmp_path / "link", tmp_path / "way" / "gone")
    tree = json.loads(call("GET", "/api/tree")[1])["tree"]
    assert [child["path"] for child in tree["children"]] == ["a.txt"]
    assert json.loads(call("GET", "/api/search?q=needle")[1])["results"] == []


def test_chain_of_links_inside_the_project_is_followed(call, tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    _link_directory(tmp_path / "way", tmp_path / "src")
    _link_directory(tmp_path / "link", tmp_path / "way" / "new")
    body = {"path": "link/x.txt", "source": "mine"}
    status, answer = call("POST", "/api/save", body=body)
    expected = tmp_path.resolve() / "src" / "new" / "x.txt"
    assert status == 200 and Path(json.loads(answer)["path"]) == expected
    assert expected.read_text(encoding="utf-8") == "mine"


def test_result_that_still_holds_a_link_is_never_accepted(
    monkeypatch, tmp_path: Path, outside: Path
) -> None:
    root = tmp_path.resolve()
    _link_directory(root / "way", outside)
    # Stand in for a system whose path resolution leaves every link in place.
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False: self.absolute())
    for name in ["way", "way/keep.txt", "way/new.txt", "way/no/new.txt"]:
        with pytest.raises(PermissionError, match="^path is outside the project$"):
            idle._resolve_user_path(name, str(root))
    for name in ["a.txt", "new/new.txt", "."]:
        assert idle._resolve_user_path(name, str(root)) == root / name


def test_component_that_cannot_be_examined_is_refused(
    monkeypatch, tmp_path: Path
) -> None:
    def deny(self: Path) -> None:
        """Behave like a component whose kind the system does not tell."""
        raise PermissionError("denied")

    root = tmp_path.resolve()
    monkeypatch.setattr(Path, "lstat", deny)
    with pytest.raises(PermissionError, match="^path is outside the project$"):
        idle._confine(root / "a.txt", root)


@pytest.mark.parametrize(
    "name",
    ["CON", "prn", "aux.txt", "sub/Nul.tar.gz", "COM1", "com9.c4", "LPT5", "nul .txt"]
    + ["COM\u00b9", "lpt\u00b3.txt", "conin$", "CONOUT$.txt", "aux/x.txt"],
)
def test_device_names_are_refused_on_windows_only(
    call, tmp_path: Path, outside: Path, name: str
) -> None:
    if os.name == "nt":
        _assert_refused(call, tmp_path, name, outside)
        _assert_refused(call, tmp_path, str(tmp_path / name), outside)
    else:
        body = {"path": name, "source": "mine"}
        assert call("POST", "/api/save", body=body)[0] == 200
        assert (tmp_path / name).read_text(encoding="utf-8") == "mine"


def test_names_that_only_look_like_devices_are_accepted(call, tmp_path: Path) -> None:
    for name in ["console.c4", "com10", "com", "com0.txt", "my.con", "nul_/x", "aux-1"]:
        body = {"path": name, "source": "mine"}
        assert call("POST", "/api/save", body=body)[0] == 200
        assert (tmp_path / name).read_text(encoding="utf-8") == "mine"


def test_tree_and_search_leave_out_names_that_are_refused(call, tmp_path: Path) -> None:
    # With this prefix, Windows takes a name as it is written.
    prefix = "\\\\?\\" if os.name == "nt" else ""
    created = [Path(f"{prefix}{tmp_path.resolve() / name}") for name in ["dot.", "ok"]]
    if os.name == "nt":
        created.append(Path(f"{prefix}{tmp_path.resolve() / 'aux.txt'}"))
    try:
        for path in created:
            path.write_text("needle", encoding="utf-8")
        tree = json.loads(call("GET", "/api/tree")[1])["tree"]
        found = json.loads(call("GET", "/api/search?q=needle")[1])["results"]
    finally:
        for path in created:
            path.unlink(missing_ok=True)
    assert [child["path"] for child in tree["children"]] == ["ok"]
    assert [item["path"] for item in found] == ["ok"]


def test_whitespace_around_a_path_is_ignored(
    call, tmp_path: Path, outside: Path
) -> None:
    root = tmp_path.resolve()
    body = {"path": "  my file.c4 \t", "source": "mine"}
    status, answer = call("POST", "/api/save", body=body)
    assert status == 200 and Path(json.loads(answer)["path"]) == root / "my file.c4"
    status, answer = call("GET", "/api/file?path=" + quote(f" {root / 'my file.c4'} "))
    assert status == 200 and json.loads(answer)["source"] == "mine"
    for route in ["compile", "format"]:
        assert call("POST", f"/api/{route}", body={**body, "source": ""})[0] == 200
    for action, answered in [
        ({"action": "rename", "path": " my file.c4 ", "newPath": " b.c4 "}, "b.c4"),
        ({"action": "duplicate", "path": " b.c4", "newPath": "  "}, "b copy.c4"),
        ({"action": "delete", "path": "b.c4 "}, "b.c4"),
    ]:
        status, answer = call("POST", "/api/file-action", body=action)
        assert (status, json.loads(answer)) == (200, {"ok": True, "path": answered})
    # What is checked is the text without the whitespace.
    for path in [f" {outside / 'keep.txt'} ", " ../x ", " a.txt. "]:
        _assert_refused(call, tmp_path, path, outside)


@pytest.mark.parametrize("path", ["", "  ", None])
def test_save_without_a_path_writes_the_scratch_file(
    call, tmp_path: Path, path: str | None
) -> None:
    body = {"path": path, "source": "mine"}
    status, answer = call("POST", "/api/save", body=body)
    scratch = tmp_path.resolve() / "idle_scratch.c4"
    assert status == 200 and Path(json.loads(answer)["path"]) == scratch
    assert _files(tmp_path) == {"idle_scratch.c4": b"mine"}


def _entry_info(
    tag: int, *, mode: int = stat.S_IFREG, attributes: int | None = None
) -> SimpleNamespace:
    """Return what `lstat` gives on Windows for an entry with a reparse tag."""
    if attributes is None:
        attributes = stat.FILE_ATTRIBUTE_REPARSE_POINT
    return SimpleNamespace(
        st_mode=mode, st_file_attributes=attributes, st_reparse_tag=tag
    )


def test_only_entries_that_stand_for_another_name_redirect() -> None:
    for tag, expected in [
        (0xA000000C, True),  # symbolic link
        (0xA0000003, True),  # mount point, which includes junctions
        (0x20001234, True),  # made up, with the name-surrogate bit
        (0x9000001A, False),  # cloud file
        (0x9000601A, False),  # cloud file, as OneDrive marks it
        (0x80000017, False),  # compressed by the system
        (0x80000013, False),  # deduplicated
        (0, True),  # a reparse point whose kind is not reported
    ]:
        assert idle._redirects(_entry_info(tag)) is expected, hex(tag)
    # An ordinary Windows entry has no tag.
    assert not idle._redirects(_entry_info(0, attributes=0))
    # Other systems report neither attributes nor a tag, only the mode.
    assert idle._redirects(SimpleNamespace(st_mode=stat.S_IFLNK))
    assert not idle._redirects(SimpleNamespace(st_mode=stat.S_IFDIR))


@pytest.mark.parametrize(("tag", "accepted"), [(0x9000001A, True), (0xA0000003, False)])
def test_cloud_files_belong_to_the_project(
    monkeypatch, tmp_path: Path, tag: int, accepted: bool
) -> None:
    root = tmp_path.resolve()
    (root / "sub").mkdir()
    (root / "sub" / "a.txt").write_text("needle", encoding="utf-8")
    real_lstat = Path.lstat

    def lstat(self: Path) -> Any:
        """Report the tag for `sub` and for the file in it."""
        if self in {root / "sub", root / "sub" / "a.txt"}:
            mode = real_lstat(self).st_mode
            return _entry_info(tag, mode=mode)
        return real_lstat(self)

    monkeypatch.setattr(Path, "lstat", lstat)
    if accepted:
        path = idle._resolve_user_path("sub/a.txt", str(root))
        assert path == root / "sub" / "a.txt"
        found = idle.search_project(str(root), "needle")["results"]
        assert [item["path"] for item in found] == ["sub/a.txt"]
        tree = idle.project_tree(str(root))["tree"]
        assert [child["path"] for child in tree["children"]] == ["sub"]
    else:
        with pytest.raises(PermissionError, match="^path is outside the project$"):
            idle._resolve_user_path("sub/a.txt", str(root))


def _keep_paths_unresolved(monkeypatch) -> None:
    """Make path resolution return its input, so that only the checks count."""
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False: self)


@pytest.mark.parametrize(
    "result",
    ["no/../../x", "no/../a.txt", "sub/../../x", "a.txt/../../x", "..", "sub/no/.."]
    + ["sub/new.", "sub./new", "sub/new ", "sub /new", "sub/n\new"]
    + (
        ["J::$INDEX_ALLOCATION/new", "a.txt::$DATA", "x:y", "sub/J:/new", "sub/NUL"]
        if os.name == "nt"
        else ["sub/x\\y"]
    ),
)
def test_result_with_a_name_that_is_not_plain_is_refused(
    monkeypatch, tmp_path: Path, outside: Path, result: str
) -> None:
    root = tmp_path.resolve()
    (root / "sub").mkdir()
    _keep_paths_unresolved(monkeypatch)
    # Joined as text, because joining paths would already interpret the names.
    path = Path(f"{root}{os.sep}{result.replace('/', os.sep)}")
    with pytest.raises(PermissionError, match="^path is outside the project$"):
        idle._confine(path, root)


@pytest.mark.parametrize("name", ["", ".", ".."])
def test_result_with_a_step_that_is_no_name_is_refused(
    monkeypatch, tmp_path: Path, name: str
) -> None:
    root = tmp_path.resolve()
    # A path object drops empty steps and dots by itself, so stand in for one.
    result = SimpleNamespace(parts=(*root.parts, name, "a.txt"))
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False: result)
    with pytest.raises(PermissionError, match="^path is outside the project$"):
        idle._confine(root / "a.txt", root)


def test_plain_result_is_returned_as_the_project_and_its_names(
    monkeypatch, tmp_path: Path, outside: Path
) -> None:
    root = tmp_path.resolve()
    (root / "sub").mkdir()
    _keep_paths_unresolved(monkeypatch)
    for names in [(), ("a.txt",), ("sub",), ("sub", "new"), ("no", "..x", ".y z")]:
        assert idle._confine(Path(os.path.join(root, *names)), root).parts == (
            *root.parts,
            *names,
        )


def test_check_stops_when_a_join_leaves_the_directory(
    monkeypatch, tmp_path: Path
) -> None:
    root = tmp_path.resolve()
    # Even if the rule for names let such a name through.
    monkeypatch.setattr(idle, "_is_plain_name", lambda name: True)
    absolute = str(tmp_path.parent.resolve())
    result = SimpleNamespace(parts=(*root.parts, absolute))
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False: result)
    with pytest.raises(PermissionError, match="^path is outside the project$"):
        idle._confine(root / "a.txt", root)


def _verbatim_link(project: Path, outside: Path, name: str, shape: str) -> None:
    """Link `name` to a missing file outside, with a target Windows keeps as is."""
    root = project.resolve()
    if shape == "parent steps":
        up = os.path.relpath(outside, root)
        target = f"\\\\?\\{root}\\no\\..\\{up}\\gone\\new.txt"
    else:
        _link_directory(project / "J", outside)
        target = ".\\J::$INDEX_ALLOCATION\\new.txt"
    _symlink(project / name, target)


def _requests_to_create(path: str) -> list[tuple[str, str, dict[str, Any]]]:
    """Return (link name, route, body) of each request that would create `path`."""
    action = "file-action"
    return [
        ("rel", "save", {"path": path, "source": "x"}),
        ("rel", action, {"action": "new_file", "path": path}),
        ("rel", action, {"action": "new_dir", "path": path}),
        ("rel", action, {"action": "duplicate", "path": "a.txt", "newPath": path}),
        ("rel", action, {"action": "duplicate", "path": "sub", "newPath": path}),
        ("rel", action, {"action": "rename", "path": "a.txt", "newPath": path}),
    ]


@pytest.mark.only_on("windows", reason="link targets that only Windows has")
@pytest.mark.parametrize("shape", ["parent steps", "stream type"])
@pytest.mark.parametrize(
    ("name", "route", "body"),
    [
        *_requests_to_create("rel"),
        *_requests_to_create("rel/x.txt"),
        ("cobra4.snippets.json", "snippets", {"snippets": [{"code": "x"}]}),
        ("a copy.txt", "file-action", {"action": "duplicate", "path": "a.txt"}),
        ("idle_scratch.c4", "save", {"path": "", "source": "x"}),
    ],
)
def test_nothing_is_created_through_a_link_kept_verbatim(
    call,
    tmp_path: Path,
    outside: Path,
    shape: str,
    name: str,
    route: str,
    body: dict[str, Any],
) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.txt").write_text("b", encoding="utf-8")
    _verbatim_link(tmp_path, outside, name, shape)
    before, project = _files(outside), _files(tmp_path)
    status, answer = call("POST", f"/api/{route}", body=body)
    assert _files(outside) == before
    assert _files(tmp_path) == project
    assert (status, json.loads(answer)) == (400, OUTSIDE)
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "inside"


@pytest.mark.only_on("windows", reason="link targets that only Windows has")
@pytest.mark.parametrize(
    "body",
    [
        {"action": "delete", "path": "rel"},
        {"action": "duplicate", "path": "rel", "newPath": "copied"},
    ],
)
def test_directory_outside_is_safe_behind_a_link_kept_verbatim(
    call, tmp_path: Path, outside: Path, body: dict[str, Any]
) -> None:
    _link_directory(tmp_path / "J", outside)
    # Created before its target, so that Windows makes it a link to a file.
    _symlink(tmp_path / "rel", ".\\J::$INDEX_ALLOCATION\\dir")
    (outside / "dir").mkdir()
    (outside / "dir" / "deep.txt").write_text("SECRET", encoding="utf-8")
    before = _files(outside)
    status, answer = call("POST", "/api/file-action", body=body)
    assert _files(outside) == before
    assert not (tmp_path / "copied").exists()
    assert (status, json.loads(answer)) == (400, OUTSIDE)


UNSAFE_TREE = {
    "ok": False,
    "error": "directory contains a name that Studio cannot handle safely",
}


@pytest.fixture
def make_verbatim() -> Iterator[Callable[[Path], None]]:
    """Return a function that creates a directory with exactly the given name.

    On Windows the prefix makes the system take every name as written. The
    directories are removed the same way when the test ends.
    """
    prefix = "\\\\?\\" if os.name == "nt" else ""
    created: list[str] = []

    def make(path: Path) -> None:
        """Create the directory with one file in it."""
        verbatim = f"{prefix}{path.parent.resolve()}{os.sep}{path.name}"
        os.mkdir(verbatim)
        created.append(verbatim)
        with open(f"{verbatim}{os.sep}own.txt", "w", encoding="utf-8") as file:
            file.write("own")

    try:
        yield make
    finally:
        for verbatim in created:
            shutil.rmtree(verbatim, ignore_errors=True)
            assert not os.path.lexists(verbatim)


def _verbatim_names(directory: Path) -> list[str]:
    """Return the names in a directory; on Windows, also those of odd entries."""
    return sorted(os.listdir(directory))


@pytest.mark.only_on("windows", reason="names are read as written elsewhere")
@pytest.mark.parametrize("kind", ["junction", "symbolic link"])
@pytest.mark.parametrize("odd", ["J.", "J ", "J.."])
def test_delete_keeps_files_outside_beside_an_odd_name(
    call, make_verbatim, tmp_path: Path, outside: Path, odd: str, kind: str
) -> None:
    (outside / "dir").mkdir()
    (outside / "dir" / "deep.txt").write_text("SECRET", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.txt").write_text("b", encoding="utf-8")
    if kind == "junction":
        _link_directory(tmp_path / "sub" / "J", outside)
    else:
        _symlink(tmp_path / "sub" / "J", str(outside), directory=True)
    make_verbatim(tmp_path / "sub" / odd)
    before = _files(outside)
    action = {"action": "delete", "path": "sub"}
    status, answer = call("POST", "/api/file-action", body=action)
    assert _files(outside) == before
    assert _verbatim_names(tmp_path / "sub") == sorted(["J", odd, "b.txt"])
    assert (status, json.loads(answer)) == (400, UNSAFE_TREE)


@pytest.mark.only_on("windows", reason="names are read as written elsewhere")
@pytest.mark.parametrize("place", ["sub", "sub/deep"])
@pytest.mark.parametrize("action", ["delete", "duplicate"])
def test_tree_with_an_odd_name_is_neither_deleted_nor_copied(
    call, make_verbatim, tmp_path: Path, place: str, action: str
) -> None:
    (tmp_path / place / "K").mkdir(parents=True)
    (tmp_path / place / "K" / "k.txt").write_text("k", encoding="utf-8")
    make_verbatim(tmp_path / place / "K.")
    body = {"action": action, "path": "sub", "newPath": "copy"}
    status, answer = call("POST", "/api/file-action", body=body)
    assert _verbatim_names(tmp_path / place) == ["K", "K."]
    assert (tmp_path / place / "K" / "k.txt").read_text(encoding="utf-8") == "k"
    assert _verbatim_names(tmp_path) == ["sub"]
    assert (status, json.loads(answer)) == (400, UNSAFE_TREE)


@pytest.mark.only_on("windows", reason="names are read as written elsewhere")
def test_copy_never_reaches_names_behind_an_inner_link(
    call, make_verbatim, tmp_path: Path
) -> None:
    (tmp_path / "real").mkdir()
    make_verbatim(tmp_path / "real" / "K.")
    (tmp_path / "sub").mkdir()
    _link_directory(tmp_path / "sub" / "in", tmp_path / "real")
    body = {"action": "duplicate", "path": "sub", "newPath": "copy"}
    status, answer = call("POST", "/api/file-action", body=body)
    # The link itself ends the copy, so no name behind it is ever used.
    assert (status, json.loads(answer)) == (400, LINK_IN_COPY)
    assert _verbatim_names(tmp_path) == ["real", "sub"]
    # A delete removes the link only, so what is behind it does not matter.
    body = {"action": "delete", "path": "sub"}
    assert call("POST", "/api/file-action", body=body)[0] == 200
    assert _verbatim_names(tmp_path / "real") == ["K."]


@pytest.mark.only_on("linux", "macos", reason="Windows drops the dot from such a name")
def test_odd_name_is_deleted_where_names_are_read_as_written(
    call, make_verbatim, tmp_path: Path
) -> None:
    (tmp_path / "sub").mkdir()
    make_verbatim(tmp_path / "sub" / "K.")
    body = {"action": "delete", "path": "sub"}
    assert call("POST", "/api/file-action", body=body)[0] == 200
    assert not (tmp_path / "sub").exists()


def test_ordinary_tree_with_links_is_deleted(
    call, tmp_path: Path, outside: Path
) -> None:
    (tmp_path / "sub" / "deep" / "deeper").mkdir(parents=True)
    (tmp_path / "sub" / "deep" / "deeper" / "x.txt").write_text("x", encoding="utf-8")
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "b.txt").write_text("b", encoding="utf-8")
    _link_directory(tmp_path / "sub" / "deep" / "in", tmp_path / "lib")
    _link_directory(tmp_path / "sub" / "out", outside)
    before = _files(outside)
    body = {"action": "delete", "path": "sub"}
    assert call("POST", "/api/file-action", body=body)[0] == 200
    assert _files(outside) == before
    assert _files(tmp_path) == {
        "a.txt": b"inside",
        "lib": None,
        os.path.join("lib", "b.txt"): b"b",
    }


@pytest.mark.parametrize(
    ("action", "expected"),
    # A delete cannot leave such a link to `shutil`; a copy refuses every link.
    [("delete", UNSAFE_TREE), ("duplicate", LINK_IN_COPY)],
)
def test_tree_with_a_link_of_another_kind_is_refused(
    monkeypatch, tmp_path: Path, action: str, expected: dict[str, Any]
) -> None:
    root = tmp_path.resolve()
    (root / "sub" / "x").mkdir(parents=True)
    real_lstat = Path.lstat

    def lstat(self: Path) -> Any:
        """Report a redirecting tag that is neither of the usual links."""
        info = real_lstat(self)
        if self == root / "sub" / "x":
            return _entry_info(0x20001234, mode=info.st_mode)
        return info

    monkeypatch.setattr(Path, "lstat", lstat)
    body = {"action": action, "path": "sub", "newPath": "copy"}
    assert idle.file_action(str(root), body) == expected
    assert (root / "sub" / "x").is_dir() and not (root / "copy").exists()


@pytest.mark.only_on(
    "linux", "windows", reason="the usual file system of macOS ignores case"
)
def test_copy_tells_apart_names_that_differ_in_case_only(
    call, tmp_path: Path, outside: Path
) -> None:
    (tmp_path / "sub").mkdir()
    if os.name == "nt":
        command = ["fsutil", "file", "setCaseSensitiveInfo", str(tmp_path / "sub")]
        if subprocess.run([*command, "enable"], capture_output=True).returncode:
            pytest.skip("this system does not allow case-sensitive directories")
    try:
        for name in ["d", "D"]:
            (tmp_path / "sub" / name).mkdir()
    except FileExistsError:
        pytest.skip("this file system ignores the case of names")
    # Whichever of the two is walked first, the link must be found.
    for name in ["d", "D"]:
        _link_directory(tmp_path / "sub" / name / "out", outside)
        body = {"action": "duplicate", "path": "sub", "newPath": "copy"}
        status, answer = call("POST", "/api/file-action", body=body)
        assert (status, json.loads(answer)) == (400, LINK_IN_COPY)
        assert not (tmp_path / "copy").exists()
        os.unlink(tmp_path / "sub" / name / "out")


def _refused_copy(
    call, project: Path, body: dict[str, Any], expected: dict[str, Any]
) -> None:
    """Send a duplicate; check the refusal and that the project is as before."""
    before = _files(project)
    status, answer = call("POST", "/api/file-action", body=body)
    assert (status, json.loads(answer)) == (400, expected)
    assert _files(project) == before


@pytest.mark.parametrize("new_path", ["copy", None])
def test_link_that_leads_elsewhere_from_another_path_is_not_copied(
    call, tmp_path: Path, outside: Path, new_path: str | None
) -> None:
    """A link behind another link is never copied, under either name."""
    project = tmp_path.resolve()
    (project / "lib" / "x" / "y").mkdir(parents=True)
    (project / "sub").mkdir()
    (project / "sub" / "b.txt").write_text("b", encoding="utf-8")
    _link_directory(project / "sub" / "j", project / "lib" / "x" / "y")
    # A relative link: seen from the directory it is in, it stays in the
    # project; seen from `sub/j`, it leads to the file next to the project.
    (project / outside.name).mkdir()
    (project / outside.name / "keep.txt").write_text("inner", encoding="utf-8")
    target = os.path.relpath(outside / "keep.txt", project / "sub" / "j")
    _symlink(project / "lib" / "x" / "y" / "l", target)
    assert (project / "lib" / "x" / "y" / "l").read_text(encoding="utf-8") == "inner"
    before = _files(outside)
    body = {"action": "duplicate", "path": "sub", "newPath": new_path}
    _refused_copy(call, project, body, LINK_IN_COPY)
    status, answer = call("GET", "/api/search?q=SECRET")
    assert (status, json.loads(answer)["results"]) == (200, [])
    assert _files(outside) == before


@pytest.mark.parametrize(
    "leads_to",
    ["a directory of the project", "outside", "its own parent", "the project"],
)
def test_directory_with_an_inner_directory_link_is_not_copied(
    call, tmp_path: Path, outside: Path, leads_to: str
) -> None:
    """A link to a directory refuses the copy, wherever it leads."""
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "b.txt").write_text("b", encoding="utf-8")
    (tmp_path / "sub" / "deep").mkdir(parents=True)
    (tmp_path / "sub" / "own.txt").write_text("own", encoding="utf-8")
    target = {
        "a directory of the project": tmp_path / "lib",
        "outside": outside,
        "its own parent": tmp_path / "sub" / "deep",
        "the project": tmp_path,
    }[leads_to]
    # A junction on Windows, so this needs no special right.
    _link_directory(tmp_path / "sub" / "deep" / "in", target)
    before = _files(outside)
    body = {"action": "duplicate", "path": "sub", "newPath": "copy"}
    _refused_copy(call, tmp_path, body, LINK_IN_COPY)
    assert _files(outside) == before


@pytest.mark.parametrize("kind", ["directory", "file", "missing"])
def test_directory_with_an_inner_symbolic_link_is_not_copied(
    call, tmp_path: Path, kind: str
) -> None:
    """A symbolic link refuses the copy, also one that leads nowhere."""
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "b.txt").write_text("b", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "own.txt").write_text("own", encoding="utf-8")
    # All three targets are in the project: where a link leads does not count.
    target = {
        "directory": os.path.join("..", "lib"),
        "file": os.path.join("..", "lib", "b.txt"),
        "missing": os.path.join("..", "lib", "gone.txt"),
    }[kind]
    _symlink(tmp_path / "sub" / "l", target, directory=kind == "directory")
    body = {"action": "duplicate", "path": "sub", "newPath": "copy"}
    _refused_copy(call, tmp_path, body, LINK_IN_COPY)


@pytest.mark.parametrize(
    "new_path",
    ["sub/new", "sub/new/copy", "sub/d/copy", "k/copy"]
    # Windows ignores the case of a name, so this is the same place.
    + (["SUB/D/copy"] if os.name == "nt" else []),
)
def test_directory_is_not_copied_into_itself(
    call, tmp_path: Path, new_path: str
) -> None:
    """A destination below the source is refused, and no parent is created."""
    (tmp_path / "sub" / "d").mkdir(parents=True)
    (tmp_path / "sub" / "b.txt").write_text("b", encoding="utf-8")
    # Another way to name a place below `sub`; the link is not part of `sub`.
    _link_directory(tmp_path / "k", tmp_path / "sub" / "d")
    body = {"action": "duplicate", "path": "sub", "newPath": new_path}
    _refused_copy(call, tmp_path, body, COPY_INTO_ITSELF)


def test_directory_is_not_copied_onto_itself(call, tmp_path: Path) -> None:
    """The source as its own destination is refused as an existing target."""
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.txt").write_text("b", encoding="utf-8")
    body = {"action": "duplicate", "path": "sub", "newPath": "sub"}
    expected = {"ok": False, "error": "target already exists"}
    _refused_copy(call, tmp_path, body, expected)


def test_tree_with_links_of_both_kinds_is_deleted(
    call, tmp_path: Path, outside: Path
) -> None:
    """A delete still removes a tree with links, and only the links."""
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "b.txt").write_text("b", encoding="utf-8")
    (tmp_path / "sub" / "deep").mkdir(parents=True)
    (tmp_path / "sub" / "deep" / "x.txt").write_text("x", encoding="utf-8")
    _link_directory(tmp_path / "sub" / "deep" / "in", tmp_path / "lib")
    _link_directory(tmp_path / "sub" / "out", outside)
    _symlink(tmp_path / "sub" / "deep" / "dir", str(tmp_path / "lib"), directory=True)
    _symlink(tmp_path / "sub" / "file", os.path.join("..", "lib", "b.txt"))
    before = _files(outside)
    body = {"action": "delete", "path": "sub"}
    status, answer = call("POST", "/api/file-action", body=body)
    assert (status, json.loads(answer)) == (200, {"ok": True, "path": "sub"})
    # The links are gone with the directory; what they led to is untouched.
    assert _files(outside) == before
    assert _files(tmp_path) == {
        "a.txt": b"inside",
        "lib": None,
        os.path.join("lib", "b.txt"): b"b",
    }


# Waits of the tests that hold one request while they send another. None is
# longer than a few seconds, so a failure ends a test instead of hanging it.
_SHORT_WAIT = 0.5  # a request without an answer after this is waiting
_ANSWER_WAIT = 5.0  # a request that nothing holds back answers within this
_HOLD_LIMIT = 10.0  # a held operation goes on by itself after this


@pytest.fixture
def later() -> Iterator[Callable[..., futures.Future]]:
    """Return a function that makes a call from another thread.

    `later(function, *args, **options)` returns at once, with a future for the
    result. The threads have ended when the test is over.
    """
    with futures.ThreadPoolExecutor(max_workers=16) as pool:
        yield pool.submit


def _answered(request: futures.Future, seconds: float) -> bool:
    """Tell whether a request sent with `later` has its answer in time."""
    return bool(futures.wait([request], timeout=seconds).done)


@contextmanager
def _held(
    name: str, work: Callable[..., Any] | None = None, *, once: bool = False
) -> Iterator[tuple[threading.Event, threading.Event]]:
    """Make Studio wait in the middle of an operation.

    `name` is a function of `cobra4.idle`, or a function of `shutil` that it
    calls: `rmtree` for the delete of a directory and `copytree` for its
    duplicate, both called after the path and the tree were checked. Yields
    two events. The first is set when Studio calls the function, which then
    waits for the second before it does the real work, or `work` if given.
    With `once`, only the first call waits. Leaving the block sets the second
    in every case, so that no request stays held, and gives Studio its own
    function back.
    """
    in_shutil = hasattr(shutil, name)
    real = getattr(shutil if in_shutil else idle, name)
    started, release = threading.Event(), threading.Event()

    def stand_in(*args: Any, **options: Any) -> Any:
        """Tell that the operation has begun, wait, then do the work."""
        if not (once and started.is_set()):
            started.set()
            release.wait(_HOLD_LIMIT)
        return (work or real)(*args, **options)

    # Only names inside `cobra4.idle` are replaced. For a function of `shutil`
    # that is the name of the module, bound to a copy in which the one function
    # is replaced: the real module stays as it is for everything else.
    attribute = "shutil" if in_shutil else name
    value: Any = stand_in
    if in_shutil:
        value = SimpleNamespace(**{**vars(shutil), name: stand_in})
    original = getattr(idle, attribute)
    setattr(idle, attribute, value)
    try:
        yield started, release
    finally:
        release.set()
        setattr(idle, attribute, original)


def _project_with_a_tree(project: Path) -> None:
    """Fill a project for the tests that hold one request and send another."""
    (project / "big" / "zz").mkdir(parents=True)
    (project / "big" / "zz" / "x.txt").write_text("needle x", encoding="utf-8")
    (project / "a.txt").write_text("needle a", encoding="utf-8")
    (project / "r.txt").write_text("r", encoding="utf-8")


# The requests that are held, as (function to wait in, method, route, body),
# and the requests sent meanwhile, as (method, route, body). Each of the
# latter succeeds whatever the others did before it.
_DELETE_BIG = {"action": "delete", "path": "big"}
_HELD_REQUESTS: dict[str, tuple[str, str, str, dict[str, Any] | None]] = {
    "delete": ("rmtree", "POST", "/api/file-action", _DELETE_BIG),
    "duplicate": (
        "copytree",
        "POST",
        "/api/file-action",
        {"action": "duplicate", "path": "big", "newPath": "c"},
    ),
    "tree": ("project_tree", "GET", "/api/tree", None),
    "search": ("search_project", "GET", "/api/search?q=needle", None),
}
_FILE_REQUESTS: dict[str, tuple[str, str, dict[str, Any] | None]] = {
    "rename": (
        "POST",
        "/api/file-action",
        {"action": "rename", "path": "r.txt", "newPath": "s.txt"},
    ),
    "save": ("POST", "/api/save", {"path": "new.txt", "source": "x"}),
    "open": ("GET", "/api/file?path=a.txt", None),
    "tree": ("GET", "/api/tree", None),
    "search": ("GET", "/api/search?q=needle", None),
    "snippets": ("GET", "/api/snippets", None),
    "save snippets": ("POST", "/api/snippets", {"snippets": []}),
}


@pytest.mark.parametrize(
    ("held", "waiting"),
    [
        ("delete", "rename"),
        ("duplicate", "rename"),
        ("duplicate", "save"),
        ("delete", "open"),
        ("delete", "tree"),
        ("delete", "search"),
        ("duplicate", "snippets"),
        ("delete", "save snippets"),
        ("tree", "save"),
        ("search", "save"),
    ],
)
def test_file_request_waits_until_the_one_before_it_has_finished(
    call, later, tmp_path: Path, held: str, waiting: str
) -> None:
    """Requests that work on project files are handled one at a time."""
    _project_with_a_tree(tmp_path)
    function, method, route, body = _HELD_REQUESTS[held]
    with _held(function) as (started, release):
        first = later(call, method, route, body=body)
        assert started.wait(_HOLD_LIMIT)
        method, route, body = _FILE_REQUESTS[waiting]
        second = later(call, method, route, body=body)
        # However long this waits, the answer comes only after the release.
        assert not _answered(second, _SHORT_WAIT)
        release.set()
        assert first.result(_ANSWER_WAIT)[0] == 200
        assert second.result(_ANSWER_WAIT)[0] == 200


def test_requests_that_open_no_project_file_do_not_wait(
    monkeypatch, call, later, tmp_path: Path
) -> None:
    """The editor, a program and a refused request are not held back."""
    _project_with_a_tree(tmp_path)
    # No program is started: only the way through the handler is checked.
    ran = {"ok": True, "returncode": 0, "stdout": "", "stderr": ""}
    monkeypatch.setattr(idle, "run_source", lambda *args, **options: ran)
    monkeypatch.setattr(idle, "run_terminal_command", lambda *args, **options: ran)
    source = {"source": "x = 1\n", "path": "a.c4", "line": 0, "column": 1}
    requests: list[tuple[int, str, str, dict[str, Any]]] = [
        (200, "POST", f"/api/{route}", {"body": {**source, "command": "x"}})
        for route in ["compile", "format", "complete", "hover", "signature"]
        + ["run", "terminal"]
    ]
    requests += [
        (200, "GET", "/api/sample", {}),
        (200, "GET", f"/?token={TOKEN}", {"token": False}),
        # Refused at the gate, before any route is reached.
        (403, "GET", "/api/tree", {"token": False}),
        (403, "POST", "/api/file-action", {"token": False, "body": _DELETE_BIG}),
    ]
    with _held("rmtree") as (started, release):
        first = later(call, "POST", "/api/file-action", body=_DELETE_BIG)
        assert started.wait(_HOLD_LIMIT)
        sent = [
            (status, route, later(call, method, route, **options))
            for status, method, route, options in requests
        ]
        for status, route, request in sent:
            assert _answered(request, _ANSWER_WAIT), route
            assert request.result()[0] == status, route
        # All of them were answered while the delete was still at work.
        assert not first.done()
        release.set()
        assert first.result(_ANSWER_WAIT)[0] == 200


@pytest.mark.parametrize(
    ("route", "function"),
    [("run", "run_source"), ("terminal", "run_terminal_command")],
)
def test_program_that_runs_does_not_hold_back_a_save(
    call, later, tmp_path: Path, route: str, function: str
) -> None:
    """A long program must not stop the editor from saving."""
    ran = {"ok": True, "returncode": 0, "stdout": "", "stderr": ""}
    # The stand-in waits where the program would run; none is started.
    with _held(function, lambda *args, **options: ran) as (started, release):
        body = {"source": "x = 1\n", "command": "x"}
        running = later(call, "POST", f"/api/{route}", body=body)
        assert started.wait(_HOLD_LIMIT)
        save = {"path": "a.txt", "source": "saved"}
        saving = later(call, "POST", "/api/save", body=save)
        assert _answered(saving, _ANSWER_WAIT) and saving.result()[0] == 200
        assert not running.done()
        release.set()
        assert running.result(_ANSWER_WAIT)[0] == 200
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "saved"


@pytest.mark.parametrize("kind", sorted(_FILE_REQUESTS))
def test_answer_on_its_way_does_not_hold_back_the_next_request(
    monkeypatch, call, later, tmp_path: Path, kind: str
) -> None:
    """An answer is sent after its request has finished with the files."""
    _project_with_a_tree(tmp_path)
    method, route, body = _FILE_REQUESTS[kind]
    started, release = threading.Event(), threading.Event()
    real = _IdleHandler._send_json

    def send_slowly(handler: _IdleHandler, payload: Any, *, status: int = 200) -> None:
        """Send as the server does, but the first answer only when told."""
        first = handler.command == method and handler.path == route
        if first and not started.is_set():
            started.set()
            release.wait(_HOLD_LIMIT)
        real(handler, payload, status=status)

    monkeypatch.setattr(_IdleHandler, "_send_json", send_slowly)
    try:
        # The work on the files is done; the answer stands for one that a
        # client takes in slowly.
        slow = later(call, method, route, body=body)
        assert started.wait(_HOLD_LIMIT)
        save = {"path": "other.txt", "source": "saved"}
        saving = later(call, "POST", "/api/save", body=save)
        assert _answered(saving, _ANSWER_WAIT) and saving.result()[0] == 200
        assert not slow.done()
        release.set()
        assert slow.result(_ANSWER_WAIT)[0] == 200
    finally:
        release.set()
    assert (tmp_path / "other.txt").read_text(encoding="utf-8") == "saved"


@pytest.mark.parametrize("kind", ["refused path", "missing source", "failure"])
def test_file_action_that_fails_does_not_hold_back_the_next_request(
    call, later, tmp_path: Path, outside: Path, kind: str
) -> None:
    """An operation that ends in an error leaves the next request free."""
    _project_with_a_tree(tmp_path)
    before = _files(outside)
    if kind == "failure":

        def fail(*args: Any, **options: Any) -> None:
            """Stand in for an operation that ends in an unexpected error."""
            raise RuntimeError("stopped by the test")

        with _held("rmtree", fail) as (_, release):
            release.set()
            # The server has no answer for it and closes the connection.
            with pytest.raises((http.client.HTTPException, OSError)):
                call("POST", "/api/file-action", body=_DELETE_BIG)
    else:
        body = {
            "refused path": {"action": "delete", "path": str(outside / "keep.txt")},
            "missing source": {"action": "rename", "path": "no", "newPath": "b"},
        }[kind]
        assert call("POST", "/api/file-action", body=body)[0] == 400
    for method, route, body in _FILE_REQUESTS.values():
        request = later(call, method, route, body=body)
        assert _answered(request, _ANSWER_WAIT), route
        assert request.result()[0] == 200, route
    assert _files(outside) == before


def test_servers_in_one_process_do_not_wait_for_each_other(
    call, later, tmp_path: Path, tmp_path_factory
) -> None:
    """Each server handles its own requests one at a time, not those of all."""
    _project_with_a_tree(tmp_path)
    other = tmp_path_factory.mktemp("other")
    _project_with_a_tree(other)
    server, thread = _start(other, token=TOKEN)
    try:
        host = f"127.0.0.1:{server.server_address[1]}"
        with _held("rmtree") as (started, release):
            first = later(call, "POST", "/api/file-action", body=_DELETE_BIG)
            assert started.wait(_HOLD_LIMIT)
            # The same requests that wait on the first server are answered
            # by the second while the first is still at work.
            for method, route, body in _FILE_REQUESTS.values():
                request = later(_request, host, method, route, body=body)
                assert _answered(request, _ANSWER_WAIT), route
                assert request.result()[0] == 200, route
            assert not first.done()
            release.set()
            assert first.result(_ANSWER_WAIT)[0] == 200
    finally:
        _stop(server, thread)


@pytest.mark.parametrize("action", ["delete", "duplicate"])
def test_renames_sent_during_a_tree_operation_wait_for_its_end(
    call, later, tmp_path: Path, outside: Path, action: str
) -> None:
    """What a walk has checked is still there when the operation uses it."""
    (tmp_path / "big" / "zz" / "J").mkdir(parents=True)
    (tmp_path / "big" / "zz" / "J" / "own.txt").write_text("own", encoding="utf-8")
    (tmp_path / "holder").mkdir()
    _link_directory(tmp_path / "holder" / "J", outside)
    before = _files(outside)

    def rename_both() -> list[int]:
        """Rename a directory of the tree, then another one to its name."""
        renames = [("big/zz", "old"), ("holder", "big/zz")]
        return [
            call(
                "POST",
                "/api/file-action",
                body={"action": "rename", "path": source, "newPath": target},
            )[0]
            for source, target in renames
        ]

    with _held("rmtree" if action == "delete" else "copytree") as (started, release):
        body = {"action": action, "path": "big", "newPath": "c"}
        first = later(call, "POST", "/api/file-action", body=body)
        # The tree has been walked; its removal or its copy has not begun.
        assert started.wait(_HOLD_LIMIT)
        second = later(rename_both)
        assert not _answered(second, _SHORT_WAIT)
        release.set()
        assert first.result(_ANSWER_WAIT)[0] == 200
        # The renames find the project as the operation left it: after the
        # delete there is no `big/zz` to move away.
        expected = [400, 200] if action == "delete" else [200, 200]
        assert second.result(_ANSWER_WAIT) == expected
    assert _files(outside) == before
    if action == "duplicate":
        # The copy is the tree as it was checked, with nothing from outside.
        assert _files(tmp_path / "c") == {
            "zz": None,
            os.path.join("zz", "J"): None,
            os.path.join("zz", "J", "own.txt"): b"own",
        }


@pytest.fixture
def decided(monkeypatch) -> list[str]:
    """Record the paths of requests in the order in which Studio decides them.

    One function of `cobra4.idle` decides on every path of a request. For the
    test it notes the path as the request gave it, then decides as before.
    """
    real = idle._resolve_user_path
    paths: list[str] = []

    def deciding(path: Any, *args: Any, **options: Any) -> Path:
        """Note the path, then decide on it as Studio does."""
        paths.append(str(path))
        return real(path, *args, **options)

    monkeypatch.setattr(idle, "_resolve_user_path", deciding)
    return paths


@pytest.fixture
def accepted(monkeypatch, call, later) -> Callable[..., futures.Future]:
    """Return a function that sends a request and waits until Studio has it.

    `accepted(method, path, **options)` sends from another thread, as `later`
    does, and returns when the request has passed the checks that every
    request passes, so that its route is handled next. A request that has no
    answer after that is at work on its route or waits for its turn.
    """
    real = _IdleHandler._gate
    passed = threading.Semaphore(0)

    def gate(handler: _IdleHandler) -> bool:
        """Check the request as the server does; count it when it passes."""
        allowed = real(handler)
        if allowed:
            passed.release()
        return allowed

    monkeypatch.setattr(_IdleHandler, "_gate", gate)

    def send(method: str, path: str, **options: Any) -> futures.Future:
        """Send one request; return when the server handles its route."""
        request = later(call, method, path, **options)
        assert passed.acquire(timeout=_ANSWER_WAIT)
        return request

    return send


@pytest.mark.parametrize("kind", ["save", "open", "rename"])
def test_path_of_a_waiting_request_is_decided_when_its_turn_comes(
    decided: list[str], accepted, tmp_path: Path, kind: str
) -> None:
    """A request decides on its path only when no other works on the files."""
    _project_with_a_tree(tmp_path)
    method, route, body = _FILE_REQUESTS[kind]
    # The paths that the request names, in the order in which it decides.
    paths = {"save": ["new.txt"], "open": ["a.txt"], "rename": ["r.txt", "s.txt"]}
    with _held("rmtree") as (started, release):
        first = accepted("POST", "/api/file-action", body=_DELETE_BIG)
        assert started.wait(_HOLD_LIMIT)
        second = accepted(method, route, body=body)
        assert not _answered(second, _SHORT_WAIT)
        # Only the path of the delete has been decided while it is at work.
        assert decided == ["big"]
        release.set()
        assert first.result(_ANSWER_WAIT)[0] == 200
        assert second.result(_ANSWER_WAIT)[0] == 200
    assert decided == ["big", *paths[kind]]


@pytest.mark.parametrize("kind", ["save", "open"])
def test_waiting_request_is_refused_a_path_that_has_become_a_link_outside(
    accepted, tmp_path: Path, outside: Path, kind: str
) -> None:
    """A path is checked against the project as it is when its request acts."""
    (tmp_path / "d" / "J").mkdir(parents=True)
    (tmp_path / "d" / "J" / "keep.txt").write_text("own", encoding="utf-8")
    (tmp_path / "holder").mkdir()
    _link_directory(tmp_path / "holder" / "J", outside)
    before = _files(outside)

    def rename(source: str, target: str) -> futures.Future:
        """Send the rename of a directory of the project."""
        body = {"action": "rename", "path": source, "newPath": target}
        return accepted("POST", "/api/file-action", body=body)

    assert rename("d", "old").result(_ANSWER_WAIT)[0] == 200
    # The next rename has its turn and stops before it decides on its path,
    # so the request sent after it is the only one that waits.
    with _held("_resolve_user_path", once=True) as (started, release):
        second = rename("holder", "d")
        assert started.wait(_HOLD_LIMIT)
        if kind == "save":
            body = {"path": "d/J/keep.txt", "source": "changed"}
            last = accepted("POST", "/api/save", body=body)
        else:
            last = accepted("GET", "/api/file?path=d/J/keep.txt")
        assert not _answered(last, _SHORT_WAIT)
        release.set()
        assert second.result(_ANSWER_WAIT)[0] == 200
        status, answer = last.result(_ANSWER_WAIT)
    # Its turn came when `d/J` led out of the project.
    assert _files(outside) == before
    assert (status, json.loads(answer)) == (400, OUTSIDE)


def _tree_nodes(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Yield an entry of the file tree and everything listed below it."""
    yield node
    for child in node.get("children", []):
        yield from _tree_nodes(child)


@pytest.fixture
def loops(tmp_path: Path) -> Iterator[Callable[[list[str]], None]]:
    """Return a function that fills a project with links to its own root.

    The links are removed at the end. A walk that still follows them then
    finds nothing more, so it cannot outlive a test that failed.
    """
    made: list[Path] = []

    def make(names: list[str]) -> None:
        """Create two files and a link to the project for each name."""
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "main.c4").write_text("needle", encoding="utf-8")
        (tmp_path / "a.txt").write_text("needle", encoding="utf-8")
        for name in names:
            _link_directory(tmp_path / name, tmp_path)
            made.append(tmp_path / name)

    try:
        yield make
    finally:
        for link in made:
            # A junction is removed like a directory, a symbolic link is not.
            link.rmdir() if os.name == "nt" else link.unlink()


_LOOPS = pytest.mark.parametrize(
    "links", [["loop"], ["again", "loop"], ["loop", "src/up"]], ids="+".join
)


@_LOOPS
def test_search_ends_in_a_project_that_links_to_itself(
    call, later, loops, links: list[str]
) -> None:
    """Each file is found once, and the next file request is answered."""
    loops(links)
    search = later(call, "GET", "/api/search?q=needle")
    assert _answered(search, _ANSWER_WAIT)
    status, answer = search.result()
    found = [item["path"] for item in json.loads(answer)["results"]]
    assert (status, found) == (200, ["a.txt", "src/main.c4"])
    body = {"path": "a.txt", "source": "saved"}
    save = later(call, "POST", "/api/save", body=body)
    assert _answered(save, _ANSWER_WAIT) and save.result()[0] == 200


@_LOOPS
def test_tree_ends_in_a_project_that_links_to_itself(
    call, later, loops, links: list[str]
) -> None:
    """Each file is listed once; the links are listed and not expanded."""
    loops(links)
    request = later(call, "GET", "/api/tree")
    assert _answered(request, _ANSWER_WAIT)
    status, answer = request.result()
    nodes = list(_tree_nodes(json.loads(answer)["tree"]))
    files = sorted(node["path"] for node in nodes if node["kind"] == "file")
    assert (status, files) == (200, ["a.txt", "src/main.c4"])
    directories = {n["path"]: n["children"] for n in nodes if n["kind"] == "dir"}
    assert set(directories) == {".", "src", *links}
    assert all(directories[link] == [] for link in links)


def test_directory_reached_only_through_links_is_shown_once(
    call, tmp_path: Path
) -> None:
    """A link still opens a directory that the walk does not enter by itself."""
    hidden = tmp_path / "node_modules" / "lib"
    hidden.mkdir(parents=True)
    (hidden / "x.txt").write_text("needle", encoding="utf-8")
    (tmp_path / "dir").mkdir()
    for name in ["dir/one", "two", "z"]:
        _link_directory(tmp_path / name, hidden)
    tree = json.loads(call("GET", "/api/tree")[1])["tree"]
    listed = [node["path"] for node in _tree_nodes(tree)]
    assert listed == [".", "dir", "dir/one", "dir/one/x.txt", "two", "z"]
    # The search names the file as the tree does.
    found = json.loads(call("GET", "/api/search?q=needle")[1])["results"]
    assert [item["path"] for item in found] == ["dir/one/x.txt"]

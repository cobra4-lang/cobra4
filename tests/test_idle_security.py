"""Tests for the gate that every Cobra4 Studio request must pass.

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
import socket
import stat
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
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
    for command in ["idle", "studio"]:
        assert cli.main([command, "--allow-remote"]) == 0
        assert cli.main([command]) == 0
    assert idle.main(["--allow-remote"]) == 0
    assert seen == [True, False, True, False, True]

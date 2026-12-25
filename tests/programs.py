"""Start cobra4 programs the way a user does, for the tests that run whole files.

The command line runs in a separate process with the interpreter of the tests,
so the same tests work for the source tree and for an installed package.
Nothing here reaches another machine: servers listen on the loopback address,
and a program that asks for any other address is sent to a proxy that is not
there.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

LOOPBACK = "127.0.0.1"

# How long a daemon runs, in seconds. The requests are sent as soon as it says
# that it has started and need a fraction of this.
DAEMON_SECONDS = 5

# A limit that only matters when a program is broken.
PATIENCE = 60

# The port of a `serve HANDLER on :PORT` statement at the start of a line.
_SERVED_PORT = re.compile(r"^(serve \w+ on :)\d+$", re.MULTILINE)


@dataclass(frozen=True)
class Request:
    """One HTTP request to a daemon, and what the answer must hold."""

    method: str
    path: str
    status: int
    # Names and values that the JSON object of the answer must contain.
    answer: dict[str, object] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)
    # Sent as JSON when given.
    body: object = None
    # The daemon does not send the status of a handler that returns a pair
    # `(status, body)`: the client gets 200. ``status`` stays what the program
    # asks for. The test asserts the 200, so it fails once the daemon is right,
    # and this mark must go.
    status_lost: bool = False


@dataclass(frozen=True)
class Ended:
    """A program that has ended: its exit status and everything it wrote."""

    status: int
    output: str


def clean_environment() -> dict[str, str]:
    """Return the caller's environment, without what would change a program.

    A setting for cobra4, such as a database, belongs to the developer's own
    programs. Requests to another machine go to a proxy that is not there.
    """
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("COBRA4_")}
    # Port 1 of this machine: a connection to it is refused.
    nowhere = f"http://{LOOPBACK}:1"
    proxies = dict.fromkeys(("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"), nowhere)
    for name, value in {**proxies, "NO_PROXY": LOOPBACK}.items():
        env[name] = value
        if os.name != "nt":
            # Windows ignores the case: there, both would be one variable.
            env[name.lower()] = value
    return env


def _environment(extra: dict[str, str]) -> dict[str, str]:
    """Return a clean environment with the settings of ``extra``."""
    return {**clean_environment(), "COBRA4_HTTP_BIND": LOOPBACK, **extra}


def _python(arguments: tuple[str, ...], cwd: Path, env: dict[str, str]) -> Ended:
    """Run this interpreter with ``arguments`` until it ends."""
    done = subprocess.run(
        [sys.executable, *arguments],
        cwd=cwd,
        env=_environment(env),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        timeout=PATIENCE,
    )
    return Ended(done.returncode, done.stdout)


def c4(*arguments: str, cwd: Path, env: dict[str, str] | None = None) -> Ended:
    """Run ``c4`` with ``arguments`` in the directory ``cwd`` until it ends."""
    return _python(("-m", "cobra4.cli", *arguments), cwd, env or {})


def python_file(name: str, cwd: Path) -> Ended:
    """Run a Python file of the directory ``cwd`` until it ends."""
    return _python((name,), cwd, {})


def use_free_port(program: Path) -> int:
    """Let the one ``serve`` statement of ``program`` use a free port; return it.

    The files name a fixed port, which another program may hold.
    """
    with socket.socket() as probe:
        probe.bind((LOOPBACK, 0))
        port = probe.getsockname()[1]
    source = program.read_text(encoding="utf-8")
    source, replaced = _SERVED_PORT.subn(rf"\g<1>{port}", source)
    assert replaced == 1, f"{program.name}: {replaced} serve statements, not one"
    program.write_text(source, encoding="utf-8")
    return port


def c4_serve(
    program: str,
    port: int,
    requests: tuple[Request, ...],
    *,
    cwd: Path,
    log: Path,
    env: dict[str, str] | None = None,
) -> Ended:
    """Run ``program`` as a daemon, send it ``requests``, and wait for its end.

    The daemon stops by itself after ``DAEMON_SECONDS``. Its output goes to the
    file ``log``, so that it can be read while the daemon runs.
    """
    command = [sys.executable, "-m", "cobra4.cli", "serve", program]
    command += ["--timeout", str(DAEMON_SECONDS)]
    with log.open("wb") as output:
        daemon = subprocess.Popen(
            command,
            cwd=cwd,
            env=_environment(env or {}),
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
        )
    try:
        _wait_for_start(daemon, log)
        for request in requests:
            _send(request, port)
        status = daemon.wait(timeout=PATIENCE)
    finally:
        # Has no effect on a daemon that has ended.
        daemon.kill()
        daemon.wait()
    return Ended(status, _read(log))


def _read(log: Path) -> str:
    """Return what a daemon has written so far."""
    return log.read_text(encoding="utf-8", errors="replace")


def _wait_for_start(daemon: subprocess.Popen, log: Path) -> None:
    """Return when the daemon says that it has started; fail if it does not."""
    deadline = time.monotonic() + PATIENCE
    while "msg=daemon.start" not in _read(log):
        assert daemon.poll() is None, f"the daemon ended at once:\n{_read(log)}"
        assert time.monotonic() < deadline, f"no start:\n{_read(log)}"
        time.sleep(0.02)


def _send(request: Request, port: int) -> None:
    """Send ``request`` to the daemon and compare the answer."""
    # Unlike urllib, this never goes through a proxy.
    connection = http.client.HTTPConnection(LOOPBACK, port, timeout=PATIENCE)
    try:
        body = None if request.body is None else json.dumps(request.body)
        connection.request(request.method, request.path, body, request.headers)
        response = connection.getresponse()
        text = response.read().decode("utf-8")
    finally:
        connection.close()
    asked = f"{request.method} {request.path}: {response.status} {text}"
    expected = 200 if request.status_lost else request.status
    assert response.status == expected, f"{asked}\nexpected status {expected}"
    answer = json.loads(text)
    for name, value in request.answer.items():
        # A name that is missing is not the same as a value that is None.
        assert name in answer and answer[name] == value, asked

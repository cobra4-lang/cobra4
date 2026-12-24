"""A throw-away task tree, shared by the tests of the exam harness.

The task "t00_upper" asks for ``out.txt`` to hold the upper-cased content of
``in.txt``. "t99_echo" is a daemon with a port.
"""

import json
import shutil
import socket
import time
from collections.abc import Callable
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]

UPPER = """\
from pathlib import Path
text = Path("in.txt").read_text(encoding="utf-8")
Path("out.txt").write_text(text.upper(), encoding="utf-8")
"""

UPPER_CHECK = '''\
"""Checker of the throw-away task."""
from pathlib import Path

from evals.harness.api import Expect


def build_fixtures(dest):
    """Add a generated input."""
    (dest / "made.txt").write_text("made", encoding="utf-8")


def check(sol):
    """Expect out.txt to hold the upper-cased input."""
    expect = Expect()
    data = Path(__file__).with_name("check_data") / "in.txt"
    text = data.read_text(encoding="utf-8")
    (sol.workdir / "in.txt").write_text(text, encoding="utf-8")
    outcome = sol.run()
    expect.equal(outcome.returncode, 0, "exit status")
    out = sol.workdir / "out.txt"
    actual = out.read_text(encoding="utf-8") if out.exists() else None
    expect.equal(actual, text.upper(), "out.txt")
    return expect.result()
'''

SERVER = """\
import os
import socketserver
from http.server import BaseHTTPRequestHandler, HTTPServer

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

class Server(HTTPServer):
    # The plain server looks up its own name before it listens, which can
    # take long: a test would then give up on a server that is fine.
    def server_bind(self):
        '''Bind without that lookup.'''
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

print("listening")
server = Server(("127.0.0.1", int(os.environ["PORT"])), Handler)
open("ready", "w", encoding="utf-8").close()
server.serve_forever()
"""

SERVER_CHECK = '''\
"""Checker of the throw-away daemon; it leaves the daemon running on purpose."""
from evals.harness.api import Expect, http_call


def check(sol):
    """Expect one answer from the server."""
    expect = Expect()
    daemon = sol.start()
    expect.that(daemon.wait_for_port(sol.port), "the server listens")
    answer = http_call("GET", f"http://127.0.0.1:{sol.port}/")
    expect.equal(answer.status, 200, "status")
    return expect.result()
'''


def write_task(root: Path, task_id: str, check: str, **meta: object) -> Path:
    """Create a task directory under ``root`` and return it."""
    values = {
        "id": task_id,
        "title": "A task",
        "kind": "home",
        "mode": "batch",
        "needs_port": False,
        **meta,
    }
    directory = root / task_id
    (directory / "fixtures").mkdir(parents=True)
    # JSON strings and booleans are also valid TOML values.
    lines = [f"{key} = {json.dumps(value)}\n" for key, value in values.items()]
    (directory / "meta.toml").write_text("".join(lines), encoding="utf-8")
    (directory / "task.md").write_text(
        "Write {{SOLUTION_FILE}}; port {{PORT}}; run {{RUN}}", encoding="utf-8"
    )
    (directory / "check.py").write_text(check, encoding="utf-8")
    return directory


@pytest.fixture
def tmp_tasks(tmp_path: Path) -> Path:
    """A task root with one batch task, one daemon task and one reference."""
    root = tmp_path / "evals" / "tasks"
    daemon = {"mode": "daemon", "kind": "control", "needs_port": True}
    write_task(root, "t99_echo", SERVER_CHECK, **daemon)
    upper = write_task(root, "t00_upper", UPPER_CHECK)
    (upper / "fixtures" / "in.txt").write_text("caf\u00e9\n", encoding="utf-8")
    (upper / "check_data").mkdir()
    (upper / "check_data" / "in.txt").write_text("citt\u00e0\n", encoding="utf-8")
    reference = tmp_path / "evals" / "reference" / "t00_upper"
    reference.mkdir(parents=True)
    (reference / "solution.py").write_text(UPPER, encoding="utf-8")
    return root


@pytest.fixture(scope="session")
def cobra4_export(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A directory that holds only the cobra4 package of this repository."""
    home = tmp_path_factory.mktemp("export")
    ignored = shutil.ignore_patterns("__pycache__")
    shutil.copytree(REPO / "cobra4", home / "cobra4", ignore=ignored)
    return home


@pytest.fixture
def cobra4_home(cobra4_export: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The same directory, set as the cobra4 under test."""
    monkeypatch.setenv("EXAM_C4_HOME", str(cobra4_export))
    return cobra4_export


def wait_until(condition: Callable[[], bool], timeout: float = 30.0) -> bool:
    """Wait for a condition; the limit only matters on a very busy machine."""
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.02)
    return True


def refuses(port: int) -> bool:
    """Tell whether nothing accepts connections on a loopback port."""
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
    except OSError:
        return True
    return False

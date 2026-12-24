"""End-to-end smoke tests for ``examples/*.c4``.

These tests transpile each example, run it via ``runpy``, and check that
it completes without error. They write to/read from temporary files
configured per-example.
"""

from __future__ import annotations

import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from cobra4.codegen import generate
from cobra4.lowering import lower
from cobra4.parser import parse

PROJECT_ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = PROJECT_ROOT / "examples"


def _transpile(c4_path: Path) -> str:
    src = c4_path.read_text(encoding="utf-8")
    return generate(
        lower(parse(src, source_path=str(c4_path))), cobra4_path=str(c4_path)
    ).code


def _run_example(c4_path: Path, cwd: Path) -> int:
    """Transpile and execute under a fresh subprocess with cwd=cwd."""
    code = _transpile(c4_path)
    with tempfile.NamedTemporaryFile(
        suffix=".py",
        prefix=f"{c4_path.stem}_",
        mode="w",
        encoding="utf-8",
        delete=False,
        dir=cwd,
    ) as tmp:
        tmp.write(code)
        py_path = tmp.name
    try:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(PROJECT_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
        proc = subprocess.run(
            [sys.executable, py_path],
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        return proc.returncode
    finally:
        os.unlink(py_path)


def test_example_01_wordcount():
    with tempfile.TemporaryDirectory() as d:
        # Provide a README.md the example can read.
        (Path(d) / "README.md").write_text(
            "hello world hello world cobra4 rocks\n", encoding="utf-8"
        )
        assert _run_example(EXAMPLES / "01_wordcount.c4", Path(d)) == 0
        assert (Path(d) / "out_wordcount.json").exists()


def test_example_03_etl():
    with tempfile.TemporaryDirectory() as d:
        assert _run_example(EXAMPLES / "03_etl.c4", Path(d)) == 0
        assert (Path(d) / "_etl_output.json").exists()


def test_example_04_serve():
    with tempfile.TemporaryDirectory() as d:
        assert _run_example(EXAMPLES / "04_serve.c4", Path(d)) == 0


def test_example_05_schedule():
    with tempfile.TemporaryDirectory() as d:
        assert _run_example(EXAMPLES / "05_schedule.c4", Path(d)) == 0


class _HealthHandler(BaseHTTPRequestHandler):
    """Answers 200 at ``/up`` and 503 at every other path."""

    def do_GET(self) -> None:
        """Send the status and a body of five bytes."""
        self.send_response(200 if self.path == "/up" else 503)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", "5")
        self.end_headers()
        self.wfile.write(b"hello")

    def log_message(self, format: str, *args: object) -> None:
        """Keep the output of the tests free of one line per request."""


@pytest.fixture
def health_server() -> Iterator[str]:
    """Run a server on a free loopback port; the value is its base URL."""
    with ThreadingHTTPServer(("127.0.0.1", 0), _HealthHandler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def test_example_02_healthcheck(tmp_path: Path, health_server: str) -> None:
    """The example tells the hosts that answer from those that do not.

    Its list names real sites. The test gives it a local server instead and
    leaves the rest of the program as it is.
    """
    source = (EXAMPLES / "02_healthcheck.c4").read_text(encoding="utf-8")
    hosts = json.dumps([f"{health_server}/up", f"{health_server}/broken"])
    source, replaced = re.subn(
        r"^hosts = \[.*?^\]$",
        lambda _match: f"hosts = {hosts}",
        source,
        flags=re.DOTALL | re.MULTILINE,
    )
    # Nothing else in the program may name a host, or it would be asked.
    assert replaced == 1 and source.count("://") == 2
    program = tmp_path / "02_healthcheck.c4"
    program.write_text(source, encoding="utf-8")
    # A proxy of the developer's must not stand between the two.
    env = {**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}
    proc = subprocess.run(
        [sys.executable, "-m", "cobra4.cli", "run", str(program)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    assert f"msg=up url={health_server}/up size=5" in proc.stderr
    assert f"msg=down url={health_server}/broken" in proc.stderr
    assert "msg=summary ok=1 total=2" in proc.stderr


def test_example_09_log_analyzer_runs_via_cli():
    """The CLI must not leak `c4 run ...` arguments into user argparse."""
    with tempfile.TemporaryDirectory() as d:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(PROJECT_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "cobra4.cli",
                "run",
                str(EXAMPLES / "09_log_analyzer.c4"),
            ],
            cwd=d,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert proc.returncode == 0, proc.stderr
        assert (Path(d) / "_log_report.json").exists()

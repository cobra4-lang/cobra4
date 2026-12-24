"""Check and run every program in ``examples/``.

``RUNS`` says how each example is started and what must come out. An example
without a row there fails ``test_every_example_has_a_row``. The programs read and
write files next to them, so each run has a copy of the directory.
"""

from __future__ import annotations

import json
import re
import shutil
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template

import pytest

from tests.programs import (
    LOOPBACK,
    Request,
    c4,
    c4_serve,
    python_file,
    use_free_port,
)

REPO = Path(__file__).resolve().parent.parent
# The names of the examples, relative to their directory.
EXAMPLES = sorted(
    path.relative_to(REPO / "examples").as_posix()
    for path in (REPO / "examples").rglob("*.c4")
)


@dataclass(frozen=True)
class Run:
    """One way to start an example, and what it must do."""

    example: str
    # Each must be part of one line of the output. $PORT is the port a daemon was
    # given, $SITE the address of the local web server.
    lines: tuple[str, ...]
    # `c4 run` with these arguments for the program, or `c4 serve`.
    start: str = "run"
    arguments: tuple[str, ...] = ()
    env: dict[str, str] = field(default_factory=dict)
    # Paths on the local web server that take the place of the sites it names.
    sites: tuple[str, ...] = ()
    # Files that must exist afterwards.
    writes: tuple[str, ...] = ()
    # What a daemon is asked while it runs.
    requests: tuple[Request, ...] = ()

    def __str__(self) -> str:
        """Name the run in the reports of pytest."""
        return "-".join((Path(self.example).stem, self.start, *self.arguments))


TOKEN = {"Authorization": "Bearer dev-token"}
ORDER = {"id": "o1", "total": 42.5}

RUNS = (
    Run(
        "01_wordcount.c4",
        lines=('msg="top words" n=10',),
        writes=("out_wordcount.json",),
    ),
    Run(
        "02_healthcheck.c4",
        sites=("/up", "/broken"),
        lines=(
            "msg=up url=$SITE/up size=5",
            "msg=down url=$SITE/broken",
            "msg=summary ok=1 total=2",
        ),
    ),
    Run(
        "03_etl.c4",
        lines=('msg="etl done" input=4 output=3',),
        writes=("_etl_input.csv", "_etl_output.json"),
    ),
    Run("04_serve.c4", lines=('msg="serve registered" count=1 port=8080',)),
    Run(
        "04_serve.c4",
        start="serve",
        lines=("msg=serve.bound host=127.0.0.1 port=$PORT",),
        requests=(
            Request("GET", "/", 200, {"hello": "world"}),
            Request("GET", "/?name=ada", 200, {"hello": "ada"}),
        ),
    ),
    Run("05_schedule.c4", lines=("msg=tick ticks=1", "msg=done final=3")),
    # Without a database the query is only logged.
    Run(
        "07_sql_plugin.c4",
        lines=("conn=<unconfigured>", 'msg="rows fetched" count=0'),
    ),
    Run(
        "08_stdlib_dogfood.c4",
        lines=(f'msg="examples found" count={len(EXAMPLES)}',),
        writes=("_stdlib_report.json",),
    ),
    # The arguments of `c4 run` itself must not reach the program.
    Run(
        "09_log_analyzer.c4",
        lines=('msg="analysis complete" total=5',),
        writes=("_sample_access.log", "_log_report.json"),
    ),
    Run(
        "09_log_analyzer.c4",
        arguments=("--input", "access.log", "--out", "report.json"),
        lines=(
            'msg="generated sample log" file=access.log',
            'msg="analysis complete" total=5',
        ),
        writes=("access.log", "report.json"),
    ),
    Run(
        "10_webhook_router.c4",
        start="serve",
        env={"COBRA4_SQL_URL": "sqlite:///./_orders.db"},
        lines=('msg="webhook router ready"', "msg=serve.bound host=127.0.0.1"),
        writes=("_orders.db",),
        requests=(
            Request("GET", "/health", 200, {"ok": True}),
            Request(
                "POST",
                "/orders",
                401,
                {"error": "unauthorized"},
                body=ORDER,
                status_lost=True,
            ),
            Request(
                "POST",
                "/orders",
                201,
                {"stored": True},
                headers=TOKEN,
                body=ORDER,
                status_lost=True,
            ),
            Request("GET", "/orders/o1", 200, ORDER),
            Request("GET", "/orders/o2", 404, {"id": "o2"}, status_lost=True),
        ),
    ),
)


class _Site(BaseHTTPRequestHandler):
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
def site() -> Iterator[str]:
    """Run a web server on a free loopback port; the value is its address."""
    with ThreadingHTTPServer((LOOPBACK, 0), _Site) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://{LOOPBACK}:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """Return a directory with a copy of what the examples read."""
    root = tmp_path / "project"
    shutil.copytree(REPO / "examples", root / "examples")
    shutil.copy(REPO / "README.md", root)
    return root


def _use_sites(program: Path, addresses: list[str]) -> None:
    """Put ``addresses`` in the place of the list ``hosts`` of the program."""
    source = program.read_text(encoding="utf-8")
    source, replaced = re.subn(
        r"^hosts = \[.*?^\]$",
        lambda _match: f"hosts = {json.dumps(addresses)}",
        source,
        flags=re.DOTALL | re.MULTILINE,
    )
    # Nothing else in the program may name a host, or it would be asked.
    assert replaced == 1 and source.count("://") == len(addresses)
    program.write_text(source, encoding="utf-8")


def test_every_example_has_a_row() -> None:
    """A new example is not finished before ``RUNS`` says how to run it."""
    assert sorted({run.example for run in RUNS}) == EXAMPLES


@pytest.mark.parametrize("example", EXAMPLES)
def test_example_passes_check(tmp_path: Path, example: str) -> None:
    """``c4 check`` finds no error in the example."""
    done = c4("check", str(REPO / "examples" / example), cwd=tmp_path)
    assert done.status == 0, done.output


@pytest.mark.parametrize("run", RUNS, ids=str)
def test_example_runs(run: Run, project: Path, site: str) -> None:
    """The example ends without an error and does what its row says."""
    name = f"examples/{run.example}"
    port = 0
    if run.sites:
        _use_sites(project / name, [site + path for path in run.sites])
    if run.start == "serve":
        port = use_free_port(project / name)
        log = project.parent / "daemon.log"
        done = c4_serve(name, port, run.requests, cwd=project, log=log, env=run.env)
    else:
        # What follows `--` is for the program and not for `c4 run`.
        arguments = ("--", *run.arguments) if run.arguments else ()
        done = c4("run", name, *arguments, cwd=project, env=run.env)
    assert done.status == 0, done.output
    for line in run.lines:
        expected = Template(line).substitute(PORT=port, SITE=site)
        assert expected in done.output, f"{expected}\nnot in\n{done.output}"
    for written in run.writes:
        assert (project / written).is_file(), written


@pytest.mark.parametrize(
    ("example", "line", "written"),
    [
        ("01_wordcount.c4", 'msg="top words" n=10', "out_wordcount.json"),
        ("03_etl.c4", 'msg="etl done" input=4 output=3', "_etl_output.json"),
        # As with `c4 run`, the server is registered and not started.
        ("04_serve.c4", 'msg="serve registered" count=1 port=8080', None),
        ("05_schedule.c4", "msg=done final=3", None),
    ],
)
def test_a_built_example_runs_as_a_python_file(
    project: Path, example: str, line: str, written: str | None
) -> None:
    """What ``c4 build`` writes needs the cobra4 package but not its command."""
    done = c4("build", f"examples/{example}", "-o", "built.py", cwd=project)
    assert done.status == 0, done.output
    # The examples that write a file have not run yet.
    assert written is None or not (project / written).exists()
    done = python_file("built.py", cwd=project)
    assert done.status == 0, done.output
    assert line in done.output
    assert written is None or (project / written).is_file()

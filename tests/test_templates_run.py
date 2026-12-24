"""Check, test and run every project that ``c4 init`` can create.

Each test creates the project in a temporary directory with the command line,
as a user does, and works in it. ``RUNS`` says how the program of each template
is started and what must come out; a template without a row there fails
``test_every_template_has_a_row``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pytest

from cobra4.templates import TEMPLATES
from tests.programs import Request, c4, c4_serve, use_free_port

NAME = "demo"
MAIN = "src/main.c4"


@dataclass(frozen=True)
class Run:
    """One way to start the program of a template, and what it must do."""

    template: str
    # Either `c4 run` or `c4 serve`.
    start: str
    # Each must be part of one line of the output.
    lines: tuple[str, ...]
    # Files that must exist afterwards.
    writes: tuple[str, ...] = ()
    # What a daemon is asked while it runs.
    requests: tuple[Request, ...] = ()

    def __str__(self) -> str:
        """Name the run in the reports of pytest."""
        return f"{self.template}-{self.start}"


TOKEN = {"Authorization": "Bearer demo-token"}
ALICE = {"id": "alice", "name": "Alice", "email": "a@x.io"}

RUNS = (
    Run(
        "http-service",
        "run",
        lines=(f"msg=starting service={NAME}", "msg=smoke health=\"{'ok': True}\""),
    ),
    Run(
        "http-service",
        "serve",
        lines=("msg=serve.bound host=127.0.0.1",),
        requests=(
            Request("GET", "/health", 401, {"error": "unauthorized"}, status_lost=True),
            Request("GET", "/health", 200, {"ok": True}, headers=TOKEN),
            Request(
                "POST",
                "/users",
                201,
                {"created": "alice"},
                headers=TOKEN,
                body=ALICE,
                status_lost=True,
            ),
            Request("GET", "/users/alice", 200, ALICE, headers=TOKEN),
        ),
    ),
    Run(
        "etl-pipeline",
        "run",
        lines=('msg="etl done" input=20 output=14',),
        writes=("data/input.csv", "data/output.json"),
    ),
    Run(
        "daemon",
        "run",
        lines=(f'msg="daemon ready" service={NAME} endpoint=:8080',),
    ),
    # The block of `every` runs for the first time when the daemon starts, and its
    # first statement is `state["runs"] += 1`. The compiler drops an assignment
    # from such a block without a word, so the program says 0 where it means 1.
    # This row fails once the compiler keeps it; then the line must say 1.
    Run(
        "daemon",
        "serve",
        lines=("msg=serve.bound host=127.0.0.1", "msg=housekeeping runs=0"),
        requests=(
            Request("GET", "/health", 200, {"ok": True}),
            Request("GET", "/metrics", 200, {"errors": 0, "last_event": None}),
            Request("GET", "/other", 404, {"error": "not found"}, status_lost=True),
        ),
    ),
)


def _new_project(tmp_path: Path, template: str) -> Path:
    """Create a project from ``template`` and return its directory."""
    done = c4("init", NAME, "--template", template, cwd=tmp_path)
    assert done.status == 0, done.output
    return tmp_path / NAME


def test_every_template_has_a_row() -> None:
    """A new template is not finished before ``RUNS`` says how to run it."""
    assert {run.template for run in RUNS} == set(TEMPLATES)


@pytest.mark.parametrize("template", sorted(TEMPLATES))
def test_every_file_of_a_new_project_passes_check(
    tmp_path: Path, template: str
) -> None:
    """``c4 check`` finds no error in the program and in its tests."""
    project = _new_project(tmp_path, template)
    files = sorted(path.relative_to(project) for path in project.rglob("*.c4"))
    # At least the program and one file of tests.
    assert len(files) >= 2
    failed = []
    for file in files:
        done = c4("check", str(file), cwd=project)
        if done.status != 0:
            failed.append(done.output)
    assert not failed, "\n".join(failed)


@pytest.mark.parametrize("template", sorted(TEMPLATES))
def test_the_tests_of_a_new_project_pass(tmp_path: Path, template: str) -> None:
    """``c4 test`` finds the tests of a new project, and they pass."""
    project = _new_project(tmp_path, template)
    done = c4("test", cwd=project)
    assert done.status == 0, done.output
    # `c4 test` ends without an error when it finds no test at all.
    assert re.search(
        r"^[1-9]\d* passed, 0 failed ", done.output, re.MULTILINE
    ), done.output


@pytest.mark.parametrize("run", RUNS, ids=str)
def test_the_program_of_a_new_project_runs(tmp_path: Path, run: Run) -> None:
    """The program ends without an error and does what its row says."""
    project = _new_project(tmp_path, run.template)
    if run.start == "serve":
        port = use_free_port(project / MAIN)
        log = tmp_path / "daemon.log"
        done = c4_serve(MAIN, port, run.requests, cwd=project, log=log)
    else:
        done = c4("run", MAIN, cwd=project)
    assert done.status == 0, done.output
    for line in run.lines:
        assert line in done.output, f"{line}\nnot in\n{done.output}"
    for written in run.writes:
        assert (project / written).is_file(), written

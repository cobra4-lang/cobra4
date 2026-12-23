"""Tests of running a solution, to its end or as a daemon."""

import socket
import time
from pathlib import Path

import pytest

from evals.harness.process_tree import RunOutcome
from evals.harness.solution import Solution
from evals.harness.tasks import SOLUTION_FILE
from evals.harness.web import free_port, http_call
from tests.evals.conftest import REPO, SERVER, refuses, wait_until

# The listening process is a child of the solution, which itself goes on or
# exits once the child listens: in both cases the harness has to end the child.
PARENT = """\
import os, subprocess, sys, time
subprocess.Popen([sys.executable, "-c", {server!r}])
while not os.path.exists("ready"):
    time.sleep(0.02)
time.sleep({seconds})
"""


def python_solution(directory: Path, source: str, port: int | None = None) -> Solution:
    """Return a Python solution made of ``source`` in a new ``directory``."""
    directory.mkdir()
    (directory / "solution.py").write_text(source, encoding="utf-8")
    return Solution("python", directory, port)


def test_run_decodes_bad_bytes_and_passes_arguments_and_environment(tmp_path):
    source = (
        "import os, sys\n"
        "print(sys.argv[1:], os.environ['PORT'], os.environ['X'], '\\u00e9')\n"
        "sys.stdout.flush(); sys.stdout.buffer.write(b'\\xff')\n"
        "sys.exit(3)\n"
    )
    solution = python_solution(tmp_path / "s", source, port=18126)
    outcome = solution.run("a b", "--c", env={"X": "y"})
    assert outcome.returncode == 3
    assert outcome.stdout.split("\n")[0].strip() == "['a b', '--c'] 18126 y \u00e9"
    assert outcome.stdout.endswith("\ufffd")


def test_run_timeout_kills_the_program(tmp_tasks, tmp_path):
    source = "import time\ntime.sleep(90)\n"
    outcome = python_solution(tmp_path / "s", source).run(timeout=1)
    assert outcome.returncode is None and outcome.seconds < 30


def test_run_ends_children_that_outlive_the_program(tmp_path):
    port = free_port()
    source = PARENT.format(server=SERVER, seconds=0)
    outcome = python_solution(tmp_path / "s", source, port).run(timeout=30)
    assert outcome.returncode == 0 and "listening" in outcome.stdout
    assert refuses(port)


def test_daemon_stop_frees_the_port(tmp_tasks, tmp_path):
    port = free_port()
    daemon = python_solution(tmp_path / "s", SERVER, port).start()
    try:
        assert daemon.wait_for_port(port) and daemon.alive()
        assert http_call("GET", f"http://127.0.0.1:{port}/", timeout=30).body == b"ok"
    finally:
        outcome = daemon.stop()
    assert outcome.returncode is None and "listening" in outcome.stdout
    assert not daemon.alive() and daemon.stop() == outcome
    assert http_call("GET", f"http://127.0.0.1:{port}/").status == 0


def test_daemon_stop_ends_grandchildren(tmp_path):
    port = free_port()
    source = PARENT.format(server=SERVER, seconds=30)
    with python_solution(tmp_path / "s", source, port).start() as daemon:
        assert daemon.wait_for_port(port)
    assert refuses(port)


def test_daemon_that_crashes_is_reported_without_waiting(tmp_path):
    started = time.monotonic()
    with python_solution(tmp_path / "s", "raise SystemExit(4)").start() as daemon:
        assert not daemon.wait_for_port(free_port(), timeout=60)
        assert daemon.stop().returncode == 4
    assert time.monotonic() - started < 30


def test_start_refuses_a_port_that_is_already_served(tmp_path):
    with socket.create_server(("127.0.0.1", 0)) as other:
        port = other.getsockname()[1]
        with pytest.raises(RuntimeError, match="already in use"):
            python_solution(tmp_path / "s", SERVER, port).start()


def test_cobra4_solution_runs_and_serves(tmp_path, cobra4_home):
    solution = Solution("cobra4", tmp_path, None)
    path = tmp_path / SOLUTION_FILE["cobra4"]
    path.write_text('print("hello")\n', encoding="utf-8")
    outcome = solution.run()
    assert (outcome.returncode, outcome.stdout.strip()) == (0, "hello"), outcome.stderr
    path.write_text(
        'every 1 second { open("tick.txt", "w").close() }\n', encoding="utf-8"
    )
    with solution.start() as daemon:
        assert wait_until((tmp_path / "tick.txt").exists), daemon.stop().stderr
        assert daemon.alive()


def test_cobra4_command_line_and_path(tmp_path, monkeypatch, cobra4_home):
    commands, paths = [], []

    class Recorder:
        """Stands in for a started program and keeps its command line."""

        def __init__(self, command, _cwd, env):
            """Record the command and where it looks for modules."""
            commands.append(command[1:])
            paths.append(env["PYTHONPATH"])

        def wait(self, _timeout):
            """End at once."""
            return True

        def finish(self):
            """Report success."""
            return RunOutcome(0, "", "", 0.0)

    monkeypatch.setattr("evals.harness.solution.ProcessTree", Recorder)
    # A cobra4 found through the environment of the caller must not be used.
    monkeypatch.setenv("PYTHONPATH", str(REPO))
    solution = Solution("cobra4", tmp_path, None)
    (tmp_path / "solution.c4").write_text("", encoding="utf-8")
    solution.run()
    solution.run("in.txt", "--top", "3")
    run = ["-m", "cobra4.cli", "run", "solution.c4"]
    assert commands == [run, [*run, "--", "in.txt", "--top", "3"]]
    assert paths == [str(cobra4_home)] * 2
    monkeypatch.delenv("EXAM_C4_HOME")
    with pytest.raises(ValueError, match="EXAM_C4_HOME"):
        solution.run()


def test_cobra4_program_receives_its_arguments(tmp_path, cobra4_home):
    source = "use sys\nprint(sys.argv[1:])\n"
    (tmp_path / "solution.c4").write_text(source, encoding="utf-8")
    outcome = Solution("cobra4", tmp_path, None).run("in.txt", "--top", "3")
    assert outcome.stdout.strip() == "['in.txt', '--top', '3']", outcome.stderr


def test_solution_does_not_inherit_proxies(tmp_path, monkeypatch):
    names = ("HTTP_PROXY", "https_proxy", "All_Proxy", "no_proxy")
    for name in names:
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    source = """
import os
print(sorted((k.upper(), v) for k, v in os.environ.items() if "PROXY" in k.upper()))
"""
    outcome = python_solution(tmp_path / "s", source).run()
    assert outcome.stdout.strip() == "[('NO_PROXY', '127.0.0.1,localhost')]"


def test_solution_does_not_inherit_the_cobra4_settings_of_the_caller(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("COBRA4_HTTP_BIND", "0.0.0.0")
    monkeypatch.setenv("COBRA4_MADE_UP", "1")
    monkeypatch.setenv("cobra4_lower_case", "1")
    source = """
import os
print(sorted((k, v) for k, v in os.environ.items() if k.upper().startswith("COBRA4_")))
"""
    outcome = python_solution(tmp_path / "s", source).run()
    assert outcome.stdout.strip() == "[('COBRA4_HTTP_BIND', '127.0.0.1')]"

"""Tests of the workspaces, of the checks and of the helpers for task tests."""

import json
import os
import shutil
import subprocess

import pytest

from evals.harness.tasks import SOLUTION_FILE, load_task
from evals.harness.testing import check_python_source, reference_source
from evals.harness.web import free_port
from evals.harness.workspace import check_workspace, make_solution, prepare_workspace
from tests.evals.conftest import REPO, SERVER, UPPER, refuses, write_task


def test_prepare_workspace_renders_placeholders_and_wrappers(tmp_tasks, tmp_path):
    ws = tmp_path / "ws"
    prepare_workspace(load_task("t00_upper", tmp_tasks), ws, lang="python", port=18123)
    statement = (ws / "TASK.md").read_text(encoding="utf-8")
    assert statement == "Write solution.py; port 18123; run ./py solution.py"
    run = json.loads((ws / "run.json").read_text(encoding="utf-8"))
    assert run == {"task": "t00_upper", "lang": "python", "port": 18123}
    assert (ws / "in.txt").read_text(encoding="utf-8") == "caf\u00e9\n"
    assert (ws / "made.txt").exists()
    assert "./py" in (ws / "HOWTO.md").read_text(encoding="utf-8")
    assert b"\r" not in (ws / "py").read_bytes()
    assert not (ws / "c4").exists() and not (ws / "MANUAL.md").exists()
    # The wrapper of this platform really runs the interpreter.
    (ws / "solution.py").write_text(UPPER, encoding="utf-8")
    wrapper = "py.cmd" if os.name == "nt" else "py"
    subprocess.run([str(ws / wrapper), "solution.py"], cwd=ws, check=True, timeout=60)
    assert (ws / "out.txt").read_text(encoding="utf-8") == "CAF\u00c9\n"


def test_wrappers_listen_on_the_loopback_address(tmp_tasks, tmp_path, cobra4_home):
    ws = tmp_path / "ws"
    prepare_workspace(load_task("t00_upper", tmp_tasks), ws, lang="cobra4", port=1)
    for name in ("c4", "py"):
        shell = (ws / name).read_text(encoding="utf-8").splitlines()
        assert "export COBRA4_HTTP_BIND=127.0.0.1" in shell
        batch = (ws / f"{name}.cmd").read_text(encoding="utf-8").splitlines()
        assert 'set "COBRA4_HTTP_BIND=127.0.0.1"' in batch


def test_prepare_cobra4_workspace(tmp_tasks, tmp_path, cobra4_home):
    task = load_task("t99_echo", tmp_tasks)
    manual = tmp_path / "manual.md"
    manual.write_text("the manual", encoding="utf-8")
    ws = tmp_path / "ws"
    prepare_workspace(task, ws, lang="cobra4", port=18124, manual=manual)
    statement = (ws / "TASK.md").read_text(encoding="utf-8")
    assert statement == "Write solution.c4; port 18124; run ./c4 serve solution.c4"
    assert (ws / "MANUAL.md").read_text(encoding="utf-8") == "the manual"
    howto = (ws / "HOWTO.md").read_text(encoding="utf-8")
    for command in ("./c4 check", "./c4 run", "./c4 serve", "./c4 test"):
        assert command in howto
    # The wrapper finds the checkout without any help from the environment.
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    wrapper = "c4.cmd" if os.name == "nt" else "c4"
    done = subprocess.run(
        [str(ws / wrapper), "--version"],
        cwd=ws,
        env=env,
        capture_output=True,
        timeout=60,
    )
    assert done.returncode == 0 and b"cobra4" in done.stdout
    # The interpreter is for looking at data: it does not lead to cobra4.
    assert cobra4_home.name in (ws / "c4").read_text(encoding="utf-8")
    assert cobra4_home.name not in (ws / "py").read_text(encoding="utf-8")
    assert cobra4_home.name not in (ws / "py.cmd").read_text(encoding="utf-8")


@pytest.fixture(params=["unset", "missing", "empty", "repository", "separator"])
def bad_home(request, tmp_path, monkeypatch):
    """Every kind of EXAM_C4_HOME that must be refused."""
    (tmp_path / "empty").mkdir()
    # A usable package, but PYTHONPATH would read its directory as two.
    split = tmp_path / f"semi{os.pathsep}colon"
    (split / "cobra4").mkdir(parents=True)
    (split / "cobra4" / "cli.py").write_text("", encoding="utf-8")
    homes = {
        "missing": tmp_path / "nowhere",
        "empty": tmp_path / "empty",
        "separator": split,
    }

    def apply():
        """Set the variable, or remove it."""
        if request.param == "unset":
            monkeypatch.delenv("EXAM_C4_HOME", raising=False)
        else:
            home = homes.get(request.param, REPO)
            monkeypatch.setenv("EXAM_C4_HOME", str(home))
        # The cobra4 of the repository is within reach and must not be used.
        monkeypatch.setenv("PYTHONPATH", str(REPO))

    return apply


def test_unusable_cobra4_home_is_refused(tmp_tasks, tmp_path, cobra4_home, bad_home):
    task, ws = load_task("t00_upper", tmp_tasks), tmp_path / "ws"
    prepare_workspace(task, ws, lang="cobra4", port=1)
    (ws / "solution.c4").write_text('print("hello")\n', encoding="utf-8")
    bad_home()
    with pytest.raises(ValueError, match="EXAM_C4_HOME"):
        prepare_workspace(task, tmp_path / "no", lang="cobra4", port=1)
    assert not (tmp_path / "no").exists()
    with pytest.raises(ValueError, match="EXAM_C4_HOME"):
        check_workspace(task, ws, lang="cobra4")


@pytest.mark.parametrize("obstacle", ["shadowed", "broken"])
def test_no_verdict_when_another_cobra4_would_run(
    tmp_tasks, tmp_path, cobra4_export, monkeypatch, obstacle
):
    """The home itself looks right, but a solution would not run on it."""
    home = tmp_path / "home"
    shutil.copytree(cobra4_export, home)
    monkeypatch.setenv("EXAM_C4_HOME", str(home))
    task, ws = load_task("t00_upper", tmp_tasks), tmp_path / "ws"
    if obstacle == "shadowed":
        # The directory of the solution comes before the home.
        package = task.directory / "fixtures" / "cobra4"
        package.mkdir()
        (package / "__init__.py").write_text("", encoding="utf-8")
        (package / "cli.py").write_text("", encoding="utf-8")
    else:
        broken = "import a_module_that_does_not_exist"
        (home / "cobra4" / "cli.py").write_text(broken, encoding="utf-8")
    prepare_workspace(task, ws, lang="cobra4", port=1)
    (ws / "solution.c4").write_text('print("hello")\n', encoding="utf-8")
    with pytest.raises(RuntimeError, match="would not run on the cobra4 in"):
        check_workspace(task, ws, lang="cobra4")


@pytest.mark.parametrize("package", ["requests", "sqlalchemy", "yaml"])
@pytest.mark.parametrize("lang", ["cobra4", "python"])
def test_no_verdict_when_an_allowed_package_is_missing(
    tmp_tasks, tmp_path, cobra4_home, lang, package
):
    """The interpreter works, but a package the examinees may use does not import."""
    task, ws = load_task("t00_upper", tmp_tasks), tmp_path / "ws"
    # The directory of the solution comes before the installed packages.
    missing = "import a_module_that_does_not_exist"
    fixture = task.directory / "fixtures" / f"{package}.py"
    fixture.write_text(missing, encoding="utf-8")
    prepare_workspace(task, ws, lang=lang, port=1)
    source = UPPER if lang == "python" else 'print("hello")\n'
    (ws / SOLUTION_FILE[lang]).write_text(source, encoding="utf-8")
    with pytest.raises(RuntimeError, match="(?s)cannot import the packages.*does_not"):
        check_workspace(task, ws, lang=lang)


def test_check_refuses_another_cobra4_than_the_prepared_one(
    tmp_tasks, tmp_path, cobra4_home, monkeypatch
):
    task, ws = load_task("t00_upper", tmp_tasks), tmp_path / "ws"
    prepare_workspace(task, ws, lang="cobra4", port=1)
    (ws / "solution.c4").write_text('print("hello")\n', encoding="utf-8")
    # The same directory under another spelling is still the same.
    spelling = cobra4_home / "cobra4" / ".."
    monkeypatch.setenv("EXAM_C4_HOME", str(spelling))
    assert not check_workspace(task, ws, lang="cobra4").passed
    other = tmp_path / "other"
    (other / "cobra4").mkdir(parents=True)
    (other / "cobra4" / "cli.py").write_text("", encoding="utf-8")
    monkeypatch.setenv("EXAM_C4_HOME", str(other))
    with pytest.raises(ValueError, match="prepared for the cobra4 in"):
        check_workspace(task, ws, lang="cobra4")


@pytest.mark.parametrize(
    ("lang", "expected"),
    [
        ("cobra4", "./c4 run solution.c4 -- FILE; ./c4 run solution.c4"),
        ("python", "./py solution.py FILE; ./py solution.py"),
    ],
)
def test_prepare_renders_the_command_for_arguments(
    tmp_tasks, tmp_path, cobra4_home, lang, expected
):
    task = load_task("t00_upper", tmp_tasks)
    (task.directory / "task.md").write_text(
        "{{RUN_ARGS}} FILE; {{RUN}}", encoding="utf-8"
    )
    ws = tmp_path / "ws"
    prepare_workspace(task, ws, lang=lang)
    assert (ws / "TASK.md").read_text(encoding="utf-8") == expected
    howto = (ws / "HOWTO.md").read_text(encoding="utf-8")
    assert ("arguments go after `--`" in howto) == (lang == "cobra4")


def test_workspace_contains_no_checker_material(tmp_tasks, tmp_path):
    ws = tmp_path / "ws"
    prepare_workspace(load_task("t00_upper", tmp_tasks), ws, lang="python", port=1)
    names = {p.name for p in ws.rglob("*")}
    assert "check.py" not in names and "check_data" not in names
    assert "solution.py" not in names and "meta.toml" not in names


def test_prepare_refuses_a_non_empty_destination(tmp_tasks, tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "keep.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(ValueError, match="not empty"):
        prepare_workspace(load_task("t00_upper", tmp_tasks), ws, lang="python", port=1)
    assert [p.name for p in ws.iterdir()] == ["keep.txt"]


def test_prepare_requires_the_port_of_a_task_that_needs_one(tmp_tasks, tmp_path):
    with pytest.raises(ValueError, match="port"):
        task = load_task("t99_echo", tmp_tasks)
        prepare_workspace(task, tmp_path / "ws", lang="python")


def test_check_passes_a_correct_python_solution_and_fails_a_wrong_one(
    tmp_tasks, tmp_path
):
    task = load_task("t00_upper", tmp_tasks)
    ws = tmp_path / "ws"
    prepare_workspace(task, ws, lang="python", port=1)
    (ws / "solution.py").write_text(UPPER, encoding="utf-8")
    assert check_workspace(task, ws, lang="python").passed
    wrong = UPPER.replace("upper", "lower")
    (ws / "solution.py").write_text(wrong, encoding="utf-8")
    result = check_workspace(task, ws, lang="python")
    assert not result.passed and "out.txt" in " ".join(result.failures)


def test_make_solution_takes_only_the_solution_file(tmp_tasks, tmp_path):
    task = load_task("t00_upper", tmp_tasks)
    ws = tmp_path / "ws"
    prepare_workspace(task, ws, lang="python", port=18125)
    (ws / "solution.py").write_text(UPPER, encoding="utf-8")
    (ws / "in.txt").write_text("changed", encoding="utf-8")
    (ws / "out.txt").write_text("left over", encoding="utf-8")
    solution = make_solution(task, ws, lang="python")
    try:
        names = {p.name for p in solution.workdir.iterdir()}
        assert names == {"in.txt", "made.txt", "solution.py"}
        text = (solution.workdir / "in.txt").read_text(encoding="utf-8")
        assert text == "caf\u00e9\n" and solution.port == 18125
    finally:
        solution.close()
    assert not solution.workdir.exists()
    with pytest.raises(ValueError, match="python"):
        make_solution(task, ws, lang="cobra4")


def test_missing_solution_is_reported(tmp_tasks, tmp_path):
    task = load_task("t99_echo", tmp_tasks)
    ws = tmp_path / "ws"
    prepare_workspace(task, ws, lang="python", port=free_port())
    result = check_workspace(task, ws, lang="python")
    assert not result.passed
    assert "was not handed in" in " ".join(result.failures)
    solution = make_solution(task, ws, lang="python")
    try:
        outcome = solution.run()
        assert outcome.returncode is None and "was not handed in" in outcome.stderr
        with solution.start() as daemon:
            assert not daemon.alive() and not daemon.wait_for_port(solution.port)
    finally:
        solution.close()


def test_testing_helpers_use_the_reference_layout(tmp_tasks):
    source = reference_source("t00_upper", root=tmp_tasks)
    assert source == UPPER
    assert check_python_source("t00_upper", source, root=tmp_tasks).passed
    assert not check_python_source("t00_upper", "", root=tmp_tasks).passed


def test_check_leaves_no_daemon_behind(tmp_tasks, monkeypatch):
    port = free_port()
    monkeypatch.setattr("evals.harness.testing.free_port", lambda: port)
    result = check_python_source("t99_echo", SERVER, root=tmp_tasks)
    assert result.passed, result.failures
    assert refuses(port)


def test_defect_of_a_fixture_handler_is_not_a_verdict(tmp_path):
    check = """
from evals.harness.api import Expect, FixtureServer

def check(sol):
    expect = Expect()
    with FixtureServer(lambda request: request.nothing) as server:
        outcome = sol.run(env={"API_URL": server.url})
    expect.equal(outcome.returncode, 0, "exit status")
    return expect.result()
"""
    write_task(tmp_path, "t02_client", check)
    source = """
import os, urllib.request
urllib.request.urlopen(os.environ["API_URL"])
"""
    with pytest.raises(RuntimeError, match="checker of t02_client.*nothing"):
        check_python_source("t02_client", source, root=tmp_path)

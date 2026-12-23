"""Workspaces: what an examinee receives, and the check of what comes back."""

from __future__ import annotations

import json
import shlex
import shutil
import tempfile
from pathlib import Path

from evals.harness.config import SOLUTION_ENV, python_exe, tested_home
from evals.harness.expect import CheckResult
from evals.harness.solution import Solution
from evals.harness.tasks import SOLUTION_FILE, Task, load_checker

_HOWTO_COBRA4 = """\
# Tools

Run these commands inside this directory. In cmd or PowerShell write
`.\\c4.cmd` and `.\\py.cmd` in place of `./c4` and `./py`.

- `./c4 check solution.c4` checks the program without running it.
- `./c4 run solution.c4` runs the program once. Its arguments go after `--`.
- `./c4 serve solution.c4` runs the program as a daemon, until it is stopped.
- `./c4 test DIRECTORY` runs the tests (`test_*.c4`) in a directory.
- `./py` is a Python interpreter, for looking at data. The solution itself
  is `solution.c4`.
"""

_HOWTO_PYTHON = """\
# Tools

Run this command inside this directory. In cmd or PowerShell write
`.\\py.cmd` in place of `./py`.

- `./py solution.py` runs the program.
- `./py` with other arguments is an ordinary Python interpreter.
"""

_HOWTO_DAEMON = """
## Stopping a daemon

A daemon does not end by itself. Give it a time limit:

    timeout 10 {run}

or start it in the background, try it, and stop it in the same command line:

    {run} & pid=$!; sleep 3; echo "try it here"; kill $pid

Leave no daemon running when you hand in the solution.
"""


def _check_lang(lang: str) -> None:
    """Refuse an unknown language."""
    if lang not in SOLUTION_FILE:
        raise ValueError(f"unknown language {lang!r}, expected cobra4 or python")


def _check_port(task: Task, port: object) -> None:
    """Refuse an invalid port, or none for a task that needs one."""
    if port is None:
        if task.needs_port:
            raise ValueError(f"task {task.id} needs a port")
    elif type(port) is not int or not 0 < port < 65536:
        raise ValueError(f"invalid port {port!r}")


def _fill_fixtures(task: Task, dest: Path) -> None:
    """Copy and generate the inputs of ``task`` in ``dest``."""
    source = task.directory / "fixtures"
    if source.is_dir():
        shutil.copytree(source, dest, dirs_exist_ok=True)
    build = getattr(load_checker(task), "build_fixtures", None)
    if build is not None:
        build(dest)


def _write_wrapper(
    dest: Path, name: str, module: str | None, home: Path | None
) -> None:
    """Write the command ``name`` for POSIX shells and for Windows ones.

    It runs ``module``, or the bare interpreter, whatever the environment of
    the examinee is. ``home`` is the only place it adds to look for modules.
    """
    env = dict(SOLUTION_ENV)
    if home is not None:
        env["PYTHONPATH"] = str(home)
    option = f"-m {module} " if module else ""

    lines = ["#!/bin/sh"]
    if home is None:
        lines.append("unset PYTHONPATH")
    lines += [f"export {key}={shlex.quote(value)}" for key, value in env.items()]
    # exec: stopping the wrapper then stops the program, not only the shell.
    lines.append(f'exec {shlex.quote(Path(python_exe()).as_posix())} {option}"$@"')
    path = dest / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    path.chmod(0o755)

    lines = ["@echo off", "setlocal"]
    if home is None:
        lines.append('set "PYTHONPATH="')
    # In a batch file a literal percent sign is written twice.
    lines += [f'set "{key}={value}"'.replace("%", "%%") for key, value in env.items()]
    lines.append('"{}" {}%*'.format(python_exe().replace("%", "%%"), option))
    lines.append("exit /b %ERRORLEVEL%")
    path = dest / f"{name}.cmd"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\r\n")


def prepare_workspace(
    task: Task,
    dest: Path,
    *,
    lang: str,
    port: int | None = None,
    manual: Path | None = None,
) -> None:
    """Create the directory an examinee works in.

    It holds the statement, the inputs and the tools, never the checker or
    its data. ``manual`` is copied for cobra4 only. Everything is validated
    before the first file is written.
    """
    _check_lang(lang)
    _check_port(task, port)
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        raise ValueError(f"{dest} exists and is not empty")
    home = None
    if lang == "cobra4":
        home = tested_home()
        if manual is not None and not manual.is_file():
            raise ValueError(f"there is no manual at {manual}")
    statement = (task.directory / "task.md").read_text(encoding="utf-8")
    if port is None and "{{PORT}}" in statement:
        raise ValueError(f"the statement of {task.id} names a port, but none is given")

    name = SOLUTION_FILE[lang]
    run = run_args = f"./py {name}"
    if lang == "cobra4":
        run = f"./c4 {'serve' if task.mode == 'daemon' else 'run'} {name}"
        run_args = f"./c4 run {name} --"
    values = {"PORT": port, "RUN": run, "RUN_ARGS": run_args, "SOLUTION_FILE": name}
    for key, value in values.items():
        statement = statement.replace("{{" + key + "}}", str(value))
    howto = _HOWTO_COBRA4 if lang == "cobra4" else _HOWTO_PYTHON
    if task.mode == "daemon":
        howto += _HOWTO_DAEMON.format(run=run)

    dest.mkdir(parents=True, exist_ok=True)
    _fill_fixtures(task, dest)
    (dest / "TASK.md").write_text(statement, encoding="utf-8")
    (dest / "HOWTO.md").write_text(howto, encoding="utf-8")
    facts = {"task": task.id, "lang": lang, "port": port}
    if home is not None:
        facts["c4_home"] = str(home)
    (dest / "run.json").write_text(json.dumps(facts) + "\n", encoding="utf-8")
    _write_wrapper(dest, "py", None, None)
    if lang == "cobra4":
        _write_wrapper(dest, "c4", "cobra4.cli", home)
        if manual is not None:
            shutil.copyfile(manual, dest / "MANUAL.md")


def _read_port(task: Task, workspace: Path, lang: str) -> int | None:
    """Return the port of a workspace, after checking what it was made for."""
    try:
        facts = json.loads((workspace / "run.json").read_text(encoding="utf-8"))
        found = (facts["task"], facts["lang"])
        port = facts["port"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"{workspace} is not an exam workspace: {exc!r}") from exc
    if found != (task.id, lang):
        raise ValueError(f"{workspace} was prepared for {found[0]} in {found[1]}")
    if lang == "cobra4":
        home, prepared = tested_home(), facts.get("c4_home")
        if not isinstance(prepared, str) or Path(prepared).resolve() != home:
            raise ValueError(
                f"{workspace} was prepared for the cobra4 in {prepared}, "
                f"but EXAM_C4_HOME is {home}"
            )
    _check_port(task, port)
    return port


def make_solution(task: Task, workspace: Path, *, lang: str) -> Solution:
    """Return the solution of ``workspace`` in a new temporary directory.

    Only the solution file is taken from the workspace; the inputs are made
    afresh. The caller calls ``close`` on the result.
    """
    _check_lang(lang)
    port = _read_port(task, workspace, lang)
    directory = Path(tempfile.mkdtemp(prefix="exam-")).resolve()
    solution = Solution(lang, directory, port, temporary=True)
    try:
        _fill_fixtures(task, directory)
        source = workspace / SOLUTION_FILE[lang]
        if source.is_file():
            shutil.copyfile(source, directory / source.name)
        if lang == "cobra4":
            solution.confirm_cobra4()
    except BaseException:
        solution.close()
        raise
    return solution


def check_workspace(task: Task, workspace: Path, *, lang: str) -> CheckResult:
    """Check what was handed in, and leave no process or file behind.

    A checker that raises is a defect of the exam, not a verdict on the
    solution: it becomes a ``RuntimeError``.
    """
    solution = make_solution(task, workspace, lang=lang)
    try:
        reason = solution.missing()
        if reason:
            return CheckResult(False, (reason,))
        return load_checker(task).check(solution)
    except Exception as exc:
        raise RuntimeError(f"the checker of {task.id} failed: {exc!r}") from exc
    finally:
        solution.close()

"""Check, test and run every project that ``c4 init`` can create.

Each test creates the project in a temporary directory with the command line,
as a user does, and works in it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from cobra4.templates import TEMPLATES
from tests.programs import c4

NAME = "demo"


def _new_project(tmp_path: Path, template: str) -> Path:
    """Create a project from ``template`` and return its directory."""
    done = c4("init", NAME, "--template", template, cwd=tmp_path)
    assert done.status == 0, done.output
    return tmp_path / NAME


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

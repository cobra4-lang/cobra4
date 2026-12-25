"""Tests of the task descriptions, and of the packaging of the exam."""

import tomllib
from pathlib import Path

import pytest

from evals.harness.tasks import load_task, load_tasks
from tests.evals.conftest import UPPER_CHECK, write_task


def test_load_tasks_reads_meta_and_sorts(tmp_tasks):
    tasks = load_tasks(tmp_tasks)
    assert [task.id for task in tasks] == ["t00_upper", "t99_echo"]
    assert (tasks[0].title, tasks[0].kind, tasks[0].mode) == ("A task", "home", "batch")
    assert tasks[1].needs_port and tasks[1].directory == tmp_tasks / "t99_echo"
    assert load_task("t99_echo", tmp_tasks) == tasks[1]


@pytest.mark.parametrize("task_id", ["missing", "../tasks/t00_upper", ""])
def test_load_task_rejects_unknown_and_unsafe_ids(tmp_tasks, task_id):
    with pytest.raises(ValueError, match="task"):
        load_task(task_id, tmp_tasks)


@pytest.mark.parametrize("bad", [{"kind": "other"}, {"mode": "x"}, {"id": "other"}])
def test_load_task_rejects_bad_meta(tmp_path, bad):
    write_task(tmp_path, "t01_bad", UPPER_CHECK, **bad)
    with pytest.raises(ValueError, match="t01_bad"):
        load_task("t01_bad", tmp_path)


def test_evals_is_not_packaged():
    cfg = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    assert cfg["tool"]["setuptools"]["packages"]["find"]["include"] == ["cobra4*"]

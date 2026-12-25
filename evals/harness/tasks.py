"""Exam tasks on disk: their description and their checker module."""

from __future__ import annotations

import importlib.util
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

SOLUTION_FILE = {"cobra4": "solution.c4", "python": "solution.py"}
TASKS_ROOT: Path = Path(__file__).resolve().parents[1] / "tasks"

# An id is also a directory name, so nothing that could leave the root.
_ID = re.compile(r"[a-z0-9_]+")


@dataclass(frozen=True)
class Task:
    """One exam task, as described by its ``meta.toml``."""

    id: str
    title: str
    kind: str  # "home" | "control"
    mode: str  # "batch" | "daemon"
    needs_port: bool
    directory: Path


def load_tasks(root: Path | None = None) -> list[Task]:
    """Return every task under ``root``, sorted by id."""
    base = TASKS_ROOT if root is None else root
    return [
        load_task(meta.parent.name, base) for meta in sorted(base.glob("*/meta.toml"))
    ]


def load_task(task_id: str, root: Path | None = None) -> Task:
    """Return one task; raise ``ValueError`` when unknown or badly described."""
    base = TASKS_ROOT if root is None else root
    directory = base / task_id
    if not _ID.fullmatch(task_id) or not (directory / "meta.toml").is_file():
        raise ValueError(f"unknown task {task_id!r} in {base}")
    try:
        meta = tomllib.loads((directory / "meta.toml").read_text(encoding="utf-8"))
        task = Task(
            id=meta["id"],
            title=meta["title"],
            kind=meta["kind"],
            mode=meta["mode"],
            needs_port=meta["needs_port"],
            directory=directory,
        )
    except KeyError as exc:
        raise ValueError(f"task {task_id}: meta.toml lacks {exc}") from exc
    except ValueError as exc:
        raise ValueError(f"task {task_id}: bad meta.toml: {exc}") from exc
    valid = (
        task.id == task_id
        and isinstance(task.title, str)
        and task.kind in ("home", "control")
        and task.mode in ("batch", "daemon")
        and isinstance(task.needs_port, bool)
    )
    if not valid:
        raise ValueError(f"task {task_id}: meta.toml holds an invalid value: {meta}")
    return task


def load_checker(task: Task) -> ModuleType:
    """Import a fresh copy of the ``check.py`` of ``task``."""
    name = f"_exam_check_{task.id}"
    spec = importlib.util.spec_from_file_location(name, task.directory / "check.py")
    assert spec is not None and spec.loader is not None  # true for any .py path
    module = importlib.util.module_from_spec(spec)
    # Dataclasses look their module up in sys.modules while it is executed.
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module

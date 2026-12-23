"""Helpers for the tests of the exam tasks (``tests/evals``) only."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from evals.harness.expect import CheckResult
from evals.harness.tasks import SOLUTION_FILE, TASKS_ROOT, load_task
from evals.harness.web import free_port
from evals.harness.workspace import check_workspace


def reference_source(task_id: str, *, root: Path | None = None) -> str:
    """Return the reference solution of a task.

    References live beside the task root, in ``reference/<id>/solution.py``.
    """
    task = load_task(task_id, root)
    base = (TASKS_ROOT if root is None else root).parent / "reference"
    path = base / task.id / SOLUTION_FILE["python"]
    return path.read_text(encoding="utf-8")


def check_python_source(
    task_id: str, source: str, *, root: Path | None = None
) -> CheckResult:
    """Check Python source as if an examinee had handed it in."""
    task = load_task(task_id, root)
    facts = {
        "task": task.id,
        "lang": "python",
        "port": free_port() if task.needs_port else None,
    }
    with tempfile.TemporaryDirectory(prefix="exam-ws-") as name:
        workspace = Path(name)
        (workspace / "run.json").write_text(json.dumps(facts), encoding="utf-8")
        (workspace / SOLUTION_FILE["python"]).write_text(source, encoding="utf-8")
        return check_workspace(task, workspace, lang="python")

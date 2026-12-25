"""Settings of the exam harness, read from the environment at every call."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Set for every solution, by the harness and by the wrappers of a workspace.
# The harness reads standard output as UTF-8, so programs must write UTF-8;
# unbuffered output keeps what a daemon printed before it was stopped. The
# servers of an exam are local, and no proxy may stand in between; those that a
# cobra4 program starts must not be reachable from other machines.
SOLUTION_ENV = {
    "PYTHONIOENCODING": "utf-8",
    "PYTHONUNBUFFERED": "1",
    "NO_PROXY": "127.0.0.1,localhost",
    "COBRA4_HTTP_BIND": "127.0.0.1",
}


def python_exe() -> str:
    """Return the interpreter that runs solutions (``EXAM_PYTHON``)."""
    return os.environ.get("EXAM_PYTHON") or sys.executable


def c4_home() -> Path | None:
    """Return the directory of the cobra4 under test (``EXAM_C4_HOME``)."""
    value = os.environ.get("EXAM_C4_HOME")
    return Path(value).resolve() if value else None


def tested_home() -> Path:
    """Return ``c4_home()`` after making sure that it can be used.

    Without this check a program could run on another cobra4, or on none, and
    get a verdict that says nothing about it. The directory is visible to
    examinees, so it must not lead them to the checkers.
    """
    home = c4_home()
    if home is None:
        raise ValueError("set EXAM_C4_HOME to the directory of the cobra4 under test")
    if os.pathsep in str(home):
        raise ValueError(
            f"EXAM_C4_HOME: {home} contains {os.pathsep!r}, which separates the "
            "directories of PYTHONPATH; use another directory"
        )
    if not (home / "cobra4" / "cli.py").is_file():
        raise ValueError(f"EXAM_C4_HOME: there is no cobra4 package in {home}")
    if (home / "evals").exists():
        raise ValueError(
            f"EXAM_C4_HOME: {home} also contains the exam; point it at a directory "
            "that holds only the cobra4 package, such as an export of a checkout"
        )
    return home

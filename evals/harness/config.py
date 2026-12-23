"""Settings of the exam harness, read from the environment at every call."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Set for every solution, by the harness and by the wrappers of a workspace.
# The harness reads standard output as UTF-8, so programs must write UTF-8;
# unbuffered output keeps what a daemon printed before it was stopped.
SOLUTION_ENV = {"PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}


def python_exe() -> str:
    """Return the interpreter that runs solutions (``EXAM_PYTHON``)."""
    return os.environ.get("EXAM_PYTHON") or sys.executable


def c4_home() -> Path | None:
    """Return the checkout whose cobra4 is tested (``EXAM_C4_HOME``)."""
    value = os.environ.get("EXAM_C4_HOME")
    return Path(value).resolve() if value else None

"""Tests for output that holds a character its encoding cannot write.

On Windows the output of `c4` is encoded with the system code page when it goes
to a file or a pipe. These tests give the child process a legacy encoding on
every system, so that they check the same thing on Linux and macOS too.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _run_c4(
    args: list[str], cwd: Path, encoding: str = "cp1252", stdin: bytes = b""
) -> subprocess.CompletedProcess[bytes]:
    """Run `c4` with ``args`` and capture its output as bytes; feed it ``stdin``.

    ``encoding`` is the value of PYTHONIOENCODING: an encoding, with an error
    handler after a colon if one is wanted. The UTF-8 mode of Python is switched
    off, so that the machine's own settings cannot hide a failure.
    """
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = encoding
    env["PYTHONUTF8"] = "0"
    return subprocess.run(
        [sys.executable, "-m", "cobra4.cli", *args],
        cwd=cwd,
        env=env,
        input=stdin,
        capture_output=True,
        timeout=60,
    )


# ---------- program text on standard output ----------

# An ASCII program whose task is not a call: the generator says so in a comment.
ASCII_PROGRAM = """workflow w {
    a = task 5
}
print("plain")
"""


@pytest.mark.parametrize("encoding", ["cp1252", "cp437"])
def test_generated_code_of_an_ascii_program_is_ascii(
    tmp_path: Path, encoding: str
) -> None:
    """The generator adds no other character, so any encoding can carry it.

    Python reads source as UTF-8, and the output of a legacy encoding is a file
    it can read only when it is pure ASCII.
    """
    source = tmp_path / "p.c4"
    source.write_text(ASCII_PROGRAM, encoding="utf-8")
    proc = _run_c4(["build", source.name], tmp_path, encoding)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith(b"# generated from p.c4 by cobra4")
    assert b"# task 'a' must be" in proc.stdout

    # Save the bytes as a shell would, and compare the program with `c4 run`.
    saved = tmp_path / "saved.py"
    saved.write_bytes(proc.stdout)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    plain = subprocess.run(
        [sys.executable, str(saved)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        timeout=60,
    )
    assert plain.returncode == 0, plain.stderr
    run = _run_c4(["run", source.name], tmp_path, encoding)
    assert run.returncode == 0, run.stderr
    assert plain.stdout == run.stdout
    assert b"plain" in plain.stdout
    assert proc.stdout.isascii()

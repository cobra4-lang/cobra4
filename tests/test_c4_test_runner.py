"""Regression tests for the native `c4 test` runner."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from collections.abc import Sequence
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _run_c4_test(
    tmp_path: Path,
    src: str,
    command: Sequence[str] = ("-m", "cobra4.cli", "test", "-v"),
) -> subprocess.CompletedProcess:
    """Run a test file made of ``src``; ``command`` holds the options of Python."""
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_sample.c4").write_text(
        textwrap.dedent(src).lstrip(), encoding="utf-8"
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, *command],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_c4_test_isolates_module_state_between_tests(tmp_path: Path) -> None:
    proc = _run_c4_test(
        tmp_path,
        """
        use cobra4.stdlib.test as t
        state = []

        fn test_a_mutates() {
            state.append(1)
        }

        fn test_b_expects_clean() {
            t.assert_eq(len(state), 0)
        }
        """,
    )

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "2 passed, 0 failed" in proc.stdout


def test_c4_test_fails_when_teardown_fails(tmp_path: Path) -> None:
    proc = _run_c4_test(
        tmp_path,
        """
        use cobra4.stdlib.test as t

        fn teardown() {
            t.fail("cleanup failed")
        }

        fn test_ok() {
            t.assert_true(True)
        }
        """,
    )

    assert proc.returncode == 1
    assert "teardown AssertionFailed: cleanup failed" in proc.stdout
    assert "0 passed, 1 failed" in proc.stdout


def test_c4_test_failure_traceback_uses_cobra4_source_lines(tmp_path: Path) -> None:
    proc = _run_c4_test(
        tmp_path,
        """
        use cobra4.stdlib.test as t

        fn test_failure() {
            t.assert_eq(1, 2)
        }
        """,
    )

    assert proc.returncode == 1
    assert 'test_sample.c4", line 4' in proc.stdout
    assert "t.assert_eq(1, 2)" in proc.stdout
    assert "line 27" not in proc.stdout


# Runs `c4 test -v` after making the header of every generated module longer by
# the number of lines in its argument. The cache of compiled modules is left out:
# it must neither hide the longer header nor keep it for other processes. A name
# that does not exist here would make its assignment useless and the test pass for
# nothing, so every name is checked first.
_TEST_WITH_LONGER_HEADER = """\
import sys
from cobra4 import cache_key, cli, codegen

for module, name in (
    (cache_key, "load_code"),
    (cache_key, "store_code"),
    (codegen, "_RUNTIME_IMPORT"),
):
    if not hasattr(module, name):
        # Not status 1, which is what a failed test gives and the caller expects.
        sys.stderr.write(f"{module.__name__} has no {name}\\n")
        sys.exit(3)
cache_key.load_code = lambda *_args: None
cache_key.store_code = lambda *_args: None
codegen._RUNTIME_IMPORT = "# more\\n" * int(sys.argv[1]) + codegen._RUNTIME_IMPORT
sys.exit(cli.main(["test", "-v"]))
"""


@pytest.mark.parametrize("extra_lines", [0, 1, 2, 9])
def test_c4_test_failure_shows_only_the_frames_of_the_test_file(
    tmp_path: Path, extra_lines: int
) -> None:
    """The frames of the runner and of the `test` module never reach the user.

    The number a frame of the `test` module would show is a line of generated
    Python, so what it points at changes with the header of that code. The
    result must not depend on it.
    """
    proc = _run_c4_test(
        tmp_path,
        """
        use cobra4.stdlib.test as t

        fn test_failure() {
            t.assert_eq(1, 2)
        }
        """,
        command=["-c", _TEST_WITH_LONGER_HEADER, str(extra_lines)],
    )

    assert proc.returncode == 1, proc.stderr
    frames = [line for line in proc.stdout.splitlines() if 'File "' in line]
    assert len(frames) == 1, proc.stdout
    assert 'test_sample.c4", line 4, in test_failure' in frames[0]
    assert "t.assert_eq(1, 2)" in proc.stdout


def test_c4_test_unknown_plugin_is_compile_failure(tmp_path: Path) -> None:
    proc = _run_c4_test(
        tmp_path,
        """
        lang use nope
        fn test_never_runs() = 1
        """,
    )

    assert proc.returncode == 1
    assert "test_sample.c4::<compile>" in proc.stdout
    assert "unknown language plugin 'nope'" in proc.stdout
    assert "Traceback" not in proc.stdout

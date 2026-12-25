"""Tests of the rules in ``tests/conftest.py``: who takes part, and no skips.

Each test starts a separate pytest in a small project that has this suite's own
``conftest.py`` and pytest settings. What is tested is how a session ends and
what it prints.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
# The name of this system in the markers.
HERE = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")

PASSES = "def test_passes():\n    pass\n"
# Every way pytest has to leave a test out, or to accept that it fails.
SKIPS = {
    "skip in a test": 'def test_x():\n    pytest.skip("the reason")\n',
    "skip marker": '@pytest.mark.skip(reason="the reason")\ndef test_x():\n    pass\n',
    "skipif marker": (
        '@pytest.mark.skipif(True, reason="the reason")\ndef test_x():\n    pass\n'
    ),
    "skip in a fixture": (
        '@pytest.fixture\ndef thing():\n    pytest.skip("the reason")\n\n\n'
        "def test_x(thing):\n    pass\n"
    ),
    "missing package": (
        'pytest.importorskip("no_such_package_at_all", reason="the reason")\n'
    ),
    "expected failure": (
        '@pytest.mark.xfail(reason="the reason")\ndef test_x():\n    assert False\n'
    ),
    "unexpected success": (
        '@pytest.mark.xfail(reason="the reason")\ndef test_x():\n    pass\n'
    ),
}


def run_session(
    root: Path, files: dict[str, str], *options: str, **settings: str
) -> tuple[int, str]:
    """Run pytest on ``files`` with the rules of this suite.

    Return its status and what it printed. The caller's own options for pytest,
    and the exam the caller may have set up, are left out.
    """
    tests = root / "tests"
    tests.mkdir()
    shutil.copy(REPO / "pyproject.toml", root)
    shutil.copy(REPO / "tests" / "conftest.py", tests)
    for name, text in files.items():
        (tests / name).write_text(f"import pytest\n\n\n{text}", encoding="utf-8")
    own = {"PYTEST_ADDOPTS", "PYTEST_PLUGINS", "FORCE_COLOR", "EXAM_C4_HOME"}
    env = {name: value for name, value in os.environ.items() if name not in own}
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *options],
        cwd=root,
        env={**env, "PY_COLORS": "0", "PYTHONIOENCODING": "utf-8", **settings},
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    return done.returncode, done.stdout + done.stderr


# ---------- --forbid-skips ----------


@pytest.mark.parametrize("kind", SKIPS)
def test_a_skip_fails_the_session_only_when_forbidden(tmp_path: Path, kind) -> None:
    """The same project succeeds without the option and fails with it."""
    files = {"test_a.py": PASSES, "test_b.py": SKIPS[kind]}
    (tmp_path / "allowed").mkdir()
    status, text = run_session(tmp_path / "allowed", files)
    assert status == 0, text
    assert "forbid" not in text

    (tmp_path / "forbidden").mkdir()
    status, text = run_session(tmp_path / "forbidden", files, "--forbid-skips")
    assert status == 1, text
    _before, _title, listed = text.partition("forbidden by --forbid-skips")
    assert "tests/test_b.py" in listed and "the reason" in listed, text
    assert "test_a.py" not in listed


def test_a_session_of_skips_alone_fails_too(tmp_path: Path) -> None:
    """Without any other test pytest has a status of its own for this."""
    files = {"test_b.py": SKIPS["missing package"]}
    status, text = run_session(tmp_path, files, "--forbid-skips")
    assert status == 1, text


def test_a_complete_session_passes_with_skips_forbidden(tmp_path: Path) -> None:
    """The option says nothing when there is nothing to say."""
    status, text = run_session(tmp_path, {"test_a.py": PASSES}, "--forbid-skips")
    assert status == 0, text
    assert "forbid" not in text and "deselected" not in text


# ---------- Tests for some systems only ----------


def only_on(*systems: str, name: str = "test_x") -> str:
    """Return the source of a test that is marked for ``systems``."""
    names = ", ".join(repr(system) for system in systems)
    return (
        f'@pytest.mark.only_on({names}, reason="the reason")\ndef {name}():\n    pass\n'
    )


def test_tests_of_other_systems_are_deselected_and_counted(tmp_path: Path) -> None:
    """They are no skips, and one line names the systems they are for."""
    systems = ["windows", "linux", "macos"]
    others = [system for system in systems if system != HERE]
    files = {f"test_{name}.py": only_on(name) for name in systems}
    files["test_everywhere.py"] = only_on(*systems)
    files["test_elsewhere.py"] = only_on(*others)
    status, text = run_session(tmp_path, files, "--forbid-skips")
    assert status == 0, text
    assert "2 passed, 3 deselected" in text
    (line,) = [ln for ln in text.splitlines() if ln.startswith("tests deselected:")]
    for expected in [*others, " and ".join(others)]:
        assert f"1 only on {expected}, and this is {HERE}" in line


@pytest.mark.parametrize(
    "marker",
    [
        "only_on('window', reason='the reason')",
        "only_on(reason='the reason')",
        "only_on('windows', 'linux', 'macos')",
        "only_on('windows', 'linux', 'macos', reason='')",
        "only_for('windows', reason='the reason')",
    ],
)
def test_a_marker_with_a_mistake_is_an_error(tmp_path: Path, marker: str) -> None:
    """A misspelt marker must not run a test everywhere, nor nowhere."""
    source = f"@pytest.mark.{marker}\ndef test_x():\n    pass\n"
    status, text = run_session(tmp_path, {"test_a.py": PASSES, "test_b.py": source})
    assert status not in (0, 1), text
    assert "only_" in text and "passed" not in text


def test_the_recorded_exam_needs_its_cobra4(tmp_path: Path) -> None:
    """Without the variable the test is left out, with it the test runs."""
    source = "@pytest.mark.recorded_cobra4\ndef test_x():\n    pass\n"
    files = {"test_a.py": PASSES, "test_b.py": source}
    (tmp_path / "without").mkdir()
    status, text = run_session(tmp_path / "without", files, "--forbid-skips")
    assert status == 0, text
    assert "1 passed, 1 deselected" in text
    assert "EXAM_C4_HOME is not set" in text

    (tmp_path / "with").mkdir()
    status, text = run_session(tmp_path / "with", files, EXAM_C4_HOME=str(tmp_path))
    assert status == 0, text
    assert "2 passed" in text and "deselected" not in text

"""Tests of how pytest collects contracts, and of the option for installed packages.

Each test starts a separate pytest, because what is tested is how a session
starts and what it prints.
"""

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def collect(site: Path, *options: str) -> subprocess.CompletedProcess:
    """Collect this file in a new session with ``site`` on the path."""
    env = {**os.environ, "PYTHONPATH": str(site), "PYTHONIOENCODING": "utf-8"}
    command = [sys.executable, "-m", "pytest", "tests/contract/test_collection.py"]
    command += ["--collect-only", "-p", "no:cacheprovider", *options]
    return subprocess.run(
        command,
        cwd=REPO,
        env=env,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )


def test_the_source_tree_is_refused_when_an_installed_package_is_required():
    """The option stops the session at once and says which package was found."""
    done = collect(REPO, "--contract-require-installed")
    text = done.stdout + done.stderr
    assert done.returncode == 4, text
    assert "inside the repository" in text
    assert "contract suite uses cobra4 from" in text


def test_an_installed_package_is_accepted(tmp_path):
    """A package outside the repository satisfies the option and is named."""
    package = tmp_path / "site" / "cobra4"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    done = collect(package.parent, "--contract-require-installed")
    text = done.stdout + done.stderr
    assert done.returncode == 0, text
    assert str(package.resolve()) in text


def test_a_malformed_contract_stops_the_collection(tmp_path):
    """pytest reports a bad contract as a collection error with its reason."""
    suite = tmp_path / "contract"
    suite.mkdir()
    # A copy of the plugin next to a bad and a failing contract: the suite of
    # the repository itself is never touched.
    for name in ("conftest.py", "runner.py"):
        source = Path(__file__).with_name(name).read_text(encoding="utf-8")
        (suite / name).write_text(source, encoding="utf-8")
    (suite / "__init__.py").write_text("", encoding="utf-8")
    (suite / "bad.c4").write_text("#: row S3\n#: colour red\n", encoding="utf-8")
    (suite / "wrong.c4").write_text(
        "#: row S3\n#: stdout\n#| 2\nprint(1)\n", encoding="utf-8"
    )

    def run_pytest(*arguments: str) -> tuple[int, str]:
        """Run pytest on the copied suite; return its status and its text."""
        done = subprocess.run(
            [sys.executable, "-m", "pytest", *arguments, "-p", "no:cacheprovider"],
            cwd=tmp_path,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        return done.returncode, done.stdout + done.stderr

    status, text = run_pytest("contract")
    assert status == 2, text
    assert "unknown directive 'colour'" in text
    assert "Traceback" not in text

    status, text = run_pytest("contract/wrong.c4")
    assert status == 1, text
    assert "wrong.c4::wrong.c4" in text
    assert "expected this standard output" in text
    assert "Traceback" not in text

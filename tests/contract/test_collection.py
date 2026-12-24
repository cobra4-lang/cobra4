"""Tests of how pytest collects contracts, and of the option for installed packages.

Each test starts a separate pytest, because what is tested is how a session
starts and what it prints.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.contract.rows import contract_rows
from tests.contract.runner import ContractError

REPO = Path(__file__).resolve().parents[2]


def session_env(**settings: str) -> dict[str, str]:
    """Return the environment of a new session: the caller's, and ``settings``.

    What a developer sets for pytest itself is left out. More options or colours
    would change the text that the tests below read.
    """
    own = {"PYTEST_ADDOPTS", "PYTEST_PLUGINS", "FORCE_COLOR"}
    env = {name: value for name, value in os.environ.items() if name not in own}
    return {**env, "PY_COLORS": "0", "PYTHONIOENCODING": "utf-8", **settings}


def collect(site: Path, *options: str) -> subprocess.CompletedProcess:
    """Collect this file in a new session with ``site`` on the path."""
    command = [sys.executable, "-m", "pytest", "tests/contract/test_collection.py"]
    command += ["--collect-only", "-p", "no:cacheprovider", *options]
    return subprocess.run(
        command,
        cwd=REPO,
        env=session_env(PYTHONPATH=str(site)),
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
    (package / "cli.py").write_text("", encoding="utf-8")
    done = collect(package.parent, "--contract-require-installed")
    text = done.stdout + done.stderr
    assert done.returncode == 0, text
    assert str(package.resolve()) in text


def copy_suite(root: Path, contracts: dict[str, str]) -> Path:
    """Write a project at ``root`` with this suite's code and other contracts.

    The suite of the repository itself is never touched. The names in
    ``contracts`` are relative to the copied suite, which is returned.
    """
    suite = root / "tests" / "contract"
    suite.mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\ntestpaths = ["tests"]\naddopts = "-q"\n',
        encoding="utf-8",
    )
    (suite.parent / "__init__.py").write_text("", encoding="utf-8")
    # The runner takes the environment of a program from tests/programs.py.
    for name in ("__init__.py", "conftest.py", "runner.py", "../programs.py"):
        source = (Path(__file__).parent / name).read_text(encoding="utf-8")
        (suite / name).write_text(source, encoding="utf-8")
    for name, text in contracts.items():
        (suite / name).parent.mkdir(parents=True, exist_ok=True)
        (suite / name).write_text(text, encoding="utf-8")
    return suite


def run_pytest(root: Path, *arguments: str, **env: str) -> tuple[int, str]:
    """Run pytest in the project at ``root``; return its status and its text."""
    done = subprocess.run(
        [sys.executable, "-m", "pytest", *arguments, "-p", "no:cacheprovider"],
        cwd=root,
        env=session_env(**env),
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    return done.returncode, done.stdout + done.stderr


HOLDS = "#: row S3\n#: stdout\n#| 1\nprint(1)\n"
WRONG = "#: row S3\n#: stdout\n#| 2\nprint(1)\n"


def test_a_malformed_contract_stops_the_collection(tmp_path):
    """pytest reports a bad contract as a collection error with its reason."""
    bad = "#: row S3\n#: colour red\n"
    copy_suite(tmp_path, {"core/bad.c4": bad, "core/wrong.c4": WRONG})

    status, text = run_pytest(tmp_path, "tests/contract")
    assert status == 2, text
    assert "unknown directive 'colour'" in text
    assert "Traceback" not in text

    status, text = run_pytest(tmp_path, "tests/contract/core/wrong.c4")
    assert status == 1, text
    assert "core/wrong.c4::core/wrong.c4" in text
    assert "expected this standard output" in text
    assert "Traceback" not in text


def write_cobra4(site: Path, cli: str) -> str:
    """Write a cobra4 at ``site`` whose command line is ``cli``.

    First on the path, it is found also where a real cobra4 is installed. The
    result is the value of ``PYTHONPATH`` that does so.
    """
    package = site / "cobra4"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "cli.py").write_text(cli, encoding="utf-8")
    return str(site)


def test_a_failing_exit_needs_evidence_that_is_not_empty(tmp_path):
    """A crash at the start prints nothing, so an empty output is no evidence."""
    # Collecting runs no contract: a cobra4 that can be imported is enough.
    settings = {"PYTHONPATH": write_cobra4(tmp_path / "site", "")}
    fails = "#: row C6\nraise ValueError('boom')\n#: exit 1\n"
    project = tmp_path / "refused"
    copy_suite(project, {"core/empty.c4": f"{fails}#: stdout\n"})
    status, text = run_pytest(project, "--collect-only", **settings)
    assert status == 2, text
    assert "empty.c4:3: " in text
    assert "that is not empty" in text

    project = tmp_path / "accepted"
    accepted = {
        "core/printed.c4": f"{fails}#: stdout\n#| out\n",
        "core/explained.c4": f"{fails}#: stderr-has boom\n",
        # The empty output is still compared; it is only no evidence alone.
        "core/both.c4": f"{fails}#: stdout\n#: stderr-has boom\n",
    }
    copy_suite(project, accepted)
    status, text = run_pytest(project, "--collect-only", **settings)
    assert status == 0, text
    assert all(f"{name}::{name}" in text for name in accepted), text


@pytest.mark.parametrize(
    "name",
    [
        "build/wrong.c4",
        "dist/wrong.c4",
        "venv/wrong.c4",
        "node_modules/wrong.c4",
        ".hidden/wrong.c4",
        "core/build/wrong.c4",
        "core/wrong.C4",
        "core/Wrong.c4",
        "wrong.c4",
    ],
)
def test_a_contract_out_of_place_is_an_error(tmp_path, name):
    """A contract pytest would skip fails the session and covers no row."""
    suite = copy_suite(tmp_path, {"core/holds.c4": HOLDS, name: WRONG})
    status, text = run_pytest(tmp_path, "tests/contract")
    assert status == 4, text
    assert f"not a place for a contract: {name};" in text
    with pytest.raises(ContractError, match="not a place for a contract"):
        contract_rows(suite)


def test_the_contracts_counted_are_the_contracts_collected():
    """The files that cover rows are exactly those pytest runs."""
    status, text = run_pytest(REPO, "tests/contract", "--collect-only")
    assert status == 0, text
    prefix = "tests/contract/"
    collected = [
        line.split("::")[0].removeprefix(prefix)
        for line in text.splitlines()
        if line.startswith(prefix) and ".c4::" in line
    ]
    counted = {file for files in contract_rows().values() for file in files}
    assert sorted(collected) == sorted(counted)


@pytest.mark.parametrize("arguments", [(), ("tests/contract",)])
def test_the_cobra4_is_named_once_however_the_suite_is_started(tmp_path, arguments):
    """A run of the whole suite says which cobra4 it used, like any other."""
    copy_suite(tmp_path, {"core/holds.c4": HOLDS})
    status, text = run_pytest(tmp_path, *arguments)
    assert status == 0, text
    assert text.count("contract suite uses cobra4 from") == 1


@pytest.mark.parametrize("arguments", [(), ("tests/contract",)])
def test_a_session_without_cobra4_stops(tmp_path, arguments):
    """A contract that expects a failure cannot hold because cobra4 is missing."""
    fails = "#: row C6\n#: exit 1\n#: stderr-has Error\nraise ValueError()\n"
    copy_suite(tmp_path, {"core/fails.c4": fails})
    # First on the path, this package makes the import fail also where a real
    # cobra4 is installed.
    broken = tmp_path / "site" / "cobra4"
    broken.mkdir(parents=True)
    (broken / "__init__.py").write_text("raise ImportError\n", encoding="utf-8")
    status, text = run_pytest(tmp_path, *arguments, PYTHONPATH=str(broken.parent))
    assert status == 4, text
    assert "the contracts have no cobra4 to run" in text
    assert "passed" not in text


@pytest.mark.parametrize("arguments", [(), ("tests/contract",)])
def test_the_suite_stops_when_the_command_line_cannot_load(tmp_path, arguments):
    """A package whose dependencies are missing runs no contract, like no package."""
    # This contract would hold only because the command line is broken.
    fails = "#: row C6\n#: exit 1\n#: stderr-has ImportError\nraise ValueError()\n"
    copy_suite(tmp_path, {"core/fails.c4": fails, "core/holds.c4": HOLDS})
    broken = write_cobra4(tmp_path / "site", 'raise ImportError("no parser here")\n')
    status, text = run_pytest(tmp_path, *arguments, PYTHONPATH=broken)
    assert status == 4, text
    assert text.count("the contracts have no cobra4 to run") == 1
    assert "ImportError: no parser here" in text
    assert "Traceback" not in text
    assert not any(word in text for word in ("passed", "failed", ".c4"))

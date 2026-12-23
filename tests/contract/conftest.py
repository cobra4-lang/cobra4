"""Make every contract file (``*.c4``) below this directory a pytest test.

The option ``--contract-require-installed`` makes sure that the suite tests an
installed cobra4 and not the source tree. pytest knows it when this directory
is named on its command line: ``python -m pytest tests/contract``.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from .runner import (
    Contract,
    ContractError,
    contract_files,
    find_cobra4,
    is_contract,
    parse_contract,
    run_contract,
)

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


class ContractFailure(Exception):
    """A contract that does not hold; its arguments are the sentences."""


class ContractFile(pytest.File):
    """A ``.c4`` file: pytest sees one test in it."""

    def collect(self):
        """Parse the file and yield its only test, named by its relative path."""
        contract = parse_contract(self.path)
        name = self.path.resolve().relative_to(HERE).as_posix()
        yield ContractItem.from_parent(self, name=name, contract=contract)

    def repr_failure(self, excinfo):
        """Show a mistake in the format as one line, without Python's traceback."""
        if isinstance(excinfo.value, ContractError):
            return str(excinfo.value)
        return super().repr_failure(excinfo)


class ContractItem(pytest.Item):
    """The test that runs one contract."""

    def __init__(self, *, contract: Contract, **kwargs):
        """Keep the parsed contract next to what pytest needs."""
        super().__init__(**kwargs)
        self.contract = contract

    def runtest(self) -> None:
        """Run the program in a fresh directory and fail with what did not hold."""
        # On Windows a file can stay locked for a moment after its process was
        # stopped; that must not turn the result of the contract into an error.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as workdir:
            failed = run_contract(self.contract, Path(workdir))
        if failed:
            raise ContractFailure(*failed)

    def repr_failure(self, excinfo, style=None):
        """Show the sentences instead of Python's traceback."""
        if isinstance(excinfo.value, ContractFailure):
            return "\n".join([str(self.path), *excinfo.value.args])
        return super().repr_failure(excinfo, style)

    def reportinfo(self):
        """Tell pytest where the test is and how to call it in a report."""
        return self.path, 0, self.name


def pytest_collect_file(file_path: Path, parent):
    """Collect contract files; pytest itself knows only Python files."""
    if is_contract(file_path.resolve().relative_to(HERE)):
        return ContractFile.from_parent(parent, path=file_path)
    return None


def pytest_collection_finish() -> None:
    """Stop before any test runs when a contract is where pytest does not look."""
    try:
        contract_files(HERE)
    except ContractError as error:
        raise pytest.UsageError(f"{HERE.name}: {error}") from None


def pytest_addoption(parser) -> None:
    """Add the option that insists on an installed package."""
    parser.addoption(
        "--contract-require-installed",
        action="store_true",
        help="fail at once unless contracts run a cobra4 from outside the repository",
    )


@pytest.hookimpl(wrapper=True)
def pytest_sessionstart(session):
    """Print which cobra4 the contracts run, and refuse the source tree if asked.

    pytest has a hook for header lines, but it leaves the header out under
    ``-q``, which this project always sets. The line is therefore written here,
    after pytest's own header when there is one.
    """
    result = yield
    package = find_cobra4()
    found = str(package) if package else "nowhere: it cannot be imported"
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    if reporter is not None:
        reporter.write_line(f"contract suite uses cobra4 from {found}")
    if not session.config.getoption("--contract-require-installed"):
        return result
    if package is None:
        raise pytest.UsageError(
            "--contract-require-installed: no cobra4 can be imported"
        )
    if package.is_relative_to(REPO):
        raise pytest.UsageError(
            f"--contract-require-installed: {package} is inside the repository; "
            "install the package in an environment outside of it and unset PYTHONPATH"
        )
    return result

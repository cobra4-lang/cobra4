"""Rules of a test session: which tests belong to it, and that none is skipped.

A test that exists for some systems only says so with a marker::

    @pytest.mark.only_on("windows", reason="only Windows has junctions")

Elsewhere it is deselected and not skipped, because it could never run there.
The end of the session says how many tests were left out like this. A test that
could run but lacks something, such as a package, is made to run instead.

With ``--forbid-skips`` any test that is skipped, or expected to fail, fails the
session. So a complete run cannot hide a test that did nothing.
"""

from __future__ import annotations

import os
import sys
from collections import Counter

import pytest

# The systems a test can be for: the start of `sys.platform` and the name used
# in the marker.
SYSTEMS = {"win32": "windows", "linux": "linux", "darwin": "macos"}

# How many tests were left out, by the sentence that says why.
LEFT_OUT = pytest.StashKey[Counter[str]]()


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add the option that turns a skipped test into a failure."""
    parser.addoption(
        "--forbid-skips",
        action="store_true",
        help="fail the session when a test is skipped or expected to fail",
    )


def pytest_configure(config: pytest.Config) -> None:
    """Register the markers, and the watch for skips when it is asked for."""
    config.addinivalue_line(
        "markers",
        "only_on(*systems, reason): the test exists only for these systems "
        f"({', '.join(SYSTEMS.values())}) and is deselected on any other",
    )
    config.addinivalue_line(
        "markers",
        "recorded_cobra4: the test needs the cobra4 a recorded exam was taken "
        "with, and is deselected unless EXAM_C4_HOME names its directory",
    )
    if config.getoption("--forbid-skips"):
        config.pluginmanager.register(_SkipWatch(), "forbid-skips")


# ---------- Tests that do not belong to this session ----------


def _current_system() -> str:
    """Return the name of this system as the marker spells it."""
    for start, name in SYSTEMS.items():
        if sys.platform.startswith(start):
            return name
    return sys.platform


def _systems_of(mark: pytest.Mark, nodeid: str) -> tuple[str, ...]:
    """Return the systems of an ``only_on`` marker, after checking its form.

    A misspelt system would otherwise leave the test out on every system.
    """
    unknown = [name for name in mark.args if name not in SYSTEMS.values()]
    if unknown or not mark.args:
        raise pytest.UsageError(
            f"{nodeid}: only_on takes one or more of "
            f"{', '.join(SYSTEMS.values())}, not {unknown or 'nothing'}"
        )
    if set(mark.kwargs) != {"reason"} or not mark.kwargs["reason"]:
        raise pytest.UsageError(f"{nodeid}: only_on needs a reason, and only that")
    return mark.args


def _why_left_out(item: pytest.Item) -> str | None:
    """Say why a test is not part of this session, or ``None`` when it is."""
    system = _current_system()
    # Every marker is checked, also after one that already leaves the test out.
    needed = [_systems_of(mark, item.nodeid) for mark in item.iter_markers("only_on")]
    for systems in needed:
        if system not in systems:
            return f"only on {' and '.join(systems)}, and this is {system}"
    if item.get_closest_marker("recorded_cobra4") and not os.environ.get(
        "EXAM_C4_HOME"
    ):
        return "for the cobra4 of a recorded exam, and EXAM_C4_HOME is not set"
    return None


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """Deselect what does not belong here, last, after the choices of the caller."""
    kept, left_out, reasons = [], [], Counter()
    for item in items:
        reason = _why_left_out(item)
        if reason is None:
            kept.append(item)
        else:
            left_out.append(item)
            reasons[reason] += 1
    config.stash[LEFT_OUT] = reasons
    if left_out:
        config.hook.pytest_deselected(items=left_out)
        items[:] = kept


def pytest_terminal_summary(
    terminalreporter: pytest.TerminalReporter, config: pytest.Config
) -> None:
    """Print one line about the tests that were left out, if there are any."""
    reasons = config.stash.get(LEFT_OUT, None)
    if reasons:
        parts = [f"{count} {reason}" for reason, count in sorted(reasons.items())]
        terminalreporter.write_line(f"tests deselected: {'; '.join(parts)}")


# ---------- No skipped test ----------


class _SkipWatch:
    """Remembers the tests that were skipped and fails the session for them."""

    def __init__(self) -> None:
        """Start with none."""
        self.found: list[str] = []

    def _look_at(self, report: pytest.TestReport | pytest.CollectReport) -> None:
        """Remember a report of a skip, or of a test that is expected to fail."""
        if hasattr(report, "wasxfail"):
            reason = f"expected to fail: {report.wasxfail or 'no reason given'}"
        elif report.skipped:
            # For a skip pytest keeps the file, the line and the reason.
            details = report.longrepr
            reason = details[2] if isinstance(details, tuple) else str(details)
        else:
            return
        self.found.append(f"{report.nodeid}: {reason}")

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        """Look at the result of a test."""
        self._look_at(report)

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        """Look at a collected file: a skip there leaves out all of its tests."""
        self._look_at(report)

    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        """Turn success into failure; any worse status stays as it is."""
        harmless = (pytest.ExitCode.OK, pytest.ExitCode.NO_TESTS_COLLECTED)
        if self.found and session.exitstatus in harmless:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED

    def pytest_terminal_summary(
        self, terminalreporter: pytest.TerminalReporter
    ) -> None:
        """List the tests that were skipped."""
        if self.found:
            terminalreporter.section("skipped tests, forbidden by --forbid-skips")
            for line in self.found:
                terminalreporter.write_line(line)

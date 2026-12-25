"""Print how many blocks of the documentation work at the end of a session."""

from __future__ import annotations

from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
# Marks a session that runs the tests of the documentation's blocks.
CHECKED = pytest.StashKey[bool]()


def pytest_collection_finish(session) -> None:
    """Remember whether the blocks are part of this session."""
    session.config.stash[CHECKED] = not session.config.option.collectonly and any(
        item.path == HERE / "test_blocks.py" for item in session.items
    )


def pytest_terminal_summary(terminalreporter, config) -> None:
    """Print the counts; the blocks were checked by the tests before."""
    if config.stash.get(CHECKED, False):
        # Imported late: other sessions do not need the checker.
        from tests.docs.checking import documentation

        terminalreporter.write_line(documentation().summary())

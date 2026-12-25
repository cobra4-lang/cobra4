"""Check every cobra4 block of the documentation, one test for each.

A test is named ``PATH#N``, the N-th cobra4 block of the file. README.md in this
directory says what to do when one of these tests fails.
"""

import pytest

from tests.docs.checking import documentation


def fail_with(problem: str | None) -> None:
    """Fail with the text of ``problem`` in full, or do nothing without one."""
    if problem:
        pytest.fail(problem, pytrace=False)


@pytest.mark.parametrize(
    "block", [pytest.param(b, id=b.key) for b in documentation().blocks]
)
def test_block(block):
    """The block works, or it is listed with this text as failing."""
    fail_with(documentation().block_problem(block))


def test_every_source_can_be_read():
    """No file, fence, marker or include was left out."""
    fail_with("\n".join(documentation().mistakes))


def test_the_list_names_only_blocks_that_exist():
    """An entry leaves the list together with its block."""
    fail_with("\n".join(documentation().list_problems()))


def test_the_number_of_unproven_blocks_is_written_down():
    """Fragments and failing blocks may only get fewer, and visibly so."""
    fail_with(documentation().count_problem())


def test_the_number_of_blocks_with_warnings_is_written_down():
    """An example the checker warns about may be wrong, so none is added."""
    fail_with(documentation().warnings_problem())

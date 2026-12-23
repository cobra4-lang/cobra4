"""Tests of the end of a process and of all its descendants."""

import os
import sys
import time

import pytest

from evals.harness.process_tree import ProcessTree

# The program starts a child that appends to a file for ever, then goes on
# for the given time.
_TICKER = """\
import time
while True:
    with open("ticks.txt", "a", encoding="utf-8") as stream:
        stream.write("x")
    time.sleep(0.05)
"""
_PARENT = """\
import subprocess, sys, time
subprocess.Popen([sys.executable, "-c", {ticker!r}])
time.sleep({seconds})
"""


@pytest.mark.parametrize(("seconds", "returncode"), [(1.5, 0), (30, None)])
def test_finish_ends_every_descendant(tmp_path, seconds, returncode):
    source = _PARENT.format(ticker=_TICKER, seconds=seconds)
    command = [sys.executable, "-c", source]
    tree = ProcessTree(command, tmp_path, dict(os.environ))
    try:
        assert tree.wait(3) == (returncode is not None)
    finally:
        outcome = tree.finish()
    assert outcome.returncode == returncode
    ticks = tmp_path / "ticks.txt"
    size = ticks.stat().st_size
    time.sleep(0.4)
    assert size > 0 and ticks.stat().st_size == size

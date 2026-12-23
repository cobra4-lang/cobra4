"""Tests of the end of a process and of all its descendants."""

import os
import sys
import time

import pytest

from evals.harness.process_tree import ProcessTree
from tests.evals.conftest import wait_until

# The program starts a child that appends to a file for ever. Once the child
# has begun, the program goes on for the given time.
_TICKER = """\
import time
while True:
    with open("ticks.txt", "a", encoding="utf-8") as stream:
        stream.write("x")
    time.sleep(0.05)
"""
_PARENT = """\
import os, subprocess, sys, time
subprocess.Popen([sys.executable, "-c", {ticker!r}])
while not os.path.exists("ticks.txt"):
    time.sleep(0.02)
time.sleep({seconds})
"""


@pytest.mark.parametrize(("seconds", "returncode"), [(0, 0), (60, None)])
def test_finish_ends_every_descendant(tmp_path, seconds, returncode):
    ticks = tmp_path / "ticks.txt"
    source = _PARENT.format(ticker=_TICKER, seconds=seconds)
    command = [sys.executable, "-c", source]
    tree = ProcessTree(command, tmp_path, dict(os.environ))
    try:
        assert wait_until(lambda: ticks.exists() and ticks.stat().st_size > 0)
        if returncode is not None:
            assert tree.wait(30)
    finally:
        outcome = tree.finish()
    assert outcome.returncode == returncode
    size = ticks.stat().st_size
    time.sleep(0.4)
    assert ticks.stat().st_size == size


def test_cut_output_is_marked(tmp_path, monkeypatch):
    monkeypatch.setattr("evals.harness.process_tree._OUTPUT_LIMIT", 10)
    source = "import sys; sys.stdout.write('0123456789'); sys.stderr.write('x' * 11)"
    tree = ProcessTree([sys.executable, "-c", source], tmp_path, dict(os.environ))
    tree.wait(30)
    outcome = tree.finish()
    assert outcome.stdout == "0123456789"
    assert outcome.stderr == "x" * 10 + "\n[output cut after 10 bytes]\n"

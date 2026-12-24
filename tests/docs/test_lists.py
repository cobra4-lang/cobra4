"""Tests of the rules for the lists, on small projects written for them.

The first part asks the checker directly. The second part copies this directory
into such a project and runs pytest there, to see that a broken rule fails the
session and not only a function.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import cobra4
import pytest

from tests.docs import checking, rebaseline
from tests.docs.blocks import REPO
from tests.docs.checking import Documentation

GOOD = "```cobra4\na = 1\n```\n"
BAD = "```cobra4\nfn (\n```\n"
BAD_TOO = "```cobra4\nclass {\n```\n"
FRAGMENT = "<!-- c4-doc: fragment: one clause -->\n" + BAD


def project(root: Path, page: str, count: str = "0\n") -> Path:
    """Write a project whose only blocks are in docs/index.md; nothing is listed."""
    files = {
        "README.md": "",
        "AI_HELPER.md": "",
        "docs/index.md": page,
        checking.KNOWN_FAILING: "",
        checking.UNPROVEN_COUNT: count,
        checking.WARNINGS_COUNT: "0\n",
    }
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    return root


def rewrite_page(root: Path, page: str) -> None:
    """Change the documentation and leave the lists as they are."""
    (root / "docs" / "index.md").write_bytes(page.encode("utf-8"))


def write_list(root: Path) -> None:
    """List the blocks of ``root`` that fail now."""
    Documentation(root).rewrite_list()


def block_problems(root: Path) -> list[str]:
    """Return what the tests of the single blocks would report."""
    docs = Documentation(root)
    assert docs.mistakes == []
    return [p for block in docs.blocks if (p := docs.block_problem(block))]


# ---------- Checking a block ----------


def test_a_failing_block_that_is_not_listed_is_a_problem(tmp_path):
    """The message names the block, its line and what the checker said."""
    (problem,) = block_problems(project(tmp_path, GOOD + BAD))
    assert "docs/index.md#2 (the code starts at docs/index.md:5) fails" in problem
    assert "c4 check ended with status 2" in problem
    assert "block.c4:1:" in problem


def test_warnings_do_not_make_a_block_fail(tmp_path):
    """As for `c4 check`: an unknown name is a warning and the status stays 0."""
    page = "```cobra4\nprint(unknown_name)\n```\n"
    assert block_problems(project(tmp_path, page)) == []


@pytest.mark.parametrize("error", [RuntimeError("broken"), SystemExit(3)])
def test_a_crash_of_the_checker_fails_the_block_only(tmp_path, monkeypatch, error):
    """The session goes on, in the directory it was in."""

    def crash(argv):
        """Stand in for the command."""
        raise error

    before = Path.cwd()
    monkeypatch.setattr(checking.cli, "main", crash)
    # Text of its own: results are remembered by block.
    page = f"```cobra4\n# {type(error).__name__}\n```\n"
    (problem,) = block_problems(project(tmp_path, page))
    assert "raised RuntimeError: broken" in problem or "status 3" in problem
    assert Path.cwd() == before


def test_the_output_of_a_block_is_compared_exactly(tmp_path):
    """The block runs, in UTF-8, and one missing space is a difference."""
    code = '```cobra4\nprint("caf\u00e9  x")\n```\n'
    good = code + "\n```output\ncaf\u00e9  x\n```\n"
    bad = code + "```output\ncaf\u00e9 x\n```\n"
    (problem,) = block_problems(project(tmp_path, good + bad))
    assert "docs/index.md#2" in problem
    assert "expected this standard output" in problem


def test_a_block_without_output_is_never_executed(tmp_path):
    """Checking must have no effect: this block would leave a file behind."""
    left = (tmp_path / "left.json").as_posix()
    code = f'```cobra4\nsave([1], "{left}")\nprint("done")\n```\n'
    assert block_problems(project(tmp_path, code)) == []
    assert not Path(left).exists()
    # The same block with its output is executed, so the test above means something.
    root = project(tmp_path, code + "```output\ndone\n```\n")
    assert block_problems(root) == []
    assert Path(left).exists()


def test_an_executed_block_cannot_reach_another_machine(tmp_path):
    """Requests go to a local port where nobody answers, not to the network."""
    # ".invalid" exists nowhere, so the test is offline even when this breaks.
    code = '```cobra4\nprint(read("http://cobra4.invalid/x.json"))\n```\n'
    root = project(tmp_path, code + "```output\n```\n")
    (problem,) = block_problems(root)
    assert "127.0.0.1" in problem and "port=9" in problem


def test_a_block_that_does_not_end_is_stopped(tmp_path, monkeypatch):
    """The time of an executed block is limited."""
    monkeypatch.setattr(checking, "TIMEOUT", 1.0)
    page = "```cobra4\nwhile True {\n    pass\n}\n```\n```output\n```\n"
    (problem,) = block_problems(project(tmp_path, page))
    assert "within 1 seconds" in problem


# ---------- The list of failing blocks ----------


def test_a_listed_block_that_still_fails_is_accepted(tmp_path):
    """The list holds what fails today, so that nothing new is added."""
    root = project(tmp_path, GOOD + BAD)
    write_list(root)
    assert block_problems(root) == []
    assert Documentation(root).list_problems() == []


def test_a_listed_block_that_passes_is_a_problem(tmp_path):
    """Its line is deleted, so that it cannot break again unnoticed."""
    root = project(tmp_path, BAD)
    write_list(root)
    rewrite_page(root, GOOD)
    (problem,) = block_problems(root)
    assert "passes: delete its line" in problem


def test_a_listed_block_that_passes_unchanged_is_a_problem(tmp_path):
    """The same when cobra4 was corrected and not the text."""
    root = project(tmp_path, GOOD)
    (block,) = Documentation(root).blocks
    entry = f"{block.key} {block.sha1}\n"
    (root / checking.KNOWN_FAILING).write_bytes(entry.encode())
    (problem,) = block_problems(root)
    assert "passes: delete its line" in problem


def test_a_listed_block_that_changed_is_a_problem(tmp_path):
    """Whoever edits a listed block leaves it working."""
    root = project(tmp_path, BAD)
    write_list(root)
    rewrite_page(root, BAD_TOO)
    (problem,) = block_problems(root)
    assert "is not the text that" in problem


def test_a_listed_block_that_became_a_fragment_is_a_problem(tmp_path):
    """It would count twice, and no longer be checked while it is listed."""
    root = project(tmp_path, BAD)
    write_list(root)
    rewrite_page(root, FRAGMENT)
    (problem,) = block_problems(root)
    assert "is a fragment" in problem


@pytest.mark.parametrize("gone", ["block", "page"])
def test_a_listed_block_that_vanished_is_a_problem(tmp_path, gone):
    """Whether the block was deleted or its whole page."""
    root = project(tmp_path, BAD)
    (root / "docs" / "other.md").write_bytes(BAD.encode())
    write_list(root)
    if gone == "block":
        (root / "docs" / "other.md").write_bytes(b"text\n")
    else:
        (root / "docs" / "other.md").unlink()
    (problem,) = Documentation(root).list_problems()
    assert "docs/other.md#1 is no longer in the documentation" in problem


def test_a_list_that_cannot_be_read_is_a_problem(tmp_path):
    """A malformed line, a repeated one and a missing file are all named."""
    root = project(tmp_path, BAD)
    write_list(root)
    path = root / checking.KNOWN_FAILING
    entry = path.read_text(encoding="utf-8").splitlines()[-1]
    path.write_bytes(f"{entry}\n{entry}\ndocs/index.md#1\n".encode())
    twice, malformed = Documentation(root).list_problems()
    assert twice.endswith("known-failing.txt:2: docs/index.md#1 is listed twice")
    assert "known-failing.txt:3: this line is not" in malformed
    path.unlink()
    (missing,) = Documentation(root).list_problems()
    assert "missing" in missing


# ---------- The number of unproven blocks ----------


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("1\n", "allows 1"),
        ("2\n", None),
        ("2\r\n", None),
        ("3\n", "write 2 instead of 3"),
        ("two\n", "one number"),
        ("", "one number"),
    ],
)
def test_the_number_must_be_exact(tmp_path, written, expected):
    """Here one fragment and one listed block: too high and too low both fail."""
    root = project(tmp_path, GOOD + FRAGMENT + BAD, count=written)
    write_list(root)
    problem = Documentation(root).count_problem()
    assert problem is None if expected is None else expected in problem


def test_a_missing_number_is_a_problem(tmp_path):
    """Deleting the file does not end the rule."""
    root = project(tmp_path, GOOD)
    (root / checking.UNPROVEN_COUNT).unlink()
    assert "missing" in Documentation(root).count_problem()


# ---------- The number of blocks with warnings ----------

WARNED = "```cobra4\nprint(unknown_name, other_name)\n```\n"


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("0\n", "allows 0"),
        ("1\n", None),
        ("2\n", "only 1 blocks pass with warnings: write 1 instead of 2"),
        ("", "one number"),
    ],
)
def test_the_number_of_blocks_with_warnings_must_be_exact(tmp_path, written, expected):
    """Blocks are counted, not warnings, and only blocks that pass."""
    failing = "```cobra4\nprint(unknown_name)\nf() = 1\n```\n"
    root = project(tmp_path, GOOD + WARNED + FRAGMENT + failing)
    (root / checking.WARNINGS_COUNT).write_bytes(written.encode())
    problem = Documentation(root).warnings_problem()
    assert problem is None if expected is None else expected in problem
    if written == "0\n":
        # The page with the warning is named, with what the checker said.
        assert "docs/index.md#2: 2 warnings" in problem
        assert "undefined name 'unknown_name'" in problem


def test_a_missing_number_of_blocks_with_warnings_is_a_problem(tmp_path):
    """Deleting the file does not end the rule."""
    root = project(tmp_path, GOOD)
    (root / checking.WARNINGS_COUNT).unlink()
    assert "missing" in Documentation(root).warnings_problem()


def test_the_summary_counts_the_blocks_with_warnings(tmp_path):
    """They pass, and the line says that they are not clean."""
    summary = Documentation(project(tmp_path, GOOD + WARNED)).summary()
    assert "2 total, 2 pass (1 with warnings), 0 fragments" in summary


# ---------- Rebaselining ----------


def test_rebaselining_writes_the_same_list_everywhere(tmp_path, capsys):
    """Paths with "/", "\\n" line ends, the order of the documentation, one line."""
    root = project(tmp_path, GOOD + BAD + FRAGMENT + BAD_TOO, count="7\n")
    assert rebaseline.main(root) == 0
    printed = capsys.readouterr()
    assert printed.out == (
        "documentation blocks: 4 total, 1 pass, 1 fragments, 2 known-failing\n"
    )
    # The number is not touched; the person is told to change it.
    assert "write 3 instead of 7" in printed.err
    assert (root / checking.UNPROVEN_COUNT).read_bytes() == b"7\n"
    first = (root / checking.KNOWN_FAILING).read_bytes()
    assert b"\r" not in first
    entries = [line for line in first.decode().splitlines() if line[0] != "#"]
    assert [line.split(" ")[0] for line in entries] == [
        "docs/index.md#2",
        "docs/index.md#4",
    ]
    # A checkout with Windows line ends gives the same list.
    rewrite_page(root, (GOOD + BAD + FRAGMENT + BAD_TOO).replace("\n", "\r\n"))
    assert rebaseline.main(root) == 0
    assert (root / checking.KNOWN_FAILING).read_bytes() == first


def test_rebaselining_refuses_a_page_with_a_mistake(tmp_path, capsys):
    """The blocks of that page would leave the list without being corrected."""
    root = project(tmp_path, BAD)
    write_list(root)
    before = (root / checking.KNOWN_FAILING).read_bytes()
    rewrite_page(root, "```cobra4\nfn (\n")
    assert rebaseline.main(root) == 1
    assert "docs/index.md:1: this fence never closes" in capsys.readouterr().err
    assert (root / checking.KNOWN_FAILING).read_bytes() == before


# ---------- A whole session ----------


def run_in(root: Path, *command: str) -> subprocess.CompletedProcess:
    """Run Python in ``root`` with the cobra4 of this session."""
    package = str(Path(cobra4.__file__).resolve().parents[1])
    env = {**os.environ, "PYTHONPATH": package, "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(
        [sys.executable, *command],
        cwd=root,
        env=env,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )


def test_a_session_fails_until_the_lists_are_true(tmp_path):
    """The rules hold in pytest itself, in a project that has this suite."""
    root = project(tmp_path, GOOD + BAD + "\n```cobra4\n")
    for package in ("tests", "tests/contract", "tests/docs"):
        (root / package).mkdir(parents=True, exist_ok=True)
        for file in (REPO / package).glob("*.py"):
            # Not the tests of other parts, and not this file again.
            if not file.name.startswith("test_") or file.name == "test_blocks.py":
                shutil.copy(file, root / package)
    (root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    pytest_run = ("-m", "pytest", "tests/docs", "-q", "-rf", "-p", "no:cacheprovider")

    # A page that cannot be read fails, although it gives no block to test.
    done = run_in(root, *pytest_run)
    assert done.returncode == 1, done.stdout + done.stderr
    assert "docs/index.md:8: this fence never closes" in done.stdout
    assert "; 1 files could not be read" in done.stdout

    # The failing block fails its own test, which bears its name.
    rewrite_page(root, GOOD + BAD)
    done = run_in(root, *pytest_run)
    assert done.returncode == 1, done.stdout + done.stderr
    assert "FAILED tests/docs/test_blocks.py::test_block[docs/index.md#2]" in (
        done.stdout
    )
    assert (
        "documentation blocks: 2 total, 1 pass, 0 fragments, 0 known-failing; "
        "1 failing but not listed" in done.stdout
    )

    # Listed, it raises the number of unproven blocks, and that fails as well.
    done = run_in(root, "tests/docs/rebaseline.py")
    assert done.returncode == 0, done.stdout + done.stderr
    done = run_in(root, *pytest_run)
    assert done.returncode == 1, done.stdout + done.stderr
    assert "1 failed" in done.stdout and "allows 0" in done.stdout

    # With the number written down the session passes and says what it saw.
    (root / checking.UNPROVEN_COUNT).write_bytes(b"1\n")
    done = run_in(root, *pytest_run)
    assert done.returncode == 0, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    assert (
        "documentation blocks: 2 total, 1 pass, 0 fragments, 1 known-failing" in lines
    )

    # An entry whose block vanished fails.
    rewrite_page(root, GOOD)
    done = run_in(root, *pytest_run)
    assert done.returncode == 1, done.stdout + done.stderr
    assert "docs/index.md#2 is no longer in the documentation" in done.stdout

"""Check the cobra4 blocks of the documentation and keep the lists true.

README.md in this directory describes the rules. blocks.py finds the blocks;
this module checks them the way ``c4 check`` does, runs the ones that show their
output, and compares the result with ``known-failing.txt``,
``unproven-count.txt`` and ``warnings-count.txt``. Both the tests and
rebaseline.py use it.
"""

from __future__ import annotations

import contextlib
import functools
import io
import os
import re
import tempfile
from pathlib import Path

import cobra4
from cobra4 import cli
from tests.contract.runner import Contract, Diagnostic, parse_diagnostics, run_contract
from tests.docs.blocks import (
    REPO,
    Block,
    DocumentationError,
    extract_blocks,
    source_files,
)

# Where the lists are, relative to the project.
KNOWN_FAILING = "tests/docs/known-failing.txt"
UNPROVEN_COUNT = "tests/docs/unproven-count.txt"
WARNINGS_COUNT = "tests/docs/warnings-count.txt"

# The name a block has while it is checked.
PROGRAM = "block.c4"
# Seconds a block that shows its output may take.
TIMEOUT = 20.0

_ENTRY = re.compile(r"(\S.*#[1-9][0-9]*) ([0-9a-f]{40})")

_HEADER = """\
# Code blocks of the documentation that fail today: PATH#N SHA1-OF-BLOCK-TEXT.
# This list only gets shorter: correct a block and delete its line.
"""


# ---------- One block ----------


@functools.cache
def block_failure(block: Block) -> str | None:
    """Say why ``block`` does not work, or return ``None`` when it does.

    A fragment is not checked, so it never fails. The answer is remembered: the
    test of the block and the summary of the session both ask for it.
    """
    if block.fragment is not None:
        return None
    failure, _warnings = _check(block.text)
    if failure is None and block.output is not None:
        failure = _run(block.text, block.output)
    return failure


def block_warnings(block: Block) -> tuple[Diagnostic, ...]:
    """Return what ``c4 check`` warns about in ``block``, if the block works.

    A warning does not make a block fail, but the example may still be wrong: an
    undefined name is one.
    """
    if block.fragment is not None or block_failure(block) is not None:
        return ()
    return _check(block.text)[1]


@functools.cache
def _check(text: str) -> tuple[str | None, tuple[Diagnostic, ...]]:
    """Pass ``text`` through ``c4 check``.

    Returns what it printed when it fails, or ``None``, and its warnings. The
    command is called in this process, with its default options, because a process
    for each of the many blocks would take too long.
    """
    printed = io.StringIO()
    with (
        # On Windows a file can stay locked for a moment after its use.
        tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as workdir,
        contextlib.chdir(workdir),
        contextlib.redirect_stdout(printed),
        contextlib.redirect_stderr(printed),
    ):
        # Bytes, so that every platform checks the same file.
        Path(PROGRAM).write_bytes(text.encode("utf-8"))
        try:
            status = cli.main(["check", PROGRAM])
        except SystemExit as stop:
            status = stop.code
        except Exception as error:
            # A crash of the checker is a failure of this block only.
            return f"c4 check raised {type(error).__name__}: {error}", ()
    report = printed.getvalue()
    if status not in (0, None):
        return f"c4 check ended with status {status}:\n{report.rstrip()}", ()
    found = parse_diagnostics("", report)
    return None, tuple(one for one in found if one.severity == "warning")


def _run(text: str, output: str) -> str | None:
    """Run ``text`` in a process of its own; return how its output differs."""
    # The process must use the cobra4 that checked the block.
    search_path = [str(Path(cobra4.__file__).resolve().parents[1])]
    if os.environ.get("PYTHONPATH"):
        search_path.append(os.environ["PYTHONPATH"])
    # Nothing listens on this port, so a request to another machine ends here.
    nowhere = "http://127.0.0.1:9"
    env = {
        "PYTHONPATH": os.pathsep.join(search_path),
        "COBRA4_OFFLINE": "1",
        "NO_PROXY": "127.0.0.1,localhost",
        "no_proxy": "127.0.0.1,localhost",
    }
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        env |= {name: nowhere, name.lower(): nowhere}
    # A block with its output is a contract: same program, same comparison. The
    # contract suite also fixes the encoding and stops what outlives the time.
    program = Contract(
        path=Path(PROGRAM),
        source=text,
        rows=(),
        env=env,
        stdout=output,
        timeout=TIMEOUT,
    )
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as workdir:
        failed = run_contract(program, Path(workdir))
    return "\n".join(failed) or None


# ---------- The whole documentation ----------


class Documentation:
    """The documentation of the project at ``root`` and its lists.

    Reading it checks nothing yet. ``mistakes`` are the places that cannot be
    read; the blocks of a file with a mistake are missing from ``blocks``.
    """

    def __init__(self, root: Path = REPO):
        """Read the blocks of every source and the entries of the list."""
        self.root = Path(root).resolve()
        self.blocks: list[Block] = []
        self.mistakes: list[str] = []
        try:
            sources = source_files(self.root)
        except DocumentationError as error:
            self.mistakes.append(str(error))
            sources = []
        for path in sources:
            try:
                self.blocks += extract_blocks(path, self.root)
            except DocumentationError as error:
                self.mistakes.append(str(error))
        # Hash by block, and what is wrong with the list as a file.
        self.listed: dict[str, str] = {}
        self._list_mistakes: list[str] = []
        self._read_list()

    def _read_list(self) -> None:
        """Read ``known-failing.txt``; a missing file is a mistake, not a pass."""
        path = self.root / KNOWN_FAILING
        if not path.is_file():
            self._list_mistakes.append(f"{KNOWN_FAILING}: the file is missing")
            return
        lines = path.read_text(encoding="utf-8").split("\n")
        for number, line in enumerate(lines, start=1):
            if not line or line.startswith("#"):
                continue
            entry = _ENTRY.fullmatch(line)
            if entry is None:
                reason = "this line is not PATH#N SHA1-OF-BLOCK-TEXT"
            elif entry[1] in self.listed:
                reason = f"{entry[1]} is listed twice"
            else:
                self.listed[entry[1]] = entry[2]
                continue
            self._list_mistakes.append(f"{KNOWN_FAILING}:{number}: {reason}")

    # ----- What the tests ask -----

    def block_problem(self, block: Block) -> str | None:
        """Say how ``block`` and the list disagree, or return ``None``."""
        failure = block_failure(block)
        listed = self.listed.get(block.key)
        where = f"{block.key} (the code starts at {block.path}:{block.line})"
        if listed is None:
            return failure and f"{where} fails:\n{failure}"
        if block.fragment is not None:
            state = "is a fragment and is not checked"
        elif failure is None:
            state = "passes"
        elif listed != block.sha1:
            return (
                f"{where} is not the text that {KNOWN_FAILING} lists, and it "
                f"fails; correct it and delete its line:\n{failure}"
            )
        else:
            return None
        return f"{where} {state}: delete its line from {KNOWN_FAILING}"

    def list_problems(self) -> list[str]:
        """Return the mistakes in the list and its entries without a block."""
        known = {block.key for block in self.blocks}
        return self._list_mistakes + [
            f"{key} is no longer in the documentation: delete its line from "
            f"{KNOWN_FAILING}"
            for key in self.listed
            if key not in known
        ]

    def count_problem(self) -> str | None:
        """Compare the number of unproven blocks with the one written down."""
        return self._compare_count(
            UNPROVEN_COUNT,
            self.unproven,
            "blocks are fragments or known to fail",
            "make blocks work instead",
        )

    def warnings_problem(self) -> str | None:
        """Compare the number of blocks with warnings with the one written down."""
        warned = self.warned()
        # The file does not say which blocks it counts, so all of them are shown.
        shown = "".join(
            f"\n{block.key}: {len(found)} warnings, the first is a {found[0]}"
            for block, found in warned
        )
        return self._compare_count(
            WARNINGS_COUNT,
            len(warned),
            "blocks pass with warnings",
            f"correct the new one, which is among these:{shown}",
        )

    def _compare_count(
        self, file: str, actual: int, what: str, advice: str
    ) -> str | None:
        """Say how ``actual`` differs from the number in ``file``, or return None.

        The number must be exact: one that is too high would let as many new cases
        in without a word.
        """
        try:
            text = (self.root / file).read_text(encoding="utf-8")
        except FileNotFoundError:
            return f"{file}: the file is missing"
        if not re.fullmatch(r"[0-9]+\n?", text):
            return f"{file}: the file holds one number and nothing else"
        written = int(text)
        if actual > written:
            return f"{actual} {what}, and {file} allows {written}: {advice}"
        if actual < written:
            return (
                f"only {actual} {what}: write {actual} instead of {written} in {file}"
            )
        return None

    # ----- Counts -----

    @property
    def fragments(self) -> int:
        """The number of blocks that cannot stand alone."""
        return sum(block.fragment is not None for block in self.blocks)

    @property
    def unproven(self) -> int:
        """The number of blocks nothing proves: fragments and listed blocks."""
        return self.fragments + len(self.listed)

    def failing(self) -> list[Block]:
        """Check every block and return the ones that fail."""
        return [block for block in self.blocks if block_failure(block) is not None]

    def warned(self) -> list[tuple[Block, tuple[Diagnostic, ...]]]:
        """Check every block; return the ones that pass with warnings, and those."""
        return [(b, found) for b in self.blocks if (found := block_warnings(b))]

    def summary(self) -> str:
        """Check every block and return the counts as one line.

        The blocks with warnings are named when there are any. The line has a
        second part only when the tests fail as well, so that it never calls
        something known that is not in the list.
        """
        failing = self.failing()
        known = sum(block.key in self.listed for block in failing)
        passing = len(self.blocks) - self.fragments - len(failing)
        warned = len(self.warned())
        with_warnings = f" ({warned} with warnings)" if warned else ""
        line = (
            f"documentation blocks: {len(self.blocks)} total, "
            f"{passing} pass{with_warnings}, "
            f"{self.fragments} fragments, {known} known-failing"
        )
        if len(failing) > known:
            line += f"; {len(failing) - known} failing but not listed"
        if self.mistakes:
            line += f"; {len(self.mistakes)} files could not be read"
        return line

    # ----- Changing the list -----

    def rewrite_list(self) -> None:
        """Make the list hold exactly the blocks that fail now."""
        self.listed = {block.key: block.sha1 for block in self.failing()}
        self._list_mistakes = []
        entries = "".join(f"{key} {sha1}\n" for key, sha1 in self.listed.items())
        path = self.root / KNOWN_FAILING
        path.write_text(_HEADER + entries, encoding="utf-8", newline="\n")


@functools.cache
def documentation() -> Documentation:
    """Return the documentation of this repository, read once in a session."""
    return Documentation(REPO)

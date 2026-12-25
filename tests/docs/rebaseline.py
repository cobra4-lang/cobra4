"""Write the list of documentation blocks that fail, from the current tree.

Run it from the root of the repository::

    python tests/docs/rebaseline.py

It rewrites ``known-failing.txt`` even when the list gets longer, so it is not
the way to make a failing test pass: correct the block instead. The numbers in
``unproven-count.txt`` and ``warnings-count.txt`` are always changed by hand, where
a reviewer sees it.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

if __name__ == "__main__":
    # Started as a script, Python looks for modules in this directory only.
    sys.path.insert(0, str(REPO))

from tests.docs.checking import KNOWN_FAILING, Documentation  # noqa: E402


def main(root: Path = REPO) -> int:
    """Rewrite the list of the project at ``root`` and print the counts."""
    docs = Documentation(root)
    if docs.mistakes:
        # The blocks of an unreadable file would vanish from the list.
        print(f"{KNOWN_FAILING} was not changed:", file=sys.stderr)
        print(*docs.mistakes, sep="\n", file=sys.stderr)
        return 1
    docs.rewrite_list()
    print(docs.summary())
    for problem in (docs.count_problem(), docs.warnings_problem()):
        if problem:
            print(problem, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

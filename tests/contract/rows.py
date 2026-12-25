"""Know which rows of the 1.0 surface have a contract and which have none.

The rows are read from the tables of section 5 of the design document
(docs/rfc/0004-road-to-1.0.md). ``uncovered-rows.txt`` lists those without a
contract; test_rows.py keeps the list true. After adding a contract, bring the
list up to date from the root of the repository with::

    python -m tests.contract.rows
"""

from __future__ import annotations

import re
import sys
from collections.abc import Collection
from pathlib import Path

from .runner import contract_files, parse_contract

HERE = Path(__file__).resolve().parent
DESIGN = HERE.parents[1] / "docs" / "rfc" / "0004-road-to-1.0.md"
UNCOVERED = HERE / "uncovered-rows.txt"

# Headings of 5.5 whose bullet lists are rows without an identifier of their own.
_LISTS = {
    "Formatter": "FMT",
    "Language server": "LSP",
    "Studio": "STU",
    "Editor extension": "EXT",
}

_HEADER = """\
# Rows of section 5 of docs/rfc/0004-road-to-1.0.md that have no contract yet.
# This list only gets shorter. Bring it up to date with:
#   python -m tests.contract.rows
"""


def design_rows(text: str) -> list[str]:
    """Return the row identifiers of section 5 of the design, in document order.

    A command is ``CMD:<command>``, also when several share one line of the
    table. A bullet is ``FMT:n``, ``LSP:n``, ``STU:n`` or ``EXT:n``, counted from
    one. The table of removed features (its first column is "What") has no rows.
    """
    rows: list[str] = []
    in_section = False
    heading = ""
    # First column of the table being read; None outside tables.
    column: str | None = None
    bullets = 0
    for line in text.splitlines():
        if line.startswith("## "):
            in_section = line.startswith("## 5.")
        if not in_section:
            continue
        if line.startswith("#"):
            heading, bullets = line.lstrip("#").strip(), 0
        if not line.startswith("|"):
            column = None
            if line.startswith("- ") and heading in _LISTS:
                bullets += 1
                rows.append(f"{_LISTS[heading]}:{bullets}")
            continue
        cell = line.split("|")[1].strip()
        if column is None:
            column = cell
            if column not in ("Id", "Command", "What"):
                raise ValueError(f"unknown kind of table in section 5: {line}")
        elif set(cell) <= set("-:"):
            continue  # The line below the table's header.
        elif column == "Id":
            # One line may define several rows ("S7, S9").
            rows += [part.strip() for part in cell.split(",")]
        elif column == "Command":
            rows += [f"CMD:{name}" for name in re.findall(r"`([^`]+)`", cell)]
    repeated = sorted({row for row in rows if rows.count(row) > 1})
    if repeated:
        raise ValueError(f"rows defined twice in section 5: {', '.join(repeated)}")
    return rows


def contract_rows(root: Path = HERE) -> dict[str, list[str]]:
    """Map each row to the contracts below ``root`` that name it."""
    covered: dict[str, list[str]] = {}
    for path in contract_files(root):
        for row in parse_contract(path).rows:
            covered.setdefault(row, []).append(path.relative_to(root).as_posix())
    return covered


def read_uncovered(text: str) -> list[str]:
    """Return the rows listed in the text of ``uncovered-rows.txt``."""
    lines = (line.strip() for line in text.splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def row_problems(
    rows: Collection[str], covered: dict[str, list[str]], listed: list[str]
) -> list[str]:
    """Compare design, contracts and list; return what disagrees, in words."""
    problems = [
        f"{', '.join(files)}: row {row} is not in section 5 of the design"
        for row, files in covered.items()
        if row not in rows
    ]
    for row in dict.fromkeys(listed):
        if listed.count(row) > 1:
            problems.append(f"{UNCOVERED.name}: {row} is listed twice")
        if row not in rows:
            problems.append(f"{UNCOVERED.name}: {row} is not in section 5; delete it")
        elif row in covered:
            files = ", ".join(covered[row])
            problems.append(
                f"{UNCOVERED.name}: {row} has a contract ({files}); delete the line"
            )
    problems += [
        f"row {row} has no contract and is not in {UNCOVERED.name}; write its contract"
        for row in rows
        if row not in covered and row not in listed
    ]
    return problems


def update_uncovered(
    path: Path, rows: list[str], covered: dict[str, list[str]]
) -> list[str]:
    """Rewrite the list at ``path``; return the rows that would make it grow.

    The list may only shrink. When a row lost its contract nothing is written,
    because the answer is to write one. A missing file is created in full.
    """
    without = [row for row in rows if row not in covered]
    if path.exists():
        listed = read_uncovered(path.read_text(encoding="utf-8"))
        added = [row for row in without if row not in listed]
        if added:
            return added
    text = _HEADER + "".join(f"{row}\n" for row in without)
    path.write_text(text, encoding="utf-8", newline="\n")
    return []


def main() -> int:
    """Bring ``uncovered-rows.txt`` up to date and print the counts."""
    rows = design_rows(DESIGN.read_text(encoding="utf-8"))
    covered = contract_rows()
    added = update_uncovered(UNCOVERED, rows, covered)
    if added:
        print(
            f"{UNCOVERED.name} was not changed, because it may only get shorter. "
            f"These rows need a contract: {', '.join(added)}",
            file=sys.stderr,
        )
        return 1
    without = sum(row not in covered for row in rows)
    print(f"{len(rows)} rows, {without} without a contract")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

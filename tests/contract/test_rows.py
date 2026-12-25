"""Every row of the 1.0 surface has a contract or is listed as still without one."""

import pytest

from tests.contract.rows import (
    DESIGN,
    UNCOVERED,
    contract_rows,
    design_rows,
    read_uncovered,
    row_problems,
    update_uncovered,
)

SAMPLE = """\
## 4. Before

| Id | Decision |
|---|---|
| Z1 | Not in section 5. |

## 5. The surface

- **R1** a bullet that is not a row.

| Id | Decision |
|---|---|
| L1 | Text with `code` and <code>&#124;</code>. |
| S7, S9 | Two rows on one line. |

#### Commands

| Command | 1.0 |
|---|---|
| `run` | Kept. `--watch` is not a row. |
| `infra`, `plugin` | Removed. |

#### Formatter

Some text.

- First, over
  two lines.
- Second.

#### Language server
- Only one.

### 5.6 Removed

| What | Reason |
|---|---|
| `deploy` | X1 |

## 6. After

- Not a row.
"""


def test_the_rows_are_read_from_tables_and_lists():
    """Only section 5 counts, and removed features are not rows."""
    assert design_rows(SAMPLE) == [
        "L1",
        "S7",
        "S9",
        "CMD:run",
        "CMD:infra",
        "CMD:plugin",
        "FMT:1",
        "FMT:2",
        "LSP:1",
    ]


@pytest.mark.parametrize(
    ("table", "reason"),
    [("| Id | D |\n|---|---|\n| L1 | a |\n| L1 | b |", "L1"), ("| New | D |", "New")],
)
def test_a_section_that_cannot_be_read_is_an_error(table, reason):
    """A repeated row or a new kind of table must not be skipped in silence."""
    with pytest.raises(ValueError, match=reason):
        design_rows(f"## 5. The surface\n\n{table}\n")


def test_the_design_has_every_kind_of_row():
    """The real document still has the shape the reader expects."""
    rows = design_rows(DESIGN.read_text(encoding="utf-8"))
    known = {"L1", "S11", "B9", "C7", "N1", "IO5", "P3", "PA4", "D7", "W5", "E6"}
    known |= {"O4", "SL4", "Q4", "PR3", "CMD:run", "CMD:bench"}
    known |= {"FMT:1", "LSP:1", "STU:1", "EXT:1"}
    assert known <= set(rows)


def test_every_disagreement_is_reported():
    """One case of each kind, and silence when all agree."""
    covered = {"L1": ["core/a.c4"], "X9": ["core/b.c4"]}
    problems = row_problems(["L1", "L2", "L3"], covered, ["L1", "L2", "L2", "Q9"])
    assert len(problems) == 5, problems
    assert "core/b.c4: row X9 is not in section 5" in problems[0]
    assert "L1 has a contract (core/a.c4); delete the line" in problems[1]
    assert "L2 is listed twice" in problems[2]
    assert "Q9 is not in section 5" in problems[3]
    assert "row L3 has no contract" in problems[4]
    assert row_problems(["L1", "L2"], {"L1": ["core/a.c4"]}, ["L2"]) == []


def test_the_list_only_shrinks(tmp_path):
    """Updating removes rows that gained a contract and never adds one."""
    path = tmp_path / "rows.txt"
    covered = {"L1": ["a.c4"]}
    assert update_uncovered(path, ["L1", "L2", "L3"], covered) == []
    assert read_uncovered(path.read_text(encoding="utf-8")) == ["L2", "L3"]

    covered["L2"] = ["b.c4"]
    assert update_uncovered(path, ["L1", "L2", "L3"], covered) == []
    before = path.read_text(encoding="utf-8")
    assert read_uncovered(before) == ["L3"]

    del covered["L1"]
    assert update_uncovered(path, ["L1", "L2", "L3"], covered) == ["L1"]
    assert path.read_text(encoding="utf-8") == before


def test_rows_and_contracts_agree():
    """The design, the contract files and ``uncovered-rows.txt`` tell one story."""
    problems = row_problems(
        design_rows(DESIGN.read_text(encoding="utf-8")),
        contract_rows(),
        read_uncovered(UNCOVERED.read_text(encoding="utf-8")),
    )
    assert not problems, "\n".join(problems)

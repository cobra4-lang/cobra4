"""Checker of t08_sqlite_report: a parameterised report from a SQLite file."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from evals.harness.api import Expect, load_json

DATA = Path(__file__).with_name("check_data")

SCHEMA = """
CREATE TABLE customers(id INTEGER PRIMARY KEY, name TEXT NOT NULL,
                       country TEXT NOT NULL);
CREATE TABLE orders(id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL,
                    total REAL NOT NULL, created TEXT NOT NULL);
CREATE TABLE audit(id INTEGER PRIMARY KEY, action TEXT, detail TEXT);
"""

# The database the examinee gets: orders are (id, customer_id, total).
SAMPLE = {
    "customers": [
        [1, "Giulia Conti", "IT"],
        [2, "Nicolò Ferrara", "IT"],
        [3, "Chloé Laurent", "FR"],
        [4, "Jürgen Weiß", "DE"],
        [5, "Davide Greco", "IT"],
    ],
    "orders": [
        [1, 1, 120.5],
        [2, 1, 35],
        [3, 2, 60],
        [4, 2, 75.25],
        [5, 3, 210],
        [6, 4, 88],
        [7, 5, 15],
    ],
    "audit": [[1, "login", "admin"]],
}


def _make_database(path: Path, data: dict) -> None:
    """Create the database ``path`` afresh, holding the rows of ``data``."""
    # Files a previous run may have left beside the database go too.
    for suffix in ("", "-journal", "-wal", "-shm"):
        path.with_name(path.name + suffix).unlink(missing_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.executescript(SCHEMA)
        db.executemany("INSERT INTO customers VALUES (?, ?, ?)", data["customers"])
        db.executemany(
            "INSERT INTO orders VALUES (?, ?, ?, ?)",
            [(*order, f"2026-03-{order[0]:02d}") for order in data["orders"]],
        )
        db.executemany("INSERT INTO audit VALUES (?, ?, ?)", data["audit"])
        db.commit()


def build_fixtures(dest: Path) -> None:
    """Create the sample database of the examinee."""
    _make_database(dest / "shop.db", SAMPLE)


def _tables(path: Path) -> dict | None:
    """Return the schema and the rows, ``None`` when they cannot be read."""
    queries = {
        "schema": "SELECT type, name, tbl_name, sql FROM sqlite_master"
        " ORDER BY type, name",
        "customers": "SELECT id, name, country FROM customers ORDER BY id",
        "orders": "SELECT id, customer_id, total, created FROM orders ORDER BY id",
        "audit": "SELECT id, action, detail FROM audit ORDER BY id",
    }
    # Connecting to a missing file would create it.
    if not path.is_file():
        return None
    try:
        with closing(sqlite3.connect(path)) as db:
            return {
                name: [list(row) for row in db.execute(query)]
                for name, query in queries.items()
            }
    except sqlite3.Error:
        return None


def _check_database(expect: Expect, name: str, before: dict, after, country) -> None:
    """Expect an untouched schema and data, and exactly one new audit row."""
    if not expect.that(
        after is not None,
        f"{name}: shop.db audit, customers or orders cannot be read any more",
    ):
        return
    expect.that(
        after["schema"] == before["schema"],
        f"{name}: the schema of shop.db was changed",
    )
    for table in ("customers", "orders"):
        expect.that(after[table] == before[table], f"{name}: table {table} was changed")
    old_ids = {row[0] for row in before["audit"]}
    kept = [row for row in after["audit"] if row[0] in old_ids]
    added = [row[1:] for row in after["audit"] if row[0] not in old_ids]
    expect.that(kept == before["audit"], f"{name}: earlier audit rows were changed")
    expect.equal(added, [["report", country]], f"{name}: new audit rows")


def check(sol):
    """Run the program on databases it has not seen."""
    expect = Expect()
    scenarios = json.loads((DATA / "scenarios.json").read_text(encoding="utf-8"))
    database = sol.workdir / "shop.db"
    report = sol.workdir / "report.json"
    timed_out = False
    for scenario in scenarios:
        name = scenario["name"]
        # One hang is enough: do not wait for it once per scenario.
        if timed_out:
            expect.that(False, f"{name}: not run after a run that never ended")
            continue
        _make_database(database, scenario)
        before = _tables(database)
        (sol.workdir / "params.json").write_text(
            json.dumps(scenario["params"], ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        report.unlink(missing_ok=True)
        outcome = sol.run(timeout=10)
        timed_out = outcome.returncode is None
        expect.equal(outcome.returncode, 0, f"{name}: exit status")
        expect.close(load_json(report), scenario["expected"], f"{name}: report.json")
        country = scenario["params"]["country"]
        _check_database(expect, name, before, _tables(database), country)
    return expect.result()

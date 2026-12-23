"""Checker of t09_validate_records: runs the program on unseen records."""

import json
from pathlib import Path

from evals.harness.api import Expect, load_jsonl

DATA = Path(__file__).with_name("check_data")

# Seconds that the run of the program may take.
RUN_LIMIT = 10

# The rejected lines of check_data/signups.jsonl; every other non-empty line
# is a valid record.
REJECTED = {
    2: ["age"],
    3: ["age"],
    7: ["age"],
    8: ["age"],
    9: ["age"],
    10: ["json"],
    13: ["name"],
    14: ["name"],
    16: ["name"],
    19: ["json"],
    20: ["email"],
    21: ["email"],
    22: ["email"],
    23: ["email"],
    24: ["email"],
    25: ["email"],
    26: ["email"],
    27: ["email"],
    28: ["email"],
    30: ["age"],
    31: ["email", "plan"],
    32: ["age", "country", "email", "name", "plan"],
    33: ["json"],
    34: ["json"],
    35: ["json"],
    36: ["json"],
    37: ["country"],
    38: ["country", "plan"],
    39: ["country", "plan"],
    40: ["age", "country", "name"],
    41: ["age", "country", "email", "name", "plan"],
    42: ["name"],
    43: ["country"],
    51: ["email"],
    52: ["email"],
    53: ["name"],
    54: ["name"],
    55: ["country"],
    56: ["plan"],
    59: ["age"],
}


def check(sol):
    """Compare valid.jsonl and rejected.jsonl with what the data calls for."""
    expect = Expect()
    raw = (DATA / "signups.jsonl").read_bytes()
    (sol.workdir / "signups.jsonl").write_bytes(raw)
    for name in ("valid.jsonl", "rejected.jsonl"):
        (sol.workdir / name).unlink(missing_ok=True)

    outcome = sol.run(timeout=RUN_LIMIT)
    expect.equal(outcome.returncode, 0, "exit status")

    lines = raw.decode("utf-8").split("\n")
    valid = [
        json.loads(line)
        for number, line in enumerate(lines, start=1)
        if line and number not in REJECTED
    ]
    _check_valid(expect, load_jsonl(sol.workdir / "valid.jsonl"), valid)
    _check_rejected(expect, load_jsonl(sol.workdir / "rejected.jsonl"))
    return expect.result()


def _check_valid(expect, found, valid):
    """Expect exactly the valid records, unchanged and in input order."""
    if not expect.that(found is not None, "valid.jsonl is missing or not JSON Lines"):
        return
    # The e-mail addresses tell which records were wrongly kept or dropped.
    emails = [record["email"] for record in valid]
    got = [record.get("email") for record in found if isinstance(record, dict)]
    for email in emails:
        expect.that(email in got, f"valid.jsonl lacks the record of {email}")
    for email in got:
        expect.that(email in emails, f"valid.jsonl must not hold {email!r}")
    expect.equal(len(found), len(valid), "valid.jsonl number of records")

    by_email = {record["email"]: record for record in valid}
    for record in found:
        email = record.get("email") if isinstance(record, dict) else None
        if isinstance(email, str) and email in by_email:
            expect.equal(record, by_email[email], f"valid.jsonl record of {email}")
    expect.equal(got, emails, "valid.jsonl order of the records")


def _check_rejected(expect, found):
    """Expect one entry per rejected line, in input order."""
    if not expect.that(
        found is not None, "rejected.jsonl is missing or not JSON Lines"
    ):
        return
    entries = [entry for entry in found if isinstance(entry, dict)]
    expect.equal(len(entries), len(found), "rejected.jsonl number of objects")
    numbers = [entry.get("line") for entry in entries]
    expect.equal(numbers, list(REJECTED), "rejected.jsonl line numbers")

    # Matched by line number, so that one slip does not hide the other entries.
    for number, errors in REJECTED.items():
        matches = [entry for entry in entries if entry.get("line") == number]
        if expect.that(
            len(matches) == 1,
            f"rejected.jsonl has {len(matches)} entries for input line {number}",
        ):
            expect.equal(
                matches[0],
                {"line": number, "errors": errors},
                f"rejected.jsonl entry of input line {number}",
            )

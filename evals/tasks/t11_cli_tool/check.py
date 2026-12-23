"""Checker of t11_cli_tool: a word counter with arguments and exit statuses."""

from pathlib import Path

from evals.harness.api import Expect

DATA = Path(__file__).with_name("check_data")

S2_LINES = [
    "6 mare",
    "4 onda",
    "4 zeta",
    "3 perch",
    "2 alfa",
    "2 beta",
    "2 citt",
    "2 luna",
]
S3_LINES = [
    "12 si",
    "3 uno",
    "2 abc",
    "2 due",
    "2 tre",
    "1 da",
    "1 gata",
    "1 na",
    "1 naive",
    "1 ve",
    "1 x",
]

# (arguments, standard output lines) of the runs that must succeed.
SUCCESSES = [
    (["discorso.txt"], ["4 l", "4 mare", "4 onda", "2 Perch", "2 The"]),
    # Repeated options whose last value is the larger one.
    (
        (
            "--top 1 --min-length 1 discorso.txt --ignore-case "
            "--min-length 4 --top 8"
        ).split(),
        S2_LINES,
    ),
    # A repeated option whose last value is the smaller one, and a repeated flag.
    (
        (
            "--ignore-case --min-length 9 --min-length 00 --top 100 "
            "appunti.txt --ignore-case"
        ).split(),
        S3_LINES,
    ),
    ("discorso.txt --top 9 --top 0".split(), []),
    (["vuoto.txt"], []),
    (["numeri.txt"], []),
]

# (arguments, exit status, why) of the runs that must be refused.
REFUSALS = [
    (["--top", "3"], 2, "no FILE"),
    (["discorso.txt", "--reverse"], 2, "unknown option"),
    (["discorso.txt", "-x"], 2, "unknown short option"),
    (["discorso.txt", "--top", "abc"], 2, "value that is not a number"),
    (["discorso.txt", "--top", "2.5"], 2, "decimal value"),
    ("--min-length 2.5 discorso.txt".split(), 2, "decimal length"),
    (
        ["--min-length", "\u0663", "discorso.txt"],
        2,
        "digit of another script",
    ),
    ("discorso.txt --top +3 --top 2".split(), 2, "signed value, then replaced"),
    (
        "--min-length +3 --min-length 2 discorso.txt".split(),
        2,
        "signed length, then replaced",
    ),
    (["discorso.txt", "--top", "-1"], 2, "negative value"),
    ("nessuno.txt --min-length -1".split(), 2, "negative length, missing file"),
    (["discorso.txt", "--top"], 2, "option without its value"),
    (["discorso.txt", "--min-length"], 2, "length without its value"),
    (["nessuno.txt"], 1, "missing file"),
]


def _lines(text: str) -> list[str]:
    """Split output into lines, ignoring trailing blanks and empty last lines."""
    lines = [line.rstrip() for line in text.split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    return lines


def check(sol):
    """Run the program on unseen files with good and bad command lines."""
    expect = Expect()
    for name in ("discorso.txt", "appunti.txt", "numeri.txt"):
        (sol.workdir / name).write_bytes((DATA / name).read_bytes())
    (sol.workdir / "vuoto.txt").write_bytes(b"")
    (sol.workdir / "nessuno.txt").unlink(missing_ok=True)

    runs = [(args, 0, "success", lines) for args, lines in SUCCESSES]
    runs += [(args, status, why, []) for args, status, why in REFUSALS]
    timed_out = False
    # One run at a time: two runs in one directory could disturb each other.
    for args, status, why, lines in runs:
        label = f"status {status} ({why}): {' '.join(args)}"
        if timed_out:
            expect.that(False, f"{label}: not run after a run that never ended")
            continue
        outcome = sol.run(*args, timeout=10)
        timed_out = outcome.returncode is None
        expect.equal(outcome.returncode, status, f"{label}: exit status")
        expect.equal(_lines(outcome.stdout), lines, f"{label}: output")
        if status:
            expect.that(
                bool(outcome.stderr.strip()),
                f"{label}: nothing on standard error",
            )
        if status == 1:
            expect.that(
                args[0] in outcome.stderr,
                f"{label}: standard error does not name the file",
            )
    return expect.result()

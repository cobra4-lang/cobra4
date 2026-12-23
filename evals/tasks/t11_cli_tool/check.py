"""Checker of t11_cli_tool: a word counter with arguments and exit statuses."""

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from evals.harness.api import Expect

DATA = Path(__file__).with_name("check_data")

# (arguments, standard output lines) of the runs that must succeed.
TOP_FIVE_LETTERS = ["3 perch", "2 vento", "1 acqua", "1 albero", "1 bella", "1 dorme"]
NOTES = [
    "12 si",
    "2 abc",
    "2 due",
    "2 uno",
    "1 Tre",
    "1 UNO",
    "1 gata",
    "1 na",
    "1 naive",
    "1 tre",
    "1 ve",
    "1 x",
]
SUCCESSES = [
    (["discorso.txt"], ["4 l", "4 mare", "4 onda", "2 Perch", "2 The"]),
    (
        ["--top", "8", "discorso.txt", "--ignore-case"],
        [
            "6 mare",
            "6 the",
            "4 l",
            "4 onda",
            "4 zeta",
            "3 perch",
            "2 alfa",
            "2 beta",
        ],
    ),
    # Repeated options: the last value is once the larger and once the smaller.
    (
        "discorso.txt --min-length 1 --top 1 --min-length 4 --top 4".split(),
        ["4 mare", "4 onda", "2 Perch", "2 citt"],
    ),
    (
        (
            "--ignore-case --min-length 9 --min-length 05 --top 9 --top 06 "
            "discorso.txt --ignore-case"
        ).split(),
        TOP_FIVE_LETTERS,
    ),
    (["--min-length", "0", "--top", "100", "appunti.txt"], NOTES),
    (["discorso.txt", "--top", "0"], []),
    (["vuoto.txt"], []),
    (["numeri.txt", "--ignore-case"], []),
]

# (arguments, exit status, why) of the runs that must be refused.
REFUSALS = [
    ([], 2, "no argument"),
    (["--top", "3"], 2, "no FILE"),
    (["discorso.txt", "--reverse"], 2, "unknown option"),
    (["-x", "discorso.txt"], 2, "unknown short option"),
    (["discorso.txt", "--top", "-1"], 2, "negative value"),
    (["--top", "+3", "discorso.txt"], 2, "value with a sign"),
    (["discorso.txt", "--top", "abc"], 2, "value that is not a number"),
    (["--min-length", "2.5", "discorso.txt"], 2, "value that is not an integer"),
    (["discorso.txt", "--min-length", "-1"], 2, "negative length"),
    (["discorso.txt", "--top"], 2, "option without its value"),
    (["discorso.txt", "--min-length"], 2, "length without its value"),
    (["nessuno.txt"], 1, "missing file"),
    (["nessuno.txt", "--reverse"], 2, "wrong command line and missing file"),
]


def _lines(text: str) -> list[str]:
    """Split output into lines, ignoring trailing blanks and empty last lines."""
    lines = [line.rstrip() for line in text.split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    return lines


def _run_all(sol, runs: list) -> list:
    """Run the command lines, a few at a time; ``None`` marks a skipped one."""
    hung = threading.Event()

    def one(run):
        """Run one command line unless an earlier one never ended."""
        # One hang is enough: do not wait for it once per run.
        if hung.is_set():
            return None
        outcome = sol.run(*run[0], timeout=10)
        if outcome.returncode is None:
            hung.set()
        return outcome

    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(one, runs))


def check(sol):
    """Run the program on unseen files with good and bad command lines."""
    expect = Expect()
    for name in ("discorso.txt", "appunti.txt", "numeri.txt"):
        (sol.workdir / name).write_bytes((DATA / name).read_bytes())
    (sol.workdir / "vuoto.txt").write_bytes(b"")
    (sol.workdir / "nessuno.txt").unlink(missing_ok=True)

    runs = [(args, 0, "success", lines) for args, lines in SUCCESSES]
    runs += [(args, status, why, []) for args, status, why in REFUSALS]
    for (args, status, why, lines), outcome in zip(runs, _run_all(sol, runs)):
        label = f"status {status} ({why}): {' '.join(args)}"
        if outcome is None:
            expect.that(False, f"{label}: not run after a run that never ended")
            continue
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

"""Checker of t12_log_digest: runs the program on an unseen log."""

from pathlib import Path

from evals.harness.api import Expect, load_json

DATA = Path(__file__).with_name("check_data")

# Seconds that each run of the program may take.
RUN_LIMIT = 10

# The digest of check_data/app.log.
EXPECTED = {
    "entries": 29,
    "malformed": 24,
    "levels": {"DEBUG": 0, "INFO": 4, "WARN": 3, "ERROR": 22},
    "first": "2026-03-02T06:30:45Z",
    "last": "2026-03-02T23:47:12Z",
    "top_error_components": [
        {"component": "api", "errors": 4},
        {"component": "worker", "errors": 4},
        {"component": "Scheduler", "errors": 3},
    ],
    "error_messages": [
        "Disk full on /dev/sda<n>",
        "Timeout after <n> ms",
        # Digits of other scripts stay as they are.
        "compteur \u0661\u0662 non remis à zéro, code \uff13",
        "connexion refusée: hôte <n>.<n>.<n>.<n>",
        "fichier <n> illisible",
        "jeton expiré pour l'utilisateur <n>",
        "job <n> failed after <n> attempts",
        "route (v<n>) unknown: <n>",
        "smtp <n>: boîte pleine",
        "state :idle rejected",
        "state <n> rejected",
        "surface de <n> m\u00b2 refusée",
        "timeout after <n> ms",
        "upgrade to v<n>.<n>.<n> refused",
        "Échec d'authentification (code <n>)",
    ],
}

# The digest of check_data/quiet.log: a single component has errors, so the
# list of components is shorter than three.
QUIET = {
    "entries": 6,
    "malformed": 0,
    "levels": {"DEBUG": 1, "INFO": 2, "WARN": 1, "ERROR": 2},
    "first": "2026-04-09T17:59:59Z",
    "last": "2026-04-09T19:00:00Z",
    "top_error_components": [{"component": "billing", "errors": 2}],
    "error_messages": ["fattura <n>/<n> già emessa"],
}


def check(sol):
    """Run the program on two logs and compare both digests."""
    expect = Expect()
    ended = _check_log(expect, sol, "app.log", EXPECTED, "")
    # A program that hung once is not run again.
    if expect.that(ended, "second log, not run: the first run timed out"):
        _check_log(expect, sol, "quiet.log", QUIET, "second log, ")
    return expect.result()


def _check_log(expect, sol, source, wanted, prefix):
    """Run on one log and compare digest.json.

    Return False when the run did not end in time.
    """
    (sol.workdir / "app.log").write_bytes((DATA / source).read_bytes())
    digest_path = sol.workdir / "digest.json"
    digest_path.unlink(missing_ok=True)

    outcome = sol.run(timeout=RUN_LIMIT)
    expect.equal(outcome.returncode, 0, f"{prefix}exit status")
    ended = outcome.returncode is not None

    digest = load_json(digest_path)
    if not expect.that(
        isinstance(digest, dict),
        f"{prefix}digest.json is missing or not a JSON object",
    ):
        return ended
    expect.equal(sorted(digest), sorted(wanted), f"{prefix}keys of digest.json")
    for key, value in wanted.items():
        expect.equal(digest.get(key), value, f"{prefix}{key}")
    found = digest.get("error_messages")
    _explain_messages(expect, found, wanted["error_messages"], prefix)
    return ended


def _explain_messages(expect, messages, wanted, prefix):
    """Name the messages that are missing or too many, not just the first."""
    if not isinstance(messages, list):
        return
    for message in wanted:
        expect.that(message in messages, f"{prefix}error_messages lacks {message!r}")
    for message in messages:
        expect.that(
            message in wanted, f"{prefix}error_messages must not hold {message!r}"
        )

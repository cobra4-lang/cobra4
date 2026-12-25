"""What a checker works with, gathered in one place.

- ``Expect`` collects failed expectations without stopping at the first one.
- ``Solution`` runs the program under test, ``Daemon`` is one left running.
- ``FixtureServer`` is a local HTTP service for the program to call, and
  ``http_call`` a client that never raises.
"""

from __future__ import annotations

from evals.harness.expect import CheckResult, Expect, load_json, load_jsonl
from evals.harness.process_tree import RunOutcome
from evals.harness.solution import Daemon, Solution
from evals.harness.web import FixtureServer, HttpResult, Request, Response, http_call

__all__ = [
    "CheckResult",
    "Daemon",
    "Expect",
    "FixtureServer",
    "HttpResult",
    "Request",
    "Response",
    "RunOutcome",
    "Solution",
    "http_call",
    "load_json",
    "load_jsonl",
]

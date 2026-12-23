"""Expectations of a checker, and the files it reads them against."""

from __future__ import annotations

import json
import reprlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_repr = reprlib.Repr()
_repr.maxstring = _repr.maxother = 200
_repr.maxdict = _repr.maxlist = 8


@dataclass(frozen=True)
class CheckResult:
    """The verdict on a solution."""

    passed: bool
    failures: tuple[str, ...]


def _is_number(value: object) -> bool:
    """Tell whether ``value`` is a number; a boolean is not one."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _within(actual: float, expected: float, tol: float) -> bool:
    """Compare two numbers; NaN is close to nothing."""
    if actual == expected:
        return True
    if tol == 0:  # a difference would round large integers
        return False
    try:
        # The slack keeps a difference of exactly ``tol`` inside, whichever
        # way its binary representation is rounded.
        return abs(actual - expected) <= tol + 1e-9
    except OverflowError:  # an integer too large for a float
        return False


def _difference(actual: Any, expected: Any, tol: float, where: str) -> str | None:
    """Describe the first difference between two JSON-like values, if any."""
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in expected:
            if key not in actual:
                return f"{where} lacks the key {_repr.repr(key)}"
        for key in actual:
            if key not in expected:
                return f"{where} has the unexpected key {_repr.repr(key)}"
        pairs = [(f"{where}.{key}", actual[key], expected[key]) for key in expected]
    elif isinstance(expected, (list, tuple)) and isinstance(actual, (list, tuple)):
        if len(actual) != len(expected):
            return f"{where} has {len(actual)} elements, expected {len(expected)}"
        pairs = [
            (f"{where}[{index}]", *pair)
            for index, pair in enumerate(zip(actual, expected))
        ]
    else:
        if _is_number(actual) and _is_number(expected):
            same = _within(actual, expected, tol)
        else:
            # The type test keeps True apart from 1.
            same = type(actual) is type(expected) and actual == expected
        if same:
            return None
        return f"{where} is {_repr.repr(actual)}, expected {_repr.repr(expected)}"
    for place, left, right in pairs:
        found = _difference(left, right, tol, place)
        if found:
            return found
    return None


class Expect:
    """Collects failures, so that one check reports everything it found."""

    def __init__(self) -> None:
        """Start without failures."""
        self._failures: list[str] = []
        self._expected_something = False

    def that(self, condition: bool, message: str) -> bool:
        """Record ``message`` as a failure unless ``condition`` holds."""
        self._expected_something = True
        if not condition:
            self._failures.append(message)
        return bool(condition)

    def equal(self, actual: Any, expected: Any, what: str) -> bool:
        """Expect equal values; ``12`` equals ``12.0``, ``True`` is not ``1``."""
        return self.close(actual, expected, what, tol=0)

    def close(self, actual: Any, expected: Any, what: str, tol: float = 0.005) -> bool:
        """Expect equal values, with a tolerance on the numbers inside them."""
        found = _difference(actual, expected, tol, "value")
        return self.that(found is None, f"{what}: {found}")

    def result(self) -> CheckResult:
        """Return the verdict on what was expected so far.

        Without any expectation there is no verdict: that is a defect of the
        checker, which would otherwise pass every program.
        """
        if not self._expected_something:
            raise RuntimeError("no expectation was checked")
        return CheckResult(not self._failures, tuple(self._failures))


def _parse_json(text: str) -> Any:
    """Parse strict JSON: ``NaN`` and ``Infinity`` are refused."""

    def refuse(name: str) -> None:
        """Reject a constant that JSON does not have."""
        raise ValueError(f"{name} is not JSON")

    return json.loads(text, parse_constant=refuse)


def load_json(path: Path) -> Any | None:
    """Return the JSON value in a file, ``None`` when missing or not JSON."""
    try:
        return _parse_json(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return None


def load_jsonl(path: Path) -> list | None:
    """Return the values of a JSON Lines file, without its blank lines.

    The result is ``None`` when the file is missing or a line is not JSON.
    """
    try:
        # Not splitlines(): it also splits at characters legal inside JSON.
        lines = path.read_text(encoding="utf-8-sig").split("\n")
        return [_parse_json(line) for line in lines if line.strip()]
    except (OSError, ValueError, RecursionError):
        return None

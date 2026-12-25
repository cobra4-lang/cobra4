"""Summarise app.log into digest.json."""

import json
import re
from collections import Counter

LEVELS = ("DEBUG", "INFO", "WARN", "ERROR")

# A well-formed entry. ASCII digit classes are used on purpose, because \d
# would also accept digits from other scripts. DOTALL lets the message hold
# any character, since lines are split on "\n" only.
ENTRY = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z) "
    r"(DEBUG|INFO|WARN|ERROR) "
    r"([^ :]+): "
    r"(.+)",
    re.DOTALL,
)


def read_lines(path):
    """Return the lines of a UTF-8 file without their line terminators.

    str.splitlines is avoided: it also breaks on characters such as U+2028,
    which are legitimate content inside a message.
    """
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        lines = handle.read().split("\n")
    # The final newline produces one empty trailing element, not a line.
    if lines and lines[-1] == "":
        lines.pop()
    return [line[:-1] if line.endswith("\r") else line for line in lines]


def digest(lines):
    """Build the digest dictionary from the log lines."""
    levels = dict.fromkeys(LEVELS, 0)
    errors = Counter()
    messages = set()
    timestamps = []
    malformed = 0

    for line in lines:
        # Continuation lines are ignored whatever they contain.
        if line.startswith((" ", "\t")):
            continue
        match = ENTRY.fullmatch(line)
        if match is None:
            malformed += 1
            continue
        stamp, level, component, message = match.groups()
        timestamps.append(stamp)
        levels[level] += 1
        if level == "ERROR":
            errors[component] += 1
            messages.add(re.sub(r"[0-9]+", "<n>", message))

    # Most errors first, then component name by code point.
    top = sorted(errors.items(), key=lambda item: (-item[1], item[0]))[:3]

    # The fixed timestamp format makes string order equal to time order.
    # With no entries at all there is no timestamp to report, hence null.
    return {
        "entries": len(timestamps),
        "malformed": malformed,
        "levels": levels,
        "first": min(timestamps, default=None),
        "last": max(timestamps, default=None),
        "top_error_components": [
            {"component": name, "errors": count} for name, count in top
        ],
        "error_messages": sorted(messages),
    }


def main():
    """Read app.log and write digest.json in the current directory."""
    result = digest(read_lines("app.log"))
    with open("digest.json", "w", encoding="utf-8") as handle:
        json.dump(result, handle)


if __name__ == "__main__":
    main()

"""Summarise app.log into digest.json."""

import collections
import json
import re

LEVELS = ("DEBUG", "INFO", "WARN", "ERROR")

# Timestamp, level, component without spaces or colons, then the message.
ENTRY = re.compile(
    r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ) (DEBUG|INFO|WARN|ERROR) ([^ :]+): (.+)",
    re.ASCII,
)


def read_log(path):
    """Return the entries, as tuples, and the number of malformed lines."""
    entries, malformed = [], 0
    with open(path, encoding="utf-8") as source:
        for line in source.read().split("\n"):
            # The final newline leaves one empty string behind.
            if not line:
                continue
            if line.startswith((" ", "\t")):
                continue  # continuation
            match = ENTRY.fullmatch(line)
            if match:
                entries.append(match.groups())
            else:
                malformed += 1
    return entries, malformed


def digest(entries, malformed):
    """Build the digest from the parsed entries."""
    stamps = [stamp for stamp, _level, _component, _message in entries]
    levels = dict.fromkeys(LEVELS, 0)
    errors = collections.Counter()
    messages = set()
    for _stamp, level, component, message in entries:
        levels[level] = levels.get(level, 0) + 1
        if level == "ERROR":
            errors[component] += 1
            messages.add(re.sub(r"[0-9]+", "<n>", message))
    # Most errors first, then by name.
    top = sorted(errors.items(), key=lambda item: (-item[1], item[0]))[:3]
    return {
        "entries": len(entries),
        "malformed": malformed,
        "levels": levels,
        # Timestamps of one fixed format sort as text.
        "first": min(stamps),
        "last": max(stamps),
        "top_error_components": [
            {"component": name, "errors": count} for name, count in top
        ],
        "error_messages": sorted(messages),
    }


def main():
    """Read the log and write the digest."""
    entries, malformed = read_log("app.log")
    with open("digest.json", "w", encoding="utf-8") as target:
        json.dump(digest(entries, malformed), target, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()

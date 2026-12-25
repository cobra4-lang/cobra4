"""Print the most frequent words of a UTF-8 text file.

Usage: solution.py FILE [--top N] [--min-length L] [--ignore-case]
Exit status: 0 on success, 1 if the file cannot be read, 2 on a usage error.
"""

import re
import sys
from collections import Counter

# A word is a longest run of ASCII letters; everything else separates words.
WORD_PATTERN = re.compile(r"[A-Za-z]+")
# Option values use the ASCII digits only (no sign, spaces or underscores).
NUMBER_PATTERN = re.compile(r"[0-9]+")


class UsageError(Exception):
    """Raised when the command line is malformed."""


def parse_number(text):
    """Convert a validated option value to an int.

    Very long digit strings are capped: no file can hold that many words, and
    int() refuses to convert strings of several thousand digits.
    """
    if not NUMBER_PATTERN.fullmatch(text):
        raise UsageError("not a non-negative integer: " + repr(text))
    digits = text.lstrip("0") or "0"
    return int(digits) if len(digits) <= 18 else 10 ** 18


def parse_arguments(arguments):
    """Return (path, top, min_length, ignore_case) from the argument list."""
    path = None
    values = {"--top": 5, "--min-length": 0}
    ignore_case = False

    remaining = iter(arguments)
    for argument in remaining:
        if argument in values:
            # The value is whatever follows the option; it is checked every
            # time, even if a later occurrence replaces it.
            value = next(remaining, None)
            if value is None:
                raise UsageError("missing value for " + argument)
            values[argument] = parse_number(value)
        elif argument == "--ignore-case":
            ignore_case = True
        elif argument.startswith("-") and len(argument) > 1:
            raise UsageError("unknown option: " + argument)
        elif path is None:
            path = argument
        else:
            raise UsageError("unexpected argument: " + argument)

    if path is None:
        raise UsageError("missing FILE")
    return path, values["--top"], values["--min-length"], ignore_case


def count_words(text, min_length, ignore_case):
    """Count the words of text that have at least min_length letters."""
    words = WORD_PATTERN.findall(text)
    # Lower-case after splitting, so that non-ASCII characters whose lower-case
    # form is an ASCII letter still act as separators.
    if ignore_case:
        words = map(str.lower, words)
    return Counter(word for word in words if len(word) >= min_length)


def report_error(message):
    """Write a message to standard error, keeping file names unaltered."""
    sys.stderr.buffer.write((message + "\n").encode("utf-8", "replace"))


def main(arguments):
    """Run the tool and return its exit status."""
    try:
        path, top, min_length, ignore_case = parse_arguments(arguments)
    except UsageError as error:
        report_error("usage error: " + str(error))
        return 2

    try:
        # Invalid bytes become a replacement character, which separates words.
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except (OSError, ValueError) as error:
        reason = getattr(error, "strerror", None) or str(error)
        report_error("cannot read " + path + ": " + reason)
        return 1

    counts = count_words(text, min_length, ignore_case)
    # Highest count first, then ascending character-code order.
    ranking = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    for word, count in ranking[:top]:
        print(count, word)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

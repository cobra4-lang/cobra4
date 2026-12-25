"""Print the most frequent words of a text file."""

import argparse
import re
import sys
from collections import Counter
from pathlib import Path


def count_argument(text: str) -> int:
    """Read a non-negative integer written with digits only."""
    if not re.fullmatch(r"[0-9]+", text):
        raise argparse.ArgumentTypeError(f"not a non-negative integer: {text!r}")
    return int(text)


def parse_arguments() -> argparse.Namespace:
    """Read the command line; argparse ends with status 2 when it is wrong."""
    # No --help and no abbreviations: only the three documented options exist.
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("file")
    parser.add_argument("--top", type=count_argument, default=5)
    parser.add_argument("--min-length", type=count_argument, default=0)
    parser.add_argument("--ignore-case", action="store_true")
    return parser.parse_args()


def main() -> None:
    """Count the words and print the most frequent ones."""
    args = parse_arguments()
    try:
        text = Path(args.file).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        print(f"cannot read {args.file}: {error}", file=sys.stderr)
        sys.exit(1)
    words = re.findall(r"[A-Za-z]+", text)
    if args.ignore_case:
        words = [word.lower() for word in words]
    counts = Counter(word for word in words if len(word) >= args.min_length)
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    for word, count in ordered[: args.top]:
        print(count, word)


if __name__ == "__main__":
    main()

"""Read shape commands from commands.txt and write a summary to shapes.json."""

import json
import math
import re
from fractions import Fraction

# A number is ASCII digits, optionally followed by a point and more digits.
NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?")

# How many arguments each command takes.
ARITY = {"circle": 1, "rect": 2, "square": 1, "triangle": 3, "scale": 1}


def parse_number(word):
    """Return the exact value of a positive number, or None if it is invalid."""
    if not NUMBER.fullmatch(word):
        return None
    # Exact fractions avoid rounding errors in the triangle inequality test.
    value = Fraction(word)
    return value if value > 0 else None


def parse_command(text):
    """Return (name, values) for a valid command line, or None for an error."""
    words = [w for w in text.split(" ") if w]
    name, args = words[0], words[1:]
    if ARITY.get(name) != len(args):
        return None
    values = [parse_number(w) for w in args]
    if any(v is None for v in values):
        return None
    if name == "triangle":
        # Every side must be strictly shorter than the sum of the other two,
        # which is equivalent to twice the longest being below the total.
        if 2 * max(values) >= sum(values):
            return None
    return name, values


def measure(kind, sizes):
    """Return (area, perimeter) for a shape whose sizes are already scaled."""
    if kind == "circle":
        radius = float(sizes[0])
        return math.pi * radius * radius, 2 * math.pi * radius
    if kind == "rect":
        width, height = sizes
        return width * height, 2 * (width + height)
    if kind == "square":
        side = sizes[0]
        return side * side, 4 * side
    # Triangle: Heron's formula, with the product under the root kept exact.
    a, b, c = sizes
    s = (a + b + c) / 2
    return math.sqrt(s * (s - a) * (s - b) * (s - c)), a + b + c


def process(lines):
    """Turn the input lines into the output object."""
    shapes, errors, areas = [], [], []
    factor = Fraction(1)
    best_area, largest = None, None

    for number, line in enumerate(lines, start=1):
        # Only spaces are trimmed; other characters are part of the line.
        text = line.strip(" ")
        if not text or text.startswith("#"):
            continue

        command = parse_command(text)
        if command is None:
            errors.append({"line": number, "text": text})
            continue

        name, values = command
        if name == "scale":
            factor = values[0]
            continue

        area, perimeter = measure(name, [v * factor for v in values])
        areas.append(float(area))
        shapes.append({
            "line": number,
            "kind": name,
            "area": float(area),
            "perimeter": float(perimeter),
        })
        # A strict comparison keeps the first of several equally large shapes.
        if best_area is None or area > best_area:
            best_area, largest = area, f"{name} at line {number}"

    return {
        "shapes": shapes,
        "errors": errors,
        "total_area": math.fsum(areas),
        "largest": largest,
    }


def main():
    """Read the input file, process it and write the JSON result."""
    # newline="" keeps line endings intact so that only LF separates lines.
    # Undecodable bytes are replaced so that a bad line cannot abort the run.
    with open("commands.txt", encoding="utf-8-sig", errors="replace",
              newline="") as source:
        content = source.read()
    lines = [line.removesuffix("\r") for line in content.split("\n")]

    with open("shapes.json", "w", encoding="utf-8") as target:
        json.dump(process(lines), target, ensure_ascii=False)


if __name__ == "__main__":
    main()

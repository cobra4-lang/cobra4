"""Turn the shape commands of commands.txt into shapes.json."""

import json
import math
import re
from pathlib import Path

# Plain decimal notation only: no sign, no exponent, no bare point.
NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?")
# How many numbers each command takes.
ARITY = {"circle": 1, "rect": 2, "square": 1, "triangle": 3, "scale": 1}


def parse_number(token: str) -> float | None:
    """Return the positive number a word stands for, else ``None``."""
    if not NUMBER.fullmatch(token):
        return None
    value = float(token)
    return value if value > 0 else None


def is_triangle(sizes: list[float]) -> bool:
    """Tell whether every side is shorter than the sum of the other two."""
    return 2 * max(sizes) < sum(sizes)


def parse_command(line: str) -> tuple[str, list[float]] | None:
    """Return the command word and its numbers, ``None`` for an error line."""
    kind, *tokens = line.split()
    if ARITY.get(kind) != len(tokens):
        return None
    sizes = [parse_number(token) for token in tokens]
    if None in sizes:
        return None
    if kind == "triangle" and not is_triangle(sizes):
        return None
    return kind, sizes


def measure(kind: str, sizes: list[float]) -> tuple[float, float]:
    """Return the area and the perimeter of a shape."""
    if kind == "circle":
        return math.pi * sizes[0] ** 2, 2 * math.pi * sizes[0]
    if kind == "square":
        return sizes[0] ** 2, 4 * sizes[0]
    if kind == "rect":
        return sizes[0] * sizes[1], 2 * (sizes[0] + sizes[1])
    half = sum(sizes) / 2
    return math.sqrt(half * math.prod(half - side for side in sizes)), sum(sizes)


def rounded(value: float) -> float:
    """Round a measure for the report."""
    return round(value, 3)


def main() -> None:
    """Read the commands, collect shapes and errors, write the report."""
    factor = 1.0
    shapes = []  # (line, kind, area, perimeter), not rounded
    errors = []
    text = Path("commands.txt").read_text(encoding="utf-8")
    for number, line in enumerate(text.split("\n"), start=1):
        # Blank lines and comments are numbered but carry no command.
        if not line.strip() or line.strip().startswith("#"):
            continue
        command = parse_command(line)
        if command is None:
            errors.append({"line": number, "text": line.strip()})
            continue
        kind, sizes = command
        if kind == "scale":
            factor = sizes[0]
            continue
        area, perimeter = measure(kind, [size * factor for size in sizes])
        shapes.append((number, kind, area, perimeter))
    # max() keeps the first of equally large shapes.
    best = max(shapes, key=lambda shape: shape[2], default=None)
    report = {
        "shapes": [
            {
                "line": number,
                "kind": kind,
                "area": rounded(area),
                "perimeter": rounded(perimeter),
            }
            for number, kind, area, perimeter in shapes
        ],
        "errors": errors,
        "total_area": rounded(sum(shape[2] for shape in shapes)),
        "largest": f"{best[1]} at line {best[0]}" if best else None,
    }
    Path("shapes.json").write_text(
        json.dumps(report, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()

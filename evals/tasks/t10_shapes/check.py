"""Checker of t10_shapes: model the shapes of a command file."""

import math
from pathlib import Path

from evals.harness.api import Expect, load_json

DATA = Path(__file__).with_name("check_data")

# What each unseen file holds: (line, kind, sizes after scaling) ...
MIXED_SHAPES = [
    (2, "circle", (2.5,)),
    (3, "rect", (3, 8)),
    (5, "circle", (1,)),
    (8, "square", (3,)),
    (9, "triangle", (6, 8, 10)),
    (12, "circle", (7.5,)),
    (18, "triangle", (21, 25.5, 27.75)),
    (20, "rect", (2.5, 3.5)),
    (42, "circle", (40,)),
    (43, "rect", (64, 100)),
    (44, "triangle", (4, 6, 8)),
    (45, "square", (80,)),
    (46, "rect", (6, 16)),
    (47, "triangle", (8, 8, 8)),
    (48, "triangle", (20, 20, 1)),
    (63, "square", (2,)),
    (65, "square", (7,)),
    (66, "circle", (2.5,)),
    (67, "rect", (0.25, 8)),
    (68, "triangle", (1, 2, 2.999)),
    (69, "square", (0.02,)),
    (70, "square", (0.02,)),
    (71, "square", (0.02,)),
    (72, "square", (0.02,)),
    (73, "square", (0.02,)),
    (74, "square", (0.02,)),
    (75, "square", (0.02,)),
    (76, "square", (0.02,)),
    (77, "square", (0.02,)),
    (78, "square", (0.02,)),
    (79, "square", (0.02,)),
    (80, "square", (0.02,)),
]
# ... and (line, trimmed text) of each error line.
MIXED_ERRORS = [
    (13, "scale 0"),
    (14, "scale -2"),
    (15, "scale abc"),
    (16, "scale"),
    (17, "scale 1 2"),
    (22, "rect  4   -1"),
    (23, "circle 0"),
    (24, "circle -1"),
    (25, "square 0.0"),
    (26, "square abc"),
    (27, "circle 1e3"),
    (28, "rect nan 2"),
    (29, "square +3"),
    (30, "square .5"),
    (31, "square 3."),
    (32, "circle"),
    (33, "rect 1 2 3"),
    (34, "triangle 1 2"),
    (35, "triangle 1 2 3"),
    (36, "triangle 1.5 4 2.5"),
    (37, "triangle 10 2 3"),
    (38, "hexagon 2"),
    (39, "Circle 2"),
    (40, "esagono è 3"),
    (41, "square 2 # lato"),
    (50, "circle 1 2"),
    (51, "rect 2"),
    (52, "square"),
    (53, "square 1 2"),
    (54, "triangle 3 3 3 3"),
    (55, "triangle 5 2 3"),
    (56, "squares 2"),
    (57, "Scale 5"),
    (58, "scale 1e1"),
    (59, "scale +2"),
    (60, "circle inf"),
    (61, "square 1_000"),
    (62, "square 2,5"),
]
# Equally large shapes: the first one wins, whatever its kind.
SCENARIOS = [
    ("mixed.txt", MIXED_SHAPES, MIXED_ERRORS, "rect at line 43"),
    (
        "no_shape.txt",
        [],
        [(2, "circle 0"), (4, "triangle 1 1 5"), (6, "pentagon 2")],
        None,
    ),
    (
        "tie.txt",
        [
            (1, "rect", (0.5, 30)),
            (2, "square", (4,)),
            (3, "rect", (2, 8)),
            (4, "circle", (2,)),
            (5, "triangle", (3, 4, 5)),
        ],
        [],
        "square at line 2",
    ),
]


def _measure(kind: str, sizes: tuple) -> tuple[float, float]:
    """Return the area and the perimeter of a shape."""
    if kind == "circle":
        return math.pi * sizes[0] ** 2, 2 * math.pi * sizes[0]
    if kind == "square":
        return sizes[0] ** 2, 4 * sizes[0]
    if kind == "rect":
        return sizes[0] * sizes[1], 2 * (sizes[0] + sizes[1])
    half = sum(sizes) / 2
    return math.sqrt(half * math.prod(half - side for side in sizes)), sum(sizes)


def _number(expect: Expect, actual, expected: float, what: str) -> None:
    """Expect a number close to ``expected``, with at most three decimals."""
    expect.close(actual, expected, what, tol=0.002)
    if isinstance(actual, float):
        expect.that(
            abs(round(actual, 3) - actual) <= 1e-9,
            f"{what}: {actual} has more than three decimals",
        )


def _check_output(expect: Expect, name: str, got, shapes, errors, largest) -> None:
    """Compare one ``shapes.json`` with what its input file holds."""
    if not expect.that(
        isinstance(got, dict), f"{name}: shapes.json is missing or not a JSON object"
    ):
        got = {}
    expect.equal(
        sorted(got),
        ["errors", "largest", "shapes", "total_area"],
        f"{name}: keys of shapes.json",
    )
    listed = got.get("shapes")
    entries = listed if isinstance(listed, list) else []
    entries = [entry for entry in entries if isinstance(entry, dict)]
    expect.equal(
        [[entry.get("line"), entry.get("kind")] for entry in entries],
        [[line, kind] for line, kind, _sizes in shapes],
        f"{name}: line and kind of the shapes",
    )
    expect.that(
        isinstance(listed, list) and len(listed) == len(entries),
        f"{name}: shapes must be an array of objects",
    )
    by_line = {
        entry["line"]: entry
        for entry in entries
        if isinstance(entry.get("line"), (int, float))
    }
    total = 0.0
    for line, kind, sizes in shapes:
        area, perimeter = _measure(kind, sizes)
        total += area
        entry = by_line.get(line, {})
        expect.equal(
            sorted(entry),
            ["area", "kind", "line", "perimeter"],
            f"{name}: keys of the shape of line {line}",
        )
        _number(expect, entry.get("area"), area, f"{name}: area of line {line}")
        _number(
            expect,
            entry.get("perimeter"),
            perimeter,
            f"{name}: perimeter of line {line}",
        )
    _number(expect, got.get("total_area"), total, f"{name}: total_area")
    expect.equal(got.get("largest"), largest, f"{name}: largest")
    expect.equal(
        got.get("errors"),
        [{"line": line, "text": text} for line, text in errors],
        f"{name}: errors",
    )


def check(sol):
    """Run the program on three command files it has not seen."""
    expect = Expect()
    output = sol.workdir / "shapes.json"
    timed_out = False
    for name, shapes, errors, largest in SCENARIOS:
        # One hang is enough: do not wait for it once per file.
        if timed_out:
            expect.that(False, f"{name}: not run after a run that never ended")
            continue
        (sol.workdir / "commands.txt").write_bytes((DATA / name).read_bytes())
        output.unlink(missing_ok=True)
        outcome = sol.run(timeout=10)
        timed_out = outcome.returncode is None
        expect.equal(outcome.returncode, 0, f"{name}: exit status")
        _check_output(expect, name, load_json(output), shapes, errors, largest)
    return expect.result()

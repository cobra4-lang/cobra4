"""The checker of t10_shapes accepts the reference and rejects wrong ones."""

import pytest

from evals.harness.testing import check_python_source, reference_source

ID = "t10_shapes"


def _fails(old: str, new: str, word: str) -> None:
    """Expect the reference with ``old`` replaced by ``new`` to fail on ``word``."""
    wrong = reference_source(ID).replace(old, new)
    assert wrong != reference_source(ID)
    result = check_python_source(ID, wrong)
    assert not result.passed
    assert word in " ".join(result.failures), result.failures


def test_reference_solution_passes():
    result = check_python_source(ID, reference_source(ID))
    assert result.passed, result.failures


def test_empty_program_fails():
    assert not check_python_source(ID, "").passed


def test_scale_applied_to_the_area_fails():
    _fails(
        "area, perimeter = measure(kind, [size * factor for size in sizes])",
        "area, perimeter = measure(kind, sizes)\n        area *= factor",
        "area",
    )


def test_impossible_triangle_accepted_fails():
    _fails("return 2 * max(sizes) < sum(sizes)", "return True", "errors")


def test_degenerate_triangle_accepted_fails():
    _fails("2 * max(sizes) < sum(sizes)", "2 * max(sizes) <= sum(sizes)", "errors")


def test_cumulative_scale_fails():
    _fails("factor = sizes[0]", "factor *= sizes[0]", "area")


def test_lenient_number_syntax_fails():
    _fails(
        "if not NUMBER.fullmatch(token):",
        "if not (token.replace('.', '').isdigit() or 'e' in token or '+' in token):",
        "errors",
    )


def test_untrimmed_error_text_fails():
    _fails('"text": line.strip()', '"text": line', "errors")


def test_collapsed_error_text_fails():
    _fails('"text": line.strip()', '"text": " ".join(line.split())', "errors")


def test_last_shape_wins_a_tie_fails():
    _fails("max(shapes, ", "max(reversed(shapes), ", "largest")


@pytest.mark.parametrize(
    "old, new, word",
    [
        (
            "max(shapes, key=lambda shape: shape[2], default=None)",
            "min(shapes, key=lambda shape: (-shape[2], shape[1]), default=None)",
            "largest",
        ),
        ("key=lambda shape: shape[2]", "key=lambda shape: shape[3]", "largest"),
        (
            "rounded(sum(shape[2] for shape in shapes))",
            "rounded(sum(rounded(shape[2]) for shape in shapes))",
            "total_area",
        ),
        (
            "if ARITY.get(kind) != len(tokens):",
            "if kind not in ARITY or len(tokens) < ARITY[kind]:",
            "errors",
        ),
        ('line.strip().startswith("#")', 'line.strip().startswith("# ")', "errors"),
    ],
    ids=["tie-by-kind", "by-perimeter", "sum-of-rounded", "extra-words", "comment"],
)
def test_careless_rule_fails(old, new, word):
    _fails(old, new, word)


def test_approximate_pi_fails():
    _fails("math.pi", "3.14159", "area")


@pytest.mark.parametrize(
    "old, new, word",
    [
        ("key=lambda shape: shape[2]", "key=lambda s: round(s[2], 3)", "largest"),
        ('r"[0-9]+(?:\\.[0-9]+)?"', 'r"\\d+(?:\\.\\d+)?"', "errors"),
        ('r"[0-9]+(?:\\.[0-9]+)?"', 'r"[0-9]+(?:\\.[0-9]+)*"', "errors"),
    ],
    ids=["largest-from-rounded", "any-digits", "several-points"],
)
def test_reviewed_mistake_fails(old, new, word):
    _fails(old, new, word)

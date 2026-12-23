"""The checker of t11_cli_tool accepts the reference and rejects wrong ones."""

import pytest

from evals.harness.testing import check_python_source, reference_source

ID = "t11_cli_tool"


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


def test_ties_in_order_of_appearance_fail():
    _fails("(-item[1], item[0])", "-item[1]", "output")


def test_unknown_option_accepted_fails():
    _fails("parser.parse_args()", "parser.parse_known_args()[0]", "status 2")


def test_unicode_letters_in_words_fail():
    _fails('r"[A-Za-z]+"', r'r"[^\W\d_]+"', "output")


def test_case_always_folded_fails():
    _fails("if args.ignore_case:", "if True:", "output")


def test_top_zero_read_as_the_default_fails():
    _fails("[: args.top]", "[: args.top or 5]", "--top 0")


def test_missing_file_reported_as_usage_error_fails():
    _fails("sys.exit(1)", "sys.exit(2)", "status 1")


@pytest.mark.parametrize(
    "old, new, word",
    [
        ("type=count_argument, default=5", "type=int, default=5", "status 2"),
        ('r"[0-9]+"', 'r"[1-9][0-9]*"', "status 0"),
        ('read_text(encoding="utf-8")', 'read_text(encoding="cp1252")', "output"),
    ],
    ids=["lax-number", "zero-refused", "default-encoding"],
)
def test_careless_rule_fails(old, new, word):
    _fails(old, new, word)


# The values an option was given, in the order of the command line.
GIVEN = "[int(v) for p, v in zip(sys.argv, sys.argv[1:]) if p == '{}']"


@pytest.mark.parametrize(
    "pick",
    ["max({})", "min({})", "{}[0]"],
    ids=["largest-wins", "smallest-wins", "first-wins"],
)
@pytest.mark.parametrize("option", ["--top", "--min-length"])
def test_wrong_repeated_option_fails(option, pick):
    name = option[2:].replace("-", "_")
    values = GIVEN.format(option)
    _fails(
        "return parser.parse_args()",
        "args = parser.parse_args()\n"
        f"    if {values}:\n"
        f"        args.{name} = {pick.format(values)}\n"
        "    return args",
        "output",
    )


def test_lax_length_value_fails():
    _fails(
        '"--min-length", type=count_argument',
        '"--min-length", type=lambda t: int(t) if int(t) >= 0 else int("x")',
        "status 2",
    )


def test_text_lowered_before_splitting_fails():
    _fails(
        'r"[A-Za-z]+", text)',
        'r"[A-Za-z]+", text.lower() if args.ignore_case else text)',
        "output",
    )


def test_only_the_last_value_checked_fails():
    _fails(
        "return parser.parse_args()",
        "argv = sys.argv[1:]\n"
        "    for name in ('--top', '--min-length'):\n"
        "        while argv.count(name) > 1:\n"
        "            del argv[argv.index(name) : argv.index(name) + 2]\n"
        "    return parser.parse_args(argv)",
        "status 2",
    )


# The line of the reference in front of which the value mistakes are planted.
VALUE_CHECK = 'if not re.fullmatch(r"[0-9]+", text):'


@pytest.mark.parametrize(
    "mistake",
    [
        "if text.isalpha():\n        sys.exit(1)",
        "if text.isalpha():\n        return 5",
        "if re.fullmatch(r'[0-9]+[.][0-9]+', text):\n        return int(float(text))",
        "if text.isdecimal():\n        return int(text)",
    ],
    ids=["crash-on-word", "word-ignored", "decimal-truncated", "any-digits"],
)
def test_lenient_or_fragile_value_fails(mistake):
    _fails(VALUE_CHECK, f"{mistake}\n    {VALUE_CHECK}", "status 2")


def test_crash_on_a_file_without_words_fails():
    _fails(
        'words = re.findall(r"[A-Za-z]+", text)',
        'words = re.findall(r"[A-Za-z]+", text)\n'
        "    if text and not words:\n"
        "        sys.exit(1)",
        "numeri.txt",
    )


def test_short_unknown_option_accepted_fails():
    _fails(
        "return parser.parse_args()",
        'return parser.parse_args([a for a in sys.argv[1:] if a != "-x"])',
        "status 2",
    )

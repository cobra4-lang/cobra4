"""Tests of the contract runner: the file format, the comparison, the sentences.

Every contract used here is written to a temporary directory by the test that
needs it. The deliberately wrong ones prove that the runner notices: a suite
that cannot fail proves nothing.
"""

from pathlib import Path

import pytest

from tests.contract.runner import (
    ContractError,
    Diagnostic,
    ExpectedDiagnostic,
    parse_contract,
    parse_diagnostics,
)


def write_contract(folder: Path, text: str, name: str = "sample.c4") -> Path:
    """Write a contract file below ``folder`` and return its path."""
    path = folder / "contracts" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# ---------- The file format ----------


def test_every_directive_of_a_run_contract_is_parsed(tmp_path):
    """Each directive a running program may carry ends up in its field."""
    text = """\
#: row S3, CMD:run
#: args A B "C D"
#: env GREETING=hello = world
#: env EMPTY=
#: stdin
#| first
#|
#|   indented
#: file data/in.txt
#| one line
#: file empty.txt
#: exit 3
#: stdout
#| out
#: stderr-has some text
#: stderr-has other text
#: timeout 2.5
print("out")
"""
    contract = parse_contract(write_contract(tmp_path, text))
    assert contract.rows == ("S3", "CMD:run")
    assert contract.check is False
    assert contract.args == ("A", "B", "C D")
    assert contract.env == {"GREETING": "hello = world", "EMPTY": ""}
    assert contract.stdin == "first\n\n  indented\n"
    assert contract.files == {"data/in.txt": "one line\n", "empty.txt": ""}
    assert contract.exit_status == 3
    assert contract.stdout == "out\n"
    assert contract.stderr_has == ("some text", "other text")
    assert contract.expected == ()
    assert contract.timeout == 2.5
    assert contract.source == text


def test_every_directive_of_a_check_contract_is_parsed(tmp_path):
    """Expected findings keep their severity, line, identifier and text."""
    text = """\
#: row C1
#: check
#: exit 2
#: error 7 [E012] a message
#: error 8 [not a code] is text
#: warning 9 a warning
#: warning 9 [W003] another
"""
    contract = parse_contract(write_contract(tmp_path, text))
    assert contract.check is True
    assert contract.exit_status == 2
    assert contract.expected == (
        ExpectedDiagnostic("error", 7, "E012", "a message"),
        ExpectedDiagnostic("error", 8, None, "[not a code] is text"),
        ExpectedDiagnostic("warning", 9, None, "a warning"),
        ExpectedDiagnostic("warning", 9, "W003", "another"),
    )


def test_defaults(tmp_path):
    """A contract that only names its row runs and must end with status 0."""
    contract = parse_contract(write_contract(tmp_path, "#: row S3\nprint(1)\n"))
    assert contract.check is False
    assert contract.exit_status == 0
    assert contract.stdin is None
    assert contract.stdout is None
    assert contract.timeout == 20


@pytest.mark.parametrize("line", ["#: error 3 boom\n#: exit 2", "#: warning 3 hmm"])
def test_an_expected_finding_makes_a_check_contract(tmp_path, line):
    """``#: check`` may be left out when a finding is expected."""
    contract = parse_contract(write_contract(tmp_path, f"#: row C1\n{line}\n"))
    assert contract.check is True


def test_windows_line_ends_and_byte_order_mark(tmp_path):
    """A checkout with CRLF line ends, or a marked file, parses the same."""
    path = write_contract(tmp_path, "")
    path.write_bytes(b"\xef\xbb\xbf#: row L1\r\n#: stdout\r\n#| a\r\nprint('a')\r\n")
    contract = parse_contract(path)
    assert contract.rows == ("L1",)
    assert contract.stdout == "a\n"


def test_only_column_one_starts_a_directive(tmp_path):
    """An indented or ordinary comment stays a comment."""
    text = "#: row S3\n  #: nonsense\n# plain\nprint(1)  #: nonsense\n"
    assert parse_contract(write_contract(tmp_path, text)).rows == ("S3",)


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("print(1)\n", "no '#: row'"),
        ("#: row\n", "row"),
        ("#: row S3,\n", "row"),
        ("#: row S3\n#: row S4\n", "twice"),
        ("#: row S3\n#: colour red\n", "unknown directive 'colour'"),
        ("#: row S3\n#:exit 1\n", "malformed"),
        ("#: row S3\n#| text\n", "does not follow"),
        ("#: row S3\n#: stdout\nprint(1)\n#| late\n", "does not follow"),
        ("#: row S3\n#: stdout\n#|text\n", "one space"),
        ("#: row S3\n#: stdout text\n", "'#| '"),
        ("#: row S3\n#: stdin text\n", "'#| '"),
        ("#: row S3\n#: check now\n", "check"),
        ('#: row S3\n#: args "open\n', "args"),
        ("#: row S3\n#: env NAME\n", "NAME=VALUE"),
        ("#: row S3\n#: env A=1\n#: env A=2\n", "twice"),
        ("#: row S3\n#: exit one\n", "exit"),
        ("#: row S3\n#: exit 256\n", "exit"),
        ("#: row S3\n#: timeout 0\n", "timeout"),
        ("#: row S3\n#: timeout nan\n", "timeout"),
        ("#: row S3\n#: stderr-has\n", "stderr-has"),
        ("#: row C1\n#: exit 2\n#: error boom\n", "error"),
        ("#: row C1\n#: exit 2\n#: error 0 boom\n", "error"),
        ("#: row C1\n#: exit 2\n#: error 3 [E002]\n", "error"),
        ("#: row C1\n#: error 3 boom\n", "'#: exit'"),
        ("#: row C1\n#: check\n#: args A\n", "args"),
        ("#: row C1\n#: check\n#: stdin\n", "stdin"),
        ("#: row C1\n#: warning 3 hmm\n#: stdout\n", "stdout"),
    ],
)
def test_a_malformed_contract_is_rejected(tmp_path, text, reason):
    """A mistake in a contract is an error that names the file, never ignored."""
    with pytest.raises(ContractError) as caught:
        parse_contract(write_contract(tmp_path, text))
    assert reason in str(caught.value)
    assert "sample.c4" in str(caught.value)


@pytest.mark.parametrize(
    "name",
    [
        "",
        "../x",
        "a/../../x",
        "a/..",
        "./x",
        "a//x",
        "a/",
        "/x",
        "C:/x",
        "C:x",
        "x:stream",
        "..\\x",
        "\\\\server\\share\\x",
        "~/x",
        "x.",
        "x ",
        "NUL",
        "aux.txt",
        "sample.c4",
        "SAMPLE.c4",
    ],
)
def test_a_file_name_that_is_not_safe_is_rejected(tmp_path, name):
    """``#: file`` writes below the program's directory, on every platform."""
    text = f"#: row S10\n#: file {name}\n#| text\n"
    with pytest.raises(ContractError, match="file"):
        parse_contract(write_contract(tmp_path, text))


@pytest.mark.parametrize("second", ["a.txt", "A.TXT", "a.txt/b"])
def test_files_that_collide_are_rejected(tmp_path, second):
    """Two files with one name, or a file used as a directory, are a mistake."""
    text = f"#: row S10\n#: file a.txt\n#| 1\n#: file {second}\n#| 2\n"
    with pytest.raises(ContractError, match="file"):
        parse_contract(write_contract(tmp_path, text))


def test_a_contract_that_is_not_utf8_is_rejected(tmp_path):
    """The format is UTF-8; anything else is reported with the file's name."""
    path = write_contract(tmp_path, "")
    path.write_bytes(b"#: row L1\nprint('\xe9')\n")
    with pytest.raises(ContractError, match="UTF-8"):
        parse_contract(path)


# ---------- What `c4 check` prints (text captured from the command) ----------

SYNTAX_ERROR = """\
error: unexpected ')'; expected one of ['ADDSUB_OP', 'LBRACE', 'LPAR', 'LSQB', 'NAME', 'NUMBER']
  --> syn.c4:3:7
   |
   3 |   x = )
   |       ^
help: blocks are delimited with `{ ... }` (e.g. `fn greet() { ... }`)
"""

FINDINGS = """\
ERROR [E002] at 1:1: invalid assignment target
ERROR [E002] at 2:1: invalid assignment target
WARNING [W003] at 2:10: undefined name 'x'
WARNING [W003] at 3:7: undefined name 'nope'
target2.c4: 2 error(s), 2 warning(s)
"""

WARNINGS = """\
WARNING [W003] at 2:7: undefined name 'nope'
WARNING [T005] at 4:3: argument 1 ('a') of 'f': declared int, got str
"""


def test_a_syntax_error_is_read():
    """The first layout: the message, then an arrow with the position."""
    assert parse_diagnostics("", SYNTAX_ERROR) == [
        Diagnostic(
            "error",
            3,
            7,
            None,
            "unexpected ')'; expected one of ['ADDSUB_OP', 'LBRACE', 'LPAR', "
            "'LSQB', 'NAME', 'NUMBER']",
        )
    ]


def test_a_path_with_a_drive_letter_is_read():
    """The colon of a Windows drive does not confuse the position."""
    text = "error: unexpected input\n  --> C:\\work\\a.c4:12:5\n"
    assert parse_diagnostics("", text) == [
        Diagnostic("error", 12, 5, None, "unexpected input")
    ]


def test_findings_of_both_severities_are_read():
    """The second layout carries its severity word and its identifier."""
    assert parse_diagnostics("", FINDINGS) == [
        Diagnostic("error", 1, 1, "E002", "invalid assignment target"),
        Diagnostic("error", 2, 1, "E002", "invalid assignment target"),
        Diagnostic("warning", 2, 10, "W003", "undefined name 'x'"),
        Diagnostic("warning", 3, 7, "W003", "undefined name 'nope'"),
    ]


def test_warnings_of_an_accepted_program_are_read():
    """The summary on standard output is not a finding."""
    assert parse_diagnostics("warn.c4: OK (2 warning(s))\n", WARNINGS) == [
        Diagnostic("warning", 2, 7, "W003", "undefined name 'nope'"),
        Diagnostic(
            "warning", 4, 3, "T005", "argument 1 ('a') of 'f': declared int, got str"
        ),
    ]


def test_a_finding_without_identifier_or_position_is_read():
    """The checker's code can leave either out; the finding is not lost.

    No program is known that provokes these, so this text follows the code
    that prints a finding instead of a captured run.
    """
    text = "ERROR at 4:2: no identifier\nWARNING [W001] at ?:?: no position\n"
    assert parse_diagnostics("", text) == [
        Diagnostic("error", 4, 2, None, "no identifier"),
        Diagnostic("warning", None, None, "W001", "no position"),
    ]


def test_an_accepted_program_has_no_diagnostic():
    """The line that reports success is not a finding."""
    assert parse_diagnostics("ok.c4: OK (0 warning(s))\n", "") == []

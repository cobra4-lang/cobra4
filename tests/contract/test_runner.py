"""Tests of the contract runner: the file format, the comparison, the sentences.

Every contract used here is written to a temporary directory by the test that
needs it. The deliberately wrong ones prove that the runner notices: a suite
that cannot fail proves nothing.
"""

import subprocess
import time
from pathlib import Path

import pytest

from tests.contract.runner import (
    ContractError,
    Diagnostic,
    ExpectedDiagnostic,
    Outcome,
    execute_contract,
    failed_expectations,
    parse_contract,
    parse_diagnostics,
    run_contract,
)

CONTRACTS = Path(__file__).resolve().parent


def write_contract(folder: Path, text: str, name: str = "sample.c4") -> Path:
    """Write a contract file below ``folder`` and return its path."""
    path = folder / "contracts" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def sentences_for(folder: Path, text: str) -> list[str]:
    """Run the contract ``text`` in a fresh directory; return what failed."""
    workdir = folder / "work"
    workdir.mkdir()
    return run_contract(parse_contract(write_contract(folder, text)), workdir)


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


@pytest.mark.parametrize("line", ["#: stdout\n#| a", "#: stderr-has a", "#: check"])
def test_a_failing_status_with_its_evidence_is_accepted(tmp_path, line):
    """Either stream is enough for a program; a check is judged by its findings."""
    path = write_contract(tmp_path, f"#: row C6\n#: exit 1\n{line}\n")
    assert parse_contract(path).exit_status == 1


def test_windows_line_ends_and_byte_order_mark(tmp_path):
    """A checkout with CRLF line ends, or a marked file, parses the same."""
    path = write_contract(tmp_path, "")
    path.write_bytes(b"\xef\xbb\xbf#: row L1\r\n#: stdout\r\n#| a\r\nprint('a')\r\n")
    contract = parse_contract(path)
    assert contract.rows == ("L1",)
    assert contract.stdout == "a\n"


def test_only_column_one_starts_a_directive(tmp_path):
    """An ordinary comment, indented or behind code, stays a comment."""
    text = "#: row S3\n  # plain\n# plain\nprint(1)  #: nonsense\n"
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
        ("#: row S3\nif True {\n    #: stdout\n}\n", "sample.c4:3: "),
        ("#: row S3\n#: stdout\n\t#| 999\nprint(2)\n", "sample.c4:3: "),
        ("#: row S3\n #:exit 1\n", "must start in column one"),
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
        ("#: row C6\n#: exit 1\nraise ValueError()\n", "'#: stderr-has'"),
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


# ---------- Contracts that hold ----------


def test_a_contract_that_holds_returns_no_sentence(tmp_path):
    """Arguments, environment, input, files, output and status all agree."""
    text = """\
#: row CMD:run
#: args A "C D"
#: env GREETING=hello
#: stdin
#| typed
#: file data/in.txt
#| from a file
#: exit 3
#: stdout
#| ['A', 'C D']
#| hello
#| typed
#| from a file
#: stderr-has a note
use os
use sys
print(sys.argv[1:])
print(os.environ["GREETING"])
print(sys.stdin.read().strip())
print(read("data/in.txt").strip())
print("a note", file=sys.stderr)
sys.exit(3)
"""
    assert sentences_for(tmp_path, text) == []


def test_non_ascii_text_is_compared_correctly(tmp_path):
    """Text outside ASCII survives input, environment, files and output."""
    text = """\
#: row L1
#: env WORD=caffè
#: stdin
#| 日本
#: file città.txt
#| Ω
#: stdout
#| però
#| caffè 日本 Ω
use os
use sys
print("però")
print(os.environ["WORD"], sys.stdin.read().strip(), read("città.txt").strip())
"""
    assert sentences_for(tmp_path, text) == []


def test_the_settings_of_the_caller_do_not_reach_the_program(tmp_path, monkeypatch):
    """A developer's own backend for secrets must not fail a contract."""
    monkeypatch.setenv("COBRA4_SECRETS_BACKEND", "file")
    contract = parse_contract(CONTRACTS / "core" / "secret-from-environment.c4")
    assert run_contract(contract, tmp_path) == []


def test_the_program_cannot_reach_another_machine(tmp_path, monkeypatch):
    """Requests go to a local port where nobody answers, not to the network."""
    for name in ("HTTP_PROXY", "http_proxy", "NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "*")
    # ".invalid" exists nowhere, so the test is offline even when this breaks.
    text = """\
#: row O1
#: exit 1
#: stderr-has 127.0.0.1
#: stderr-has port=1)
read("http://cobra4.invalid/x.json")
"""
    assert sentences_for(tmp_path, text) == []


def test_the_program_reads_an_empty_input_by_default(tmp_path):
    """Without ``#: stdin`` a program that reads gets the end of the input."""
    text = "#: row CMD:run\n#: stdout\n#| 0\nuse sys\nprint(len(sys.stdin.read()))\n"
    assert sentences_for(tmp_path, text) == []


def test_output_that_is_not_stated_is_not_asserted(tmp_path):
    """A contract without ``#: stdout`` says nothing about the output."""
    assert sentences_for(tmp_path, "#: row S3\nprint(1)\n") == []


def test_a_check_contract_does_not_run_the_program(tmp_path):
    """The program of a check contract is read by the checker only."""
    text = '#: row CMD:check\n#: check\nsave("x", "made.txt")\n'
    assert sentences_for(tmp_path, text) == []
    assert not (tmp_path / "work" / "made.txt").exists()


# ---------- Contracts that do not hold, one per kind of expectation ----------


def assert_one_sentence(sentences: list[str], *parts: str) -> None:
    """Expect exactly one sentence, holding every one of ``parts``."""
    assert len(sentences) == 1, sentences
    for part in parts:
        assert part in sentences[0]


def test_wrong_exit_status(tmp_path):
    """The sentence shows both statuses and what the program complained about."""
    text = '#: row S3\nraise ValueError("the reason")\n'
    assert_one_sentence(
        sentences_for(tmp_path, text), "exit status 0", "got 1", "the reason"
    )


def test_wrong_stdout(tmp_path):
    """The sentence shows both outputs and where they part."""
    text = "#: row S3\n#: stdout\n#| 1\n#| 2\nprint(1)\nprint(3)\n"
    assert_one_sentence(sentences_for(tmp_path, text), "line 2", "'2'", "'3'")


def test_missing_last_line_end(tmp_path):
    """Output without its last line end differs from the stated line."""
    text = '#: row S3\n#: stdout\n#| 1\nprint(1, end="")\n'
    assert_one_sentence(sentences_for(tmp_path, text), "standard output", "line end")


def test_missing_stderr_text(tmp_path):
    """The sentence shows the text looked for and what was there."""
    text = """\
#: row S3
#: stderr-has expected words
use sys
print("other words", file=sys.stderr)
"""
    assert_one_sentence(
        sentences_for(tmp_path, text), "'expected words'", "other words"
    )


def test_missing_expected_error(tmp_path):
    """A program the checker accepts fails a contract that expects an error."""
    text = "#: row C1\n#: exit 0\n#: error 4 unexpected\nprint(1)\n"
    assert_one_sentence(
        sentences_for(tmp_path, text), "error at line 4", "'unexpected'", "reported no"
    )


def test_unexpected_error(tmp_path):
    """An error nobody listed is reported, message included."""
    text = "#: row C1\n#: check\n#: exit 2\nf() = 1\n"
    assert_one_sentence(
        sentences_for(tmp_path, text), "line 4", "invalid assignment target"
    )


def test_unexpected_warning(tmp_path):
    """A check contract also lists every line that has a warning."""
    text = "#: row C1\n#: check\nprint(nope)\n"
    assert_one_sentence(sentences_for(tmp_path, text), "warning", "line 3", "nope")


def test_a_refusal_without_a_finding_must_be_explained(tmp_path):
    """The expected status is not enough when no error could be read."""
    text = "#: row C1\n#: check\n#: exit 2\n"
    # The command gives a line for every reason it knows, so this one is made up.
    outcome = Outcome(2, "", "the reason is 'nope'\n")
    contract = parse_contract(write_contract(tmp_path, text))
    assert_one_sentence(
        failed_expectations(contract, outcome),
        "status 2",
        "no error could be read",
        "'nope'",
    )
    second = tmp_path / "second"
    second.mkdir()
    path = write_contract(second, f"#: stderr-has 'nope'\n{text}")
    assert failed_expectations(parse_contract(path), outcome) == []


@pytest.mark.parametrize(
    ("status", "stdout", "stderr", "counted"),
    [
        (0, "a.c4: OK (1 warning(s))\n", "a.c4:3:1: W003 new layout\n", "1 warning(s)"),
        (2, "", "a.c4:3:1: E002 new\na.c4: 1 error(s), 0 warning(s)\n", "1 error(s)"),
    ],
)
def test_findings_in_an_unknown_layout_are_noticed(
    tmp_path, status, stdout, stderr, counted
):
    """The command's own count shows that a finding was not understood."""
    text = f"#: row C5\n#: check\n#: exit {status}\n"
    contract = parse_contract(write_contract(tmp_path, text))
    outcome = Outcome(status, stdout, stderr, tuple(parse_diagnostics(stdout, stderr)))
    assert_one_sentence(
        failed_expectations(contract, outcome), counted, "0 could be read", "new"
    )


@pytest.mark.parametrize("stdout", ["", "a.c4 was accepted, 1 warning\n"])
def test_a_check_without_a_readable_summary_fails(tmp_path, stdout):
    """Without the command's own count, a finding could go unread unnoticed."""
    path = write_contract(tmp_path, "#: row C5\n#: check\n")
    outcome = Outcome(0, stdout, "")
    assert_one_sentence(
        failed_expectations(parse_contract(path), outcome),
        "status 0",
        "the summary of `c4 check` could not be read",
        stdout.strip(),
    )


def test_wrong_line(tmp_path):
    """The right error at another line is one missing and one unexpected."""
    text = "#: row C1\n#: exit 2\n#: error 5 invalid assignment\nf() = 1\nprint(1)\n"
    sentences = sentences_for(tmp_path, text)
    assert len(sentences) == 2, sentences
    assert "line 5" in sentences[0] and "line 4" in sentences[0]
    assert "line 4" in sentences[1]


def test_wrong_text_and_wrong_identifier(tmp_path):
    """At the right line, the message and the identifier must agree too."""
    program = "f() = 1\n"
    text = f"#: row C1\n#: exit 2\n#: error 4 other words\n{program}"
    assert_one_sentence(
        sentences_for(tmp_path, text), "'other words'", "invalid assignment target"
    )
    second = tmp_path / "second"
    second.mkdir()
    text = f"#: row C1\n#: exit 2\n#: error 4 [E999] invalid\n{program}"
    assert_one_sentence(sentences_for(second, text), "[E999]", "[E002]")


def test_timeout_stops_the_program_and_what_it_started(tmp_path, monkeypatch):
    """A program that does not end is stopped, children included.

    The time limit starts to run when the child has written something. So it can
    be short, and a busy machine may take as long as it needs to start both.
    """
    beat = tmp_path / "work" / "beat.txt"
    began = []

    class LimitedFromFirstBeat(subprocess.Popen):
        """A process whose time limit starts with the first beat of its child."""

        def wait(self, timeout=None):
            """Wait for the beat before a wait that has a limit."""
            if timeout is not None:
                # This limit only matters when the program is broken.
                give_up = time.monotonic() + 60
                while time.monotonic() < give_up and self.poll() is None:
                    if beat.exists() and beat.stat().st_size > 0:
                        break
                    time.sleep(0.02)
                began.append(time.monotonic())
            return super().wait(timeout)

    monkeypatch.setattr(subprocess, "Popen", LimitedFromFirstBeat)
    text = """\
#: row CMD:run
#: timeout 0.5
#: file beat.py
#| import time
#| while True:
#|     with open("beat.txt", "a", encoding="utf-8") as out:
#|         out.write("x")
#|     time.sleep(0.05)
use subprocess
use sys
subprocess.run([sys.executable, "beat.py"])
"""
    assert_one_sentence(sentences_for(tmp_path, text), "0.5 seconds", "stopped")
    assert len(began) == 1 and time.monotonic() - began[0] < 30
    # The child wrote while it lived; a stopped child no longer does.
    size = beat.stat().st_size
    assert size > 0
    time.sleep(0.5)
    assert beat.stat().st_size == size


def test_the_outcome_holds_what_happened(tmp_path):
    """Executing and judging are separate steps that agree with each other."""
    path = write_contract(tmp_path, "#: row C1\n#: exit 2\n#: error 4 inv\nf() = 1\n")
    contract = parse_contract(path)
    workdir = tmp_path / "work"
    workdir.mkdir()
    outcome = execute_contract(contract, workdir)
    assert outcome.exit_status == 2
    assert [d.line for d in outcome.diagnostics] == [4]
    assert "ERROR" in outcome.stderr
    assert failed_expectations(contract, outcome) == []

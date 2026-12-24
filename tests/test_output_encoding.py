"""Tests for output that holds a character its encoding cannot write.

On Windows the output of `c4` is encoded with the system code page when it goes
to a file or a pipe. These tests give the child process a legacy encoding on
every system, so that they check the same thing on Linux and macOS too.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
from pathlib import Path

import pytest

from cobra4 import cli

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# cp1252 has the first non-ASCII character of this text and lacks the second.
TEXT = "caff\u00e8 \u2192 fine"


def _run_c4(
    args: list[str], cwd: Path, encoding: str | None = "cp1252", stdin: bytes = b""
) -> subprocess.CompletedProcess[bytes]:
    """Run `c4` with ``args`` and capture its output as bytes; feed it ``stdin``.

    ``encoding`` is the value of PYTHONIOENCODING: an encoding, with an error
    handler after a colon if one is wanted. The UTF-8 mode of Python is switched
    off, so that the machine's own settings cannot hide a failure. ``None`` gives
    the child the default settings of Python: neither variable is set.
    """
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    if encoding is None:
        env.pop("PYTHONIOENCODING", None)
        env.pop("PYTHONUTF8", None)
    else:
        env["PYTHONIOENCODING"] = encoding
        env["PYTHONUTF8"] = "0"
    return subprocess.run(
        [sys.executable, "-m", "cobra4.cli", *args],
        cwd=cwd,
        env=env,
        input=stdin,
        capture_output=True,
        timeout=60,
    )


def _run_program(tmp_path: Path, encoding: str) -> bytes:
    """Run a program that prints ``TEXT``; return its output with `\\n` line ends.

    A text stream writes the line end of the system, `\\r\\n` on Windows. It is
    not what these tests are about, so it is made the same everywhere.
    """
    program = tmp_path / "show.c4"
    program.write_text(f'print("{TEXT}")\n', encoding="utf-8")
    proc = _run_c4(["run", str(program)], tmp_path, encoding)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.replace(b"\r\n", b"\n")


# ---------- the command, as a child process ----------


def test_run_writes_a_missing_character_as_an_escape(tmp_path: Path) -> None:
    """Only the character that cp1252 lacks changes; the other stays one byte."""
    assert _run_program(tmp_path, "cp1252") == b"caff\xe8 \\u2192 fine\n"


def test_run_leaves_utf8_output_alone(tmp_path: Path) -> None:
    """UTF-8 can write the whole text, so nothing is escaped."""
    assert _run_program(tmp_path, "utf-8") == TEXT.encode("utf-8") + b"\n"


def test_run_keeps_the_error_handler_of_the_user(tmp_path: Path) -> None:
    """A handler that cannot fail is a choice of the user and stays in place."""
    assert _run_program(tmp_path, "cp1252:replace") == b"caff\xe8 ? fine\n"


@pytest.mark.parametrize("encoding", [None, "cp1252"])
def test_run_keeps_the_line_end_of_the_system(
    tmp_path: Path, encoding: str | None
) -> None:
    """Redirected output ends its lines as Python does: `\\r\\n` on Windows.

    The other tests make the line ends the same everywhere; this one looks at the
    raw bytes, with the default settings and with an encoding the guard acts on.
    """
    program = tmp_path / "plain.c4"
    program.write_text('print("plain")\n', encoding="utf-8")
    proc = _run_c4(["run", str(program)], tmp_path, encoding)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == b"plain" + os.linesep.encode("ascii")


@pytest.mark.parametrize(
    ("program", "expected"),
    [
        ("print(input())", b"a\x81b\n"),
        ('print(input() + "\u2192")', b"a\x81b\\u2192\n"),
    ],
)
def test_run_writes_back_a_byte_it_read_undecoded(
    tmp_path: Path, program: str, expected: bytes
) -> None:
    """A byte that cp1252 does not define goes through a program unchanged.

    `surrogateescape`, which Python gives a pipe on Windows, promises this. The
    escape of a missing character must not take it away.
    """
    source = tmp_path / "copy.c4"
    source.write_text(program + "\n", encoding="utf-8")
    proc = _run_c4(
        ["run", str(source)], tmp_path, "cp1252:surrogateescape", b"a\x81b\n"
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.replace(b"\r\n", b"\n") == expected


# A program that tries a symbol and has other text ready if that fails.
FALLBACK_PROGRAM = (
    "try { print(chr(8594)) } catch UnicodeEncodeError as e " '{ print("fallback") }\n'
)


@pytest.mark.parametrize(
    ("first_lines", "expected"),
    [
        # The error no longer reaches the program, which prints the escape.
        ("", b"\\u2192\n"),
        # A program that wants the error can have it back.
        ('use sys\nsys.stdout.reconfigure(errors="strict")\n', b"fallback\n"),
    ],
)
def test_run_of_a_program_that_handles_the_error(
    tmp_path: Path, first_lines: str, expected: bytes
) -> None:
    """The guard covers the program too, and the program can undo that."""
    source = tmp_path / "fallback.c4"
    source.write_text(first_lines + FALLBACK_PROGRAM, encoding="utf-8")
    proc = _run_c4(["run", str(source)], tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.replace(b"\r\n", b"\n") == expected


def test_run_escapes_a_character_and_then_shows_the_error(tmp_path: Path) -> None:
    """Output and traceback both work in one run under a legacy encoding.

    The program prints a character that cp1252 lacks, then raises on a line with
    one that cp1252 has. Its own error must be the only one the user sees.
    """
    source = tmp_path / "both.c4"
    source.write_text(
        "fn stop() {\n"
        '    raise ValueError("caff\u00e8")\n'
        "}\n"
        'print("a \u2192 b")\n'
        "stop()\n",
        encoding="utf-8",
    )
    proc = _run_c4(["run", source.name], tmp_path)
    assert proc.returncode == 1
    assert proc.stdout.replace(b"\r\n", b"\n") == b"a \\u2192 b\n"
    # The whole text: no frame of cobra4 and no other error can hide in it.
    assert proc.stderr.decode("cp1252").splitlines() == [
        "Traceback (most recent call last):",
        '  File "both.c4", line 5, in <module>',
        "    stop()",
        '  File "both.c4", line 2, in stop',
        '    raise ValueError("caff\u00e8")',
        "ValueError: caff\u00e8",
    ]


def test_c4_test_reports_a_message_with_a_missing_character(tmp_path: Path) -> None:
    """A failed test is reported to the end, summary included.

    The runner shows the last five lines of the traceback of a failed test. The
    assertion is in a helper, one call deeper, so that the line `Traceback` is
    not among them: where it appears here, the runner itself has crashed.
    """
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_sample.c4").write_text(
        "use cobra4.stdlib.test as t\n"
        "\n"
        "fn check() {\n"
        '    t.fail("left \u2192 right")\n'
        "}\n"
        "\n"
        "fn test_failure() {\n"
        "    check()\n"
        "}\n",
        encoding="utf-8",
    )
    proc = _run_c4(["test"], tmp_path)

    assert proc.returncode == 1
    assert b"0 passed, 1 failed" in proc.stdout, proc.stderr
    assert b"left \\u2192 right" in proc.stdout
    # The crash of the runner also ended with status 1, so look for its traces.
    for stream in (proc.stdout, proc.stderr):
        assert b"Traceback" not in stream
        assert b"UnicodeEncodeError" not in stream


# ---------- program text on standard output ----------

# How `c4 build` spells the strings below in Python, and `c4 fmt` in cobra4.
QUOTES = {"build": "'", "fmt": '"'}


def _write_program(tmp_path: Path, text: str) -> str:
    """Write a program that prints ``text``; return the name of its file.

    It has no comment, because the formatter refuses a file with one.
    """
    source = tmp_path / "p.c4"
    source.write_text(f'print("{text}")\n', encoding="utf-8")
    return source.name


@pytest.mark.parametrize("encoding", ["cp1252", "cp1252:surrogateescape"])
@pytest.mark.parametrize(("command", "remedy"), [("build", "-o FILE"), ("fmt", "-w")])
def test_program_with_a_missing_character_is_not_printed(
    tmp_path: Path, command: str, remedy: str, encoding: str
) -> None:
    """An escape would change the program, so there is an error and no output."""
    proc = _run_c4([command, _write_program(tmp_path, TEXT)], tmp_path, encoding)
    assert proc.stdout == b""
    assert proc.returncode == 1
    error = proc.stderr.decode("ascii")
    assert error.startswith(f"c4 {command}: ")
    assert len(error.splitlines()) == 1
    assert "cannot write one of its characters" in error
    for part in ("cp1252", remedy, "PYTHONUTF8=1", "PYTHONIOENCODING=utf-8"):
        assert part in error


def test_character_that_is_only_in_the_path_counts(tmp_path: Path) -> None:
    """The header of a built program shows its path, so that is output as well."""
    source = tmp_path / "\u2192.c4"
    source.write_text('print("plain")\n', encoding="utf-8")
    built = _run_c4(["build", source.name], tmp_path)
    assert built.returncode == 1
    assert built.stdout == b""
    # The program itself has no such character, and the error does not say so.
    assert b"cannot write one of its characters" in built.stderr
    assert b"of this program" not in built.stderr

    # The formatter does not print the path, so it has nothing to refuse.
    formatted = _run_c4(["fmt", source.name], tmp_path)
    assert formatted.returncode == 0, formatted.stderr
    assert formatted.stdout.replace(b"\r\n", b"\n") == b'print("plain")\n'


@pytest.mark.parametrize("command", ["build", "fmt"])
@pytest.mark.parametrize(
    ("encoding", "text", "expected"),
    [
        # The bytes of output that always worked must not change.
        ("cp1252", "caff\u00e8", b"caff\xe8"),
        ("utf-8", TEXT, TEXT.encode("utf-8")),
        # A handler that the user chose applies to a program as to all output.
        ("cp1252:replace", TEXT, b"caff\xe8 ? fine"),
        ("cp1252:backslashreplace", TEXT, b"caff\xe8 \\u2192 fine"),
    ],
)
def test_program_is_printed_in_the_output_encoding(
    tmp_path: Path, command: str, encoding: str, text: str, expected: bytes
) -> None:
    """A program that the encoding can write is printed as it always was."""
    proc = _run_c4([command, _write_program(tmp_path, text)], tmp_path, encoding)
    assert proc.returncode == 0, proc.stderr
    quote = QUOTES[command].encode("ascii")
    assert b"print(" + quote + expected + quote + b")" in proc.stdout


def test_program_goes_to_a_file_as_utf8(tmp_path: Path) -> None:
    """The remedies that the error names work under the same encoding."""
    name = _write_program(tmp_path, TEXT)
    built = _run_c4(["build", name, "-o", "out.py"], tmp_path)
    assert built.returncode == 0, built.stderr
    assert f"print('{TEXT}')" in (tmp_path / "out.py").read_text(encoding="utf-8")

    formatted = _run_c4(["fmt", "-w", name], tmp_path)
    assert formatted.returncode == 0, formatted.stderr
    assert (tmp_path / name).read_text(encoding="utf-8") == f'print("{TEXT}")\n'


# An ASCII program whose task is not a call: the generator says so in a comment.
ASCII_PROGRAM = """workflow w {
    a = task 5
}
print("plain")
"""


@pytest.mark.parametrize("encoding", ["cp1252", "cp437"])
def test_generated_code_of_an_ascii_program_is_ascii(
    tmp_path: Path, encoding: str
) -> None:
    """The generator adds no other character, so any encoding can carry it.

    Python reads source as UTF-8, and the output of a legacy encoding is a file
    it can read only when it is pure ASCII.
    """
    source = tmp_path / "p.c4"
    source.write_text(ASCII_PROGRAM, encoding="utf-8")
    proc = _run_c4(["build", source.name], tmp_path, encoding)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith(b"# generated from p.c4 by cobra4")
    assert b"# task 'a' must be" in proc.stdout

    # Save the bytes as a shell would, and compare the program with `c4 run`.
    saved = tmp_path / "saved.py"
    saved.write_bytes(proc.stdout)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    plain = subprocess.run(
        [sys.executable, str(saved)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        timeout=60,
    )
    assert plain.returncode == 0, plain.stderr
    run = _run_c4(["run", source.name], tmp_path, encoding)
    assert run.returncode == 0, run.stderr
    assert plain.stdout == run.stdout
    assert b"plain" in plain.stdout
    assert proc.stdout.isascii()


def _legacy_stream(errors: str) -> io.TextIOWrapper:
    """Return a cp1252 text stream over bytes with the handler ``errors``."""
    return io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors=errors)


def _build(monkeypatch: pytest.MonkeyPatch, name: str, stream: object) -> int:
    """Call `main()` in this process to print a built program to ``stream``."""
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", stream)
        return cli.main(["build", name])


def test_refusal_is_decided_anew_for_every_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """What the guard did to one stream says nothing about another one."""
    name = str(tmp_path / _write_program(tmp_path, TEXT))
    first = _legacy_stream("strict")
    assert _build(monkeypatch, name, first) == 1
    # The guard finds its own handler now, and still knows whose it is.
    assert _build(monkeypatch, name, first) == 1

    # A new stream, with the handler the guard uses, but chosen by the user.
    chosen = _legacy_stream("backslashreplace")
    assert _build(monkeypatch, name, chosen) == 0
    chosen.flush()
    assert b"caff\xe8 \\u2192 fine" in chosen.buffer.getvalue()

    # The first stream again, after the user gave it a handler.
    first.reconfigure(errors="replace")
    assert _build(monkeypatch, name, first) == 0
    first.flush()
    assert b"caff\xe8 ? fine" in first.buffer.getvalue()

    # An object that only collects text gets the program as it is.
    collected = io.StringIO()
    assert _build(monkeypatch, name, collected) == 0
    assert TEXT in collected.getvalue()
    assert capsys.readouterr().err.count("cannot print the program") == 2


class _SlotsProxy:
    """A stream object that passes everything on to ``target``.

    A class with `__slots__` has no weak references, so the guard cannot remember
    what it did to such an object.
    """

    __slots__ = ("_target",)

    def __init__(self, target: io.TextIOWrapper) -> None:
        """Stand in front of ``target``."""
        self._target = target

    def __getattr__(self, name: str) -> object:
        """Return the attribute ``name`` of the stream behind this object."""
        return getattr(self._target, name)


def test_program_is_not_escaped_on_a_stream_that_cannot_be_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Such a stream keeps its handler, so printing fails as without the guard."""
    name = str(tmp_path / _write_program(tmp_path, TEXT))
    stream = _legacy_stream("strict")
    with pytest.raises(UnicodeEncodeError):
        _build(monkeypatch, name, _SlotsProxy(stream))
    assert stream.errors == "strict"
    stream.flush()
    assert stream.buffer.getvalue() == b""


@pytest.mark.parametrize(
    ("errors", "text", "able"),
    [
        ("strict", "caff\u00e8", True),
        ("strict", TEXT, False),
        ("surrogateescape", TEXT, False),
        # A file name in generated code can hold an undecoded byte. Only
        # `surrogateescape` could always write it.
        ("strict", "a\udc81b", False),
        ("surrogateescape", "a\udc81b", True),
    ],
)
def test_refusal_follows_the_handler_that_was_replaced(
    monkeypatch: pytest.MonkeyPatch, errors: str, text: str, able: bool
) -> None:
    """A program is refused exactly where the first handler would have raised."""
    stream = _legacy_stream(errors)
    _guard(monkeypatch, stream)
    assert cli._can_write_program(stream, text) is able


@pytest.mark.parametrize("stream", [None, object(), io.StringIO()])
def test_a_stream_the_guard_left_alone_is_not_judged(stream: object) -> None:
    """The program is then written as it would be without the guard."""
    assert cli._can_write_program(stream, TEXT) is True


# ---------- the guard alone, in process ----------


class _PlainStream:
    """A stand-in for a stream that has an encoding but no `reconfigure`."""

    encoding = "cp1252"
    errors = "strict"


class _UnknownEncodingStream:
    """A stand-in for a stream whose encoding is a name Python does not know."""

    encoding = "no-such-encoding"
    errors = "strict"

    def reconfigure(self, *, errors: str) -> None:
        """Take the new handler, so that a test can see an unwanted change."""
        self.errors = errors


def _guard(monkeypatch: pytest.MonkeyPatch, stream: object) -> None:
    """Run the guard twice with ``stream`` as both standard streams.

    `main()` can be called more than once in a process, so a second call must be
    harmless.
    """
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", stream)
        patch.setattr(sys, "stderr", stream)
        cli._escape_unencodable_output()
        cli._escape_unencodable_output()


@pytest.mark.parametrize("stream", [None, _PlainStream(), _UnknownEncodingStream()])
def test_guard_leaves_an_unusual_stream_alone(
    monkeypatch: pytest.MonkeyPatch, stream: object
) -> None:
    """A stream the guard cannot judge or change is no reason to fail."""
    _guard(monkeypatch, stream)
    assert getattr(stream, "errors", "strict") == "strict"


def test_guard_forgets_a_stream_it_could_not_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The record says what the guard did, so a failed change leaves none."""
    stream = _PlainStream()
    _guard(monkeypatch, stream)
    assert stream not in cli._REPLACED_HANDLERS


def test_guard_leaves_a_closed_stream_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    """Changing a closed stream raises; the guard must not pass that on."""
    stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
    stream.close()
    _guard(monkeypatch, stream)
    assert stream.errors == "strict"


@pytest.mark.parametrize(
    ("encoding", "before", "after"),
    [
        ("cp1252", "strict", "backslashreplace"),
        # The handler Python gives a pipe on Windows.
        ("cp1252", "surrogateescape", cli._KEEP_BYTES_OR_ESCAPE),
        ("cp1252", "replace", "replace"),
        ("utf-8", "strict", "strict"),
        ("utf-8", "surrogateescape", "surrogateescape"),
        ("utf-16-le", "strict", "strict"),
    ],
)
def test_guard_changes_only_a_handler_that_can_fail(
    monkeypatch: pytest.MonkeyPatch, encoding: str, before: str, after: str
) -> None:
    """The handler changes only where a character can be missing and raise.

    Everything else about the stream, its encoding, line ends and buffering
    included, is as it was.
    """
    raw = io.BytesIO()
    stream = io.TextIOWrapper(
        raw, encoding=encoding, errors=before, newline="\r\n", line_buffering=True
    )
    _guard(monkeypatch, stream)

    assert stream.errors == after
    assert stream.encoding == encoding
    assert stream.line_buffering is True
    assert stream.write_through is False
    # The line end reaches the bytes at once: neither setting was reset.
    stream.write("ok\n")
    assert raw.getvalue() == "ok\r\n".encode(encoding)


@pytest.mark.parametrize(
    ("encoding", "text", "expected"),
    [
        ("cp1252", "a\udc81b\u2192", b"a\x81b\\u2192"),
        # Both kinds side by side reach the handler as one failing range.
        ("cp1252", "\u2192\udc81\udc8d\u2192", b"\\u2192\x81\x8d\\u2192"),
        # Surrogates that stand for no byte, and a character beyond U+FFFF.
        ("cp1252", "\udc7f\udd00\ud800", b"\\udc7f\\udd00\\ud800"),
        ("cp1252", "\U0001f40d", b"\\U0001f40d"),
        # Encodings with other encoders: ASCII, multi-byte, and one in which
        # even the letters of an escape are not ASCII bytes.
        ("ascii", "\udcff\u2192", b"\xff\\u2192"),
        ("cp932", "\udcff\u00e8", b"\xff\\xe8"),
        ("cp037", "\udcff\u2192", b"\xff" + "\\u2192".encode("cp037")),
    ],
)
def test_guard_keeps_bytes_and_escapes_characters(
    monkeypatch: pytest.MonkeyPatch, encoding: str, text: str, expected: bytes
) -> None:
    """After `surrogateescape`, bytes stay bytes and the rest is escaped."""
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding=encoding, errors="surrogateescape")
    _guard(monkeypatch, stream)
    stream.write(text)
    stream.flush()
    assert raw.getvalue() == expected


def test_handler_passes_on_an_error_that_is_not_about_writing() -> None:
    """The handler knows how to write a character, not how to read a byte."""
    with pytest.raises(UnicodeDecodeError):
        b"\x81".decode("cp1252", cli._KEEP_BYTES_OR_ESCAPE)

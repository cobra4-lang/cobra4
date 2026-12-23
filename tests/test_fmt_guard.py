"""Tests for the guard in front of the formatter.

``format_source_safely`` must return a result only when that result is the
same program as its input, comments included. Its three callers (``c4 fmt``,
the Studio and the language server) must leave the source alone otherwise.
"""

from __future__ import annotations

import io
import json

import pytest
from lark.exceptions import LexError

from cobra4 import cli, idle
from cobra4.parser import ParseError
from cobra4.plugins.api import LanguagePlugin, _registry
from cobra4.plugins.builtin import sql
from cobra4.tools import fmt
from cobra4.tools.fmt import FormatRefused, _comments, format_source_safely
from cobra4.tools.lsp import _Server, _Writer

# ---------- the entry point ----------


def test_refuses_when_parentheses_would_be_lost():
    """Dropping these parentheses would change the value of ``a``."""
    with pytest.raises(FormatRefused) as info:
        format_source_safely("a = (1 + 2) * 3\nprint(a)\n")
    assert str(info.value) == "the result would compute something different"


def test_refuses_when_a_comment_would_be_lost():
    """A comment above the first statement counts."""
    with pytest.raises(FormatRefused) as info:
        format_source_safely("# keep me\nx = 1\n")
    assert "comment" in str(info.value)


@pytest.mark.parametrize(
    "source, count",
    [
        ("# only a comment", 1),
        ("x = 1  # trailing\n", 1),
        ("x = 1\r\n# windows line ending\r\ny = 2\r\n", 1),
        ("# one\nx = 1 # two\nfn f() {\n    # three\n    return 1\n}\n", 3),
        ('s = "a # b"  # real\n', 1),
        ("lang use sql\n# between\nx = sql { SELECT 1 }\n", 1),
    ],
)
def test_refusal_counts_the_comments(source, count):
    """The reason says how many comments the formatter would drop."""
    with pytest.raises(FormatRefused) as info:
        format_source_safely(source)
    assert str(info.value) == f"{count} comment(s) would be lost"


def test_refuses_when_the_result_does_not_parse():
    """The formatter writes the line break of this string literally."""
    with pytest.raises(FormatRefused) as info:
        format_source_safely('s = "a\\nb"\n')
    assert str(info.value) == "the result does not parse"


def test_refuses_when_a_statement_would_disappear():
    """The formatter has no output for data classes and would drop them."""
    with pytest.raises(FormatRefused):
        format_source_safely("data class P(x: int)\nprint(P(1))\n")


def test_hash_inside_a_string_is_not_a_comment():
    """A string that contains a hash sign does not block formatting."""
    out = format_source_safely('s = "a # b"\nprint(s)\n')
    assert '"a # b"' in out


@pytest.mark.parametrize(
    "literal",
    [
        "'a # b'",
        '"a # b"',
        '"""a # b"""',
        "'''a # b'''",
        '"""a\n# b"""',
        'r"a # b"',
        "r'a # b'",
        '"{x} # b"',
        r'"\" # b"',
        r"'\' # b'",
        """'''it's # b'''""",
    ],
)
def test_hash_inside_every_string_form(literal):
    """No string form of the language hides or invents a comment."""
    assert _comments(f"x = 1\ns = {literal}\n") == []
    assert _comments(f"x = 1\ns = {literal} # real\n") == ["# real"]


@pytest.mark.parametrize("literal", ['"a # b"', 'r"a # b"', '"{x} # b"', r'"\" # b"'])
def test_strings_the_formatter_writes_as_they_were(literal):
    """These string forms come back unchanged, so they are accepted."""
    source = f"x = 1\ns = {literal}\n"
    assert format_source_safely(source) == source


@pytest.mark.parametrize(
    "source",
    [
        "n = 12345678901234567890123\n",  # digits beyond float precision
        "t = (1,)\n",  # read by the parser as a plain 1
        "x = 1.50\n",
        "s = 'single'\n",
        "a = (1 * 2) + 3\n",  # redundant parentheses
        "f(a, b,)\n",  # trailing comma
    ],
)
def test_refuses_when_more_than_spacing_would_change(source):
    """The same syntax tree is not enough: the tokens must match too."""
    with pytest.raises(FormatRefused) as info:
        format_source_safely(source)
    assert str(info.value) == "the result would change the code, not only its spacing"


def test_refuses_when_the_program_cannot_be_tokenized(monkeypatch):
    """Without tokens there is no proof that only spacing changed."""

    def fail(_text):
        """Stand in for a lexer that rejects the text."""
        raise LexError("unreadable")

    monkeypatch.setattr(fmt, "tokenize", fail)
    with pytest.raises(FormatRefused, match="not only its spacing"):
        format_source_safely("x = 1\n")


def test_token_reason_comes_before_the_comment_reason():
    """The first reason found is the one reported."""
    with pytest.raises(FormatRefused, match="not only its spacing"):
        format_source_safely("t = (1,)  # note\n")


def test_formats_a_program_it_can_reproduce():
    """A faithful result is returned as before."""
    out = format_source_safely("x=1\nprint( x )\n")
    assert out == "x = 1\nprint(x)\n"


def test_formats_windows_line_endings():
    """Line endings are layout, not program text."""
    assert format_source_safely("x=1\r\ny=2\r\n") == "x = 1\ny = 2\n"


def test_empty_source_is_accepted():
    """There is nothing to lose in an empty file."""
    assert format_source_safely("").strip() == ""


def test_source_that_does_not_parse_raises_parse_error():
    """The error points at the real line, directives included."""
    with pytest.raises(ParseError) as info:
        format_source_safely("lang use sql\n\nx = = 1\n")
    assert info.value.line == 3


@pytest.mark.parametrize(
    "source",
    [
        "serve h on :1.5\n",  # accepted by the grammar, rejected later
        "x = " + "(" * 300 + "1" + ")" * 300 + "\n",
        "x = a" + ".b" * 3000 + "\n",
    ],
    ids=["port", "parentheses", "attributes"],
)
def test_refuses_when_reading_the_program_fails(source):
    """A failure other than a parse error is a refusal, not a traceback."""
    with pytest.raises(FormatRefused) as info:
        format_source_safely(source)
    assert str(info.value) == "the formatter could not read this program"


def test_unknown_plugin_is_still_a_value_error():
    """The message names the plugin, so it must reach the user."""
    with pytest.raises(ValueError, match="no_such_plugin"):
        format_source_safely("lang use no_such_plugin\nx = 1\n")


# ---------- plugin constructs ----------

# The compiler accepts a directive on any line of its own, while the
# formatter would split it over two lines.
LATE_DIRECTIVES = [
    "x = 1\nlang use sql\nprint(x)\n",
    "fn f() {\n    lang use sql\n    return 1\n}\n",
    "lang use sql\n\nx = 1\nlang use sql\n",
    "x = 1\r\nlang use sql\r\n",
]


@pytest.mark.parametrize("source", LATE_DIRECTIVES)
def test_refuses_a_directive_below_the_first_statement(source):
    """The reason points at the line the formatter cannot keep."""
    with pytest.raises(FormatRefused) as info:
        format_source_safely(source)
    assert str(info.value) == (
        'a "lang use" line below the first statement cannot be kept'
    )


@pytest.mark.parametrize("source", LATE_DIRECTIVES)
def test_result_must_compile_to_the_same_program(source, monkeypatch):
    """What the compiler reads is compared even without the explicit check."""
    monkeypatch.setattr(fmt, "_has_directive", lambda _text: False)
    with pytest.raises(FormatRefused) as info:
        format_source_safely(source)
    assert str(info.value) == "the result would compute something different"


@pytest.mark.parametrize("source", LATE_DIRECTIVES)
def test_cli_write_leaves_a_late_directive_untouched(source, tmp_path):
    """``c4 fmt -w`` must not break a program that runs."""
    f = tmp_path / "p.c4"
    f.write_bytes(source.encode("utf-8"))
    assert cli.main(["fmt", "-w", str(f)]) == 1
    assert f.read_bytes() == source.encode("utf-8")


def test_directive_text_inside_a_plugin_block_is_not_a_directive():
    """Only the text outside preserved constructs is judged."""
    block = "sql {\n    SELECT 1\n    lang use sql\n}"
    out = format_source_safely(f"lang use sql\n\nx={block}\n")
    assert out == f"lang use sql\n\nx = {block}\n"


def test_plugin_construct_the_compiler_rejects_is_a_parse_error():
    """A placeholder must not hide that the program does not compile."""
    with pytest.raises(ParseError):
        format_source_safely("lang use sql\n\nx = sql {\n  SELECT 1\n  FROM t\n}\n")


def test_plugin_block_is_restored_and_its_hash_is_not_a_comment():
    """A plugin block is opaque: the formatter keeps it verbatim."""
    block = "sql {\n    SELECT '#1' # not ours\n}"
    out = format_source_safely(f"lang use sql\n\nx={block}\n")
    assert out == f"lang use sql\n\nx = {block}\n"


def test_more_than_ten_plugin_constructs_are_restored_in_place(monkeypatch):
    """Placeholder 1 is a prefix of placeholder 10 and must not match it."""

    def preserve_as_names(source):
        """Preserve SQL blocks behind bare names, without the closing ``()``.

        The parentheses would end placeholder 1 before the digit of
        placeholder 10, and hide a replacement done in the wrong order.
        """
        body, restorers = sql._preserve_for_format(source)
        for sentinel, _block in restorers:
            body = body.replace(sentinel, sentinel.removesuffix("()"))
        return body, [(s.removesuffix("()"), block) for s, block in restorers]

    monkeypatch.setattr(_registry["sql"], "preserve_for_format", preserve_as_names)
    lines = [f"p{i} = sql {{ SELECT {i} }}" for i in range(12)]
    source = "lang use sql\n\n" + "\n".join(lines) + "\n"
    assert format_source_safely(source) == source


def test_construct_of_one_plugin_inside_another_is_restored(monkeypatch):
    """Nested constructs come back in full, without placeholders."""
    # A second plugin that exists for this test only. It runs before the SQL
    # one, so the SQL block is preserved with its placeholder inside.
    inner = LanguagePlugin(
        name="inner",
        transform_source=lambda source: source.replace("@id", "7"),
        preserve_for_format=lambda source: (
            source.replace("@id", "_INNER_PLACEHOLDER"),
            [("_INNER_PLACEHOLDER", "@id")],
        ),
    )
    monkeypatch.setitem(_registry, "inner", inner)
    source = "lang use inner\nlang use sql\n\nx = sql { SELECT @id }\n"
    assert format_source_safely(source) == source


@pytest.fixture
def sql_cannot_preserve(monkeypatch):
    """Take away the hook with which the SQL plugin keeps its blocks.

    The formatter then sees a plugin whose syntax only survives expanded.
    """
    monkeypatch.setattr(_registry["sql"], "preserve_for_format", None)


@pytest.mark.parametrize(
    "body",
    ["sql { SELECT 1 }\n", "d = sql { SELECT 1 }\n"],
    ids=["statement", "expression"],
)
def test_refuses_when_a_plugin_cannot_keep_its_syntax(body, sql_cannot_preserve):
    """Expanded plugin syntax must not be written back to the file."""
    with pytest.raises(FormatRefused) as info:
        format_source_safely(f"lang use sql\n\n{body}")
    assert str(info.value) == (
        'the formatter cannot keep the syntax of the plugin "sql"'
    )


def test_formats_when_the_plugin_syntax_is_not_used(sql_cannot_preserve):
    """The directive alone is no reason to refuse."""
    out = format_source_safely("lang use sql\n\nx=1\n")
    assert out == "lang use sql\n\nx = 1\n"


# ---------- c4 fmt ----------


def test_cli_write_leaves_the_file_untouched_on_refusal(tmp_path):
    """``c4 fmt -w`` never writes a result that was refused."""
    f = tmp_path / "p.c4"
    original = "# keep me\na = (1 + 2) * 3\nprint(a)\n"
    f.write_text(original, encoding="utf-8")
    before = f.read_bytes()
    rc = cli.main(["fmt", "-w", str(f)])
    assert rc == 1
    assert f.read_text(encoding="utf-8") == original
    assert f.read_bytes() == before


def test_cli_write_keeps_the_digits_of_a_large_integer(tmp_path):
    """The parser rounds this number; the file must keep what was written."""
    f = tmp_path / "p.c4"
    f.write_text("n = 12345678901234567890123\n", encoding="utf-8")
    before = f.read_bytes()
    assert cli.main(["fmt", "-w", str(f)]) == 1
    assert f.read_bytes() == before


def test_cli_reports_a_program_that_cannot_be_printed(tmp_path, capsys):
    """An error inside the formatter is a refusal, not a traceback."""
    f = tmp_path / "p.c4"
    f.write_text("n = " + "1" * 400 + "\n", encoding="utf-8")
    assert cli.main(["fmt", str(f)]) == 1
    out = capsys.readouterr()
    assert out.out == ""
    assert "the formatter could not print this program" in out.err
    assert "Traceback" not in out.err


def test_cli_without_write_prints_nothing_on_refusal(tmp_path, capsys):
    """The refusal goes to standard error; standard output stays empty."""
    f = tmp_path / "p.c4"
    f.write_text("a = (1 + 2) * 3\n", encoding="utf-8")
    assert cli.main(["fmt", str(f)]) == 1
    out = capsys.readouterr()
    assert out.out == ""
    assert out.err == (
        f"c4 fmt: refusing to format {f}: the result would compute something "
        "different. The file was not changed.\n"
    )


def test_cli_write_formats_a_faithful_program(tmp_path):
    """The guard does not get in the way of a good result."""
    f = tmp_path / "p.c4"
    f.write_text("x=1\n", encoding="utf-8")
    assert cli.main(["fmt", "-w", str(f)]) == 0
    assert f.read_text(encoding="utf-8") == "x = 1\n"


def test_cli_parse_error_still_returns_two(tmp_path, capsys):
    """A file that does not parse is a different failure from a refusal."""
    f = tmp_path / "p.c4"
    f.write_text("x = = 1\n", encoding="utf-8")
    assert cli.main(["fmt", str(f)]) == 2
    assert capsys.readouterr().out == ""


def test_cli_reports_a_program_that_cannot_be_read(tmp_path, capsys):
    """The refusal line replaces the traceback and the file is kept."""
    f = tmp_path / "p.c4"
    f.write_text("serve h on :1.5\n", encoding="utf-8")
    before = f.read_bytes()
    assert cli.main(["fmt", "-w", str(f)]) == 1
    assert f.read_bytes() == before
    out = capsys.readouterr()
    assert out.out == ""
    assert out.err == (
        f"c4 fmt: refusing to format {f}: the formatter could not read this "
        "program. The file was not changed.\n"
    )


# ---------- Studio ----------


def test_studio_format_returns_the_original_on_refusal():
    """The editor keeps its text and gets a diagnostic to show."""
    src = "a = (1 + 2) * 3\n"
    result = idle.format_source(src)
    assert result["ok"] is False and result["source"] == src
    assert len(result["diagnostics"]) == 1
    assert "something different" in result["diagnostics"][0]["message"]


def test_studio_format_survives_a_program_that_cannot_be_read():
    """The editor keeps its text here too."""
    src = "serve h on :1.5\n"
    result = idle.format_source(src)
    assert result["ok"] is False and result["source"] == src
    assert "could not read" in result["diagnostics"][0]["message"]


# ---------- language server ----------


def _formatting_edits(text: str) -> list[dict]:
    """Open ``text`` in a server, request formatting, return the edits."""
    server = _Server()
    uri = "file:///p.c4"
    server.docs[uri] = text
    stream = io.BytesIO()
    server.handle(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "textDocument/formatting",
            "params": {"textDocument": {"uri": uri}},
        },
        _Writer(stream),
    )
    # The reply is one message: a header block, a blank line, a JSON body.
    _header, _, body = stream.getvalue().partition(b"\r\n\r\n")
    reply = json.loads(body.decode("utf-8"))
    assert reply["id"] == 7
    return reply["result"]


@pytest.mark.parametrize(
    "text",
    [
        "a = (1 + 2) * 3\n",  # refused
        "x = = 1\n",  # does not parse
        "serve h on :1.5\n",  # cannot be read
        "x = 1\nlang use sql\n",  # directive below the first statement
        "lang use no_such_plugin\nx = 1\n",  # unknown plugin
    ],
)
def test_language_server_sends_no_edits_on_refusal(text):
    """Without a safe result the document must stay as it is."""
    assert _formatting_edits(text) == []


def test_language_server_formats_a_faithful_program():
    """One edit replaces the document, plugin constructs included."""
    edits = _formatting_edits("lang use sql\n\nx=sql { SELECT 1 }\n")
    assert [e["newText"] for e in edits] == ["lang use sql\n\nx = sql { SELECT 1 }\n"]

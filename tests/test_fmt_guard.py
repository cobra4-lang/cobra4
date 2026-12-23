"""Tests for the guard in front of the formatter.

``format_source_safely`` must return a result only when that result is the
same program as its input, comments included. Its three callers (``c4 fmt``,
the Studio and the language server) must leave the source alone otherwise.
"""

from __future__ import annotations

import io
import json

import pytest

from cobra4 import cli, idle
from cobra4.parser import ParseError
from cobra4.tools.fmt import FormatRefused, format_source_safely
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
    assert " # b" in format_source_safely(f"x = 1\ns = {literal}\n")
    # The same literal followed by a real comment: exactly one is counted.
    with pytest.raises(FormatRefused, match=r"^1 comment"):
        format_source_safely(f"x = 1\ns = {literal} # real\n")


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


# ---------- plugin constructs ----------


def test_plugin_block_is_restored_and_its_hash_is_not_a_comment():
    """A plugin block is opaque: the formatter keeps it verbatim."""
    block = "sql {\n    SELECT '#1' # not ours\n}"
    out = format_source_safely(f"lang use sql\n\nx={block}\n")
    assert out == f"lang use sql\n\nx = {block}\n"


def test_more_than_ten_plugin_constructs_are_restored_in_place():
    """Placeholder 1 is a prefix of placeholder 10 and must not match it."""
    lines = [f'p{i} = re"[a-{chr(97 + i)}]+"' for i in range(12)]
    source = "lang use regex\n\n" + "\n".join(lines) + "\n"
    assert format_source_safely(source) == source


def test_construct_of_one_plugin_inside_another_is_restored():
    """Nested constructs come back in full, without placeholders."""
    source = 'lang use regex\nlang use sql\n\nx = sql { SELECT re"a" }\n'
    assert format_source_safely(source) == source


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


# ---------- Studio ----------


def test_studio_format_returns_the_original_on_refusal():
    """The editor keeps its text and gets a diagnostic to show."""
    src = "a = (1 + 2) * 3\n"
    result = idle.format_source(src)
    assert result["ok"] is False and result["source"] == src
    assert len(result["diagnostics"]) == 1
    assert "something different" in result["diagnostics"][0]["message"]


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

"""What cobra4 1.0 removed is refused by name, wherever a program is read.

A program written for an earlier version may still hold a removed form. It must
get an error that says the form was removed and points to the migration guide,
never a message about something else and never a run that silently does another
thing. The words themselves stay free: a program may name its own things
``deploy``, ``resource``, ``to``, ``run`` or ``host``.

Statements, file imports and plugins are syntax errors, so every tool that reads
a program reports them. Options, effects and arguments are findings of the
checker. Removed commands and switches are refused by the command line.
"""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Optional

import pytest

from cobra4 import cli
from cobra4.idle import inspect_source
from cobra4.lexer import get_parser
from cobra4.parser import ParseError, parse
from cobra4.plugins import preprocess
from cobra4.resolver import Diagnostic, resolve
from cobra4.tools.lsp import _Server, _Writer
from cobra4.typecheck import _BUILTIN_EFFECTS

GUIDE = "See docs/migration-1.0.md."

# ---------- The removed forms ----------

# Program, the line and column of the removed form, and the sentence about it.
SYNTAX = {
    "deploy": (
        "x = 1\ndeploy api to target\n",
        (2, 1),
        "the `deploy` statement was removed in cobra4 1.0",
    ),
    "resource": (
        'resource bucket = aws.s3 { name: "demo" }\n',
        (1, 1),
        "the `resource` block was removed in cobra4 1.0",
    ),
    "use-path": (
        'x = 1\nuse "lib/other.c4"\n',
        (2, 1),
        "use with a file path was removed in cobra4 1.0",
    ),
    "plugin": (
        "x = 1\nlang use prom\nprint(x)\n",
        (2, 1),
        "unknown language plugin 'prom': the `prom` plugin was removed in cobra4 1.0",
    ),
    "plugin-at-the-top": (
        "# A comment.\n\n  lang use prom\nx = 1\n",
        (3, 3),
        "unknown language plugin 'prom': the `prom` plugin was removed in cobra4 1.0",
    ),
}
CHECKER = {
    "mode": (
        'r = each i in [1, 2] in parallel(workers=2, mode="process") { i }\n',
        (1, 45),
        "the `mode` option of `parallel` was removed in cobra4 1.0",
    ),
    "effect-of-a-function": (
        "fn go() with [log, ssh] { return 1 }\n",
        (1, 20),
        "the `ssh` effect was removed in cobra4 1.0",
    ),
    "effect-of-a-sandbox": (
        "sandbox [deploy] { print(1) }\n",
        (1, 10),
        "the `deploy` effect was removed in cobra4 1.0",
    ),
    "host": (
        'h = "web1"\nr = run("uptime", host=h)\n',
        (2, 19),
        "the `host` argument of `run` was removed in cobra4 1.0",
    ),
}


def _cases(forms: dict[str, tuple]) -> pytest.MarkDecorator:
    """Run a test once for each form, with its name as the test's identifier."""
    return pytest.mark.parametrize(
        ("source", "position", "sentence"), forms.values(), ids=forms
    )


def _syntax_error(source: str) -> ParseError:
    """Read ``source`` as the command line does; return its syntax error."""
    with pytest.raises(ParseError) as caught:
        parse(preprocess(source).source)
    return caught.value


def _errors(source: str) -> list[Diagnostic]:
    """Return the errors the resolver finds in ``source``."""
    return resolve(parse(source)).errors


# ---------- Every surface ----------


@pytest.fixture
def c4(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Callable[[str, str], tuple[int, str]]:
    """Return a function that gives a program to a command of ``c4``."""
    monkeypatch.chdir(tmp_path)

    def command(name: str, source: str) -> tuple[int, str]:
        """Return the exit status of ``c4 NAME`` and everything it printed."""
        # The name makes `c4 test` take the file for a test.
        Path("test_program.c4").write_text(source, encoding="utf-8")
        try:
            status = cli.main([name, "test_program.c4"])
        except SystemExit as stopped:
            status = stopped.code
        printed = capsys.readouterr()
        return status, printed.out + printed.err

    return command


def _published(source: str) -> list[dict]:
    """Open ``source`` in the language server; return what it publishes."""
    stream = io.BytesIO()
    document = {"uri": "file:///program.c4", "text": source}
    _Server().handle(
        {"method": "textDocument/didOpen", "params": {"textDocument": document}},
        _Writer(stream),
    )
    _header, body = stream.getvalue().split(b"\r\n\r\n", 1)
    return json.loads(body)["params"]["diagnostics"]


@pytest.mark.parametrize("command", ["check", "run", "build"])
@_cases(SYNTAX | CHECKER)
def test_the_command_line_refuses_the_program(
    c4, command: str, source: str, position: tuple[int, int], sentence: str
) -> None:
    """The program is refused before it starts, with the place and the reason."""
    status, printed = c4(command, source)
    assert status == 2
    assert sentence in printed
    assert f"{position[0]}:{position[1]}" in printed
    [help_line] = [ln for ln in printed.splitlines() if ln.startswith("help: ")]
    assert help_line.endswith(GUIDE)


@_cases(SYNTAX)
def test_c4_test_reports_the_file(
    c4, source: str, position: tuple[int, int], sentence: str
) -> None:
    """A test file with a removed form fails to compile, for that reason."""
    status, printed = c4("test", source + "\nfn test_nothing() { pass }\n")
    assert status == 1
    assert "<compile>" in printed
    assert sentence in printed and GUIDE in printed


@_cases(SYNTAX | CHECKER)
def test_the_language_server_publishes_the_error(
    source: str, position: tuple[int, int], sentence: str
) -> None:
    """An editor shows one error, at the form, that names the guide."""
    [error] = [d for d in _published(source) if d["severity"] == 1]
    assert error["message"].startswith(f"{sentence}\nhelp: ")
    assert error["message"].endswith(GUIDE)
    line, column = position
    assert error["range"]["start"] == {"line": line - 1, "character": column - 1}


def test_other_syntax_errors_keep_their_published_text() -> None:
    """Only a removal adds its help line to what the editor shows."""
    [error] = _published("fn f() x\n")
    assert "help:" not in error["message"]


@_cases(SYNTAX | CHECKER)
def test_studio_shows_the_error(
    source: str, position: tuple[int, int], sentence: str
) -> None:
    """The check of Studio refuses the program and marks the place."""
    result = inspect_source(source)
    assert not result.ok
    [error] = [d for d in result.diagnostics if d.severity == "error"]
    assert sentence in error.message and error.message.endswith(GUIDE)
    assert (error.line, error.column) == position


# ---------- Statements ----------


@pytest.mark.parametrize(
    "source",
    [
        # As the first thing of a block, after another statement on the line,
        # and with a dotted name or a call where a plain name can stand.
        "fn go() { deploy api to target }\n",
        "if ready {\n    x = 1\n    deploy api to target\n}\n",
        "x = f() deploy api to target\n",
        "deploy app.handler to target\n",
        "deploy make(1, [2]) to target\n",
        "deploy event to target\n",
        # `lambda` is a word of Python, so this used to fail in Python only.
        'deploy api to aws.lambda(region="eu-west-1")\n',
        # The parser stops inside the block; the statement is what is wrong.
        'deploy api to aws.lambda() {\n    env from ".env"\n}\n',
        "deploy api to {\n",
        # What follows cannot be read at all.
        "deploy api to target\n$\n",
    ],
)
def test_deploy_statement_is_found(source: str) -> None:
    """The error is about the statement and stands at its first word."""
    error = _syntax_error(source)
    assert error.message == "the `deploy` statement was removed in cobra4 1.0"
    before = source[: source.index("deploy")]
    line = before.count("\n") + 1
    assert (error.line, error.column) == (line, len(before.rpartition("\n")[2]) + 1)


@pytest.mark.parametrize(
    "source",
    [
        # Every name is defined, so this used to run and do something else.
        "resource = 1\ny = 2\nresource x = y { }\nprint(x)\n",
        'resource artifacts = aws.s3 {\n    region: "eu-west-1"\n}\n',
        "resource data = local.file { }\n",
        "fn go() { resource x = y { } }\n",
    ],
)
def test_resource_block_is_found(source: str) -> None:
    """The error is about the block, also where the program used to run."""
    message = _syntax_error(source).message
    assert message == "the `resource` block was removed in cobra4 1.0"


# Where the lexer keeps the line ends and where it drops them, so that nothing but
# the last value of a line stands before the statement on the next one. ``BODY``
# is replaced with two lines.
BLOCKS = {
    "module": "BODY\n",
    "if": "if ready {\nBODY\n}\n",
    "try": "try {\nBODY\n} catch ValueError {\nBODY\n}\n",
    "match": "match x {\n  case 1 {\nBODY\n}\n}\n",
    "match-on-a-dict": 'match x {\n  case {"a": y} {\nBODY\n}\n}\n',
    "sandbox": "sandbox [log] {\nBODY\n}\n",
    "sandbox-one-line": "sandbox [log] { BODY }\n",
    "if-in-a-sandbox": "sandbox [log] {\nif ready {\nBODY\n}\n}\n",
    "function-with-a-dict": "fn go(options={}) {\nBODY\n}\n",
    "loop-over-a-set": "for x in {1, 2} {\nBODY\n}\n",
    "lambda": "go = fn() {\nBODY\n}\n",
    "lambda-as-an-argument": "call(fn() {\nBODY\n})\n",
    "each-in-a-list": "r = [each x in xs {\nBODY\n}]\n",
    "class": "class A {\nBODY\n}\n",
}
# Everything a statement can end with, one for each kind of last token.
LINE_ENDS = [
    "done = None",
    "ready = True",
    "ready = False",
    "pass",
    "break",
    "continue",
    "return",
    "raise",
    "x = f()?",
    "x = y",
    "x = 1",
    'x = "text"',
    "x = f(1)",
    "x = xs[0]",
    "x = {}",
    "x = y.name",
    "x = event",
]


@pytest.mark.parametrize("statement", ["deploy api to target", "resource x = y { }"])
@pytest.mark.parametrize("block", BLOCKS.values(), ids=BLOCKS)
def test_statement_is_found_after_any_line(block: str, statement: str) -> None:
    """What the line above ends with does not hide it, in any kind of block."""
    missed = []
    for line in LINE_ENDS:
        source = block.replace("BODY", f"{line}\n{statement}")
        try:
            parse(source)
        except ParseError as error:
            if "removed" in error.message:
                continue
        missed.append(source)
    assert missed == []


@pytest.mark.parametrize(
    "before",
    ["pass", "x = True", "x = None", "x = f()?", "return", "break", "continue"],
)
def test_resource_block_is_found_after_a_statement_on_the_line(before: str) -> None:
    """Nothing separates two statements, so the first may end with any token."""
    # An empty `return` and a value look alike: there the word is what is returned.
    source = f"fn go() {{ while x {{ {before} resource x = y {{ }} }} }}\n"
    if before == "return":
        assert resolve(parse(source)).errors == []
    else:
        assert "`resource` block" in _syntax_error(source).message


def test_removed_forms_in_a_sandbox_are_refused_by_the_command_line(c4) -> None:
    """Neither program ends with status 0, whatever its names mean."""
    first = "sandbox [log] {\n    done = None\n    deploy api to target\n}\n"
    second = (
        "resource = 1\ny = 2\nsandbox [log] {\n    ready = True\n"
        '    resource x = y { }\n}\nprint("ran")\n'
    )
    for command in ("check", "run"):
        status, printed = c4(command, first)
        assert status == 2
        assert "the `deploy` statement was removed in cobra4 1.0" in printed
        status, printed = c4(command, second)
        assert status == 2
        assert "the `resource` block was removed in cobra4 1.0" in printed
        assert "ran" not in printed.splitlines()


@pytest.mark.parametrize("name", ["use-path", "plugin"])
def test_use_in_a_sandbox_is_found(name: str) -> None:
    """The forms that start with other words follow the same rule."""
    line = {"use-path": 'use "a.c4"', "plugin": "lang use prom"}[name]
    error = _syntax_error(f"sandbox [log] {{\n  x = None\n  {line}\n}}\n")
    assert "removed" in error.message
    assert (error.line, error.column) == (3, 3)


def test_a_statement_may_continue_on_the_next_line() -> None:
    """A backslash and an open bracket keep the line going; a comment does not."""
    for source in ("deploy api \\\n  to target\n", "deploy make(\n1\n) to target\n"):
        assert "`deploy` statement" in _syntax_error(source).message
    source = "sandbox [log] {\nresource  # not continued \\\nx = 1\n}\n"
    assert resolve(parse(source)).errors == []


@pytest.mark.parametrize("statement", ["deploy api to target", "resource x = y { }"])
@pytest.mark.parametrize(
    "place",
    ["data", "workflow", "match-before-a-case", "match-after-a-case"]
    + ["after-a-decorator"],
)
def test_statement_is_named_where_none_can_stand(place: str, statement: str) -> None:
    """The parser stops in the statement, which explains it best."""
    error = _syntax_error(LINES[place].replace("LINE", statement))
    assert f"the `{statement.split()[0]}` " in error.message
    assert error.column == 1


def test_a_missing_comma_is_not_called_a_removed_block() -> None:
    """In the middle of a line the words are more likely ordinary names."""
    assert "removed" not in _syntax_error("connect(resource port = 1)\n").message


def test_an_earlier_syntax_error_comes_first() -> None:
    """A removed form further down does not hide a mistake above it."""
    error = _syntax_error("x = )\ndeploy api to target\n")
    assert error.line == 1
    assert "removed" not in error.message


# ---------- use ----------


@pytest.mark.parametrize("target", ['"json"', "'lib/other.c4'", '"""other.c4"""'])
def test_use_with_any_string_is_found(target: str) -> None:
    """The help says how to write the module instead."""
    error = _syntax_error(f"use {target}\n")
    assert error.message == "use with a file path was removed in cobra4 1.0"
    assert error.hint is not None and "`use json`" in error.hint


# ---------- lang use ----------


@pytest.mark.parametrize("name", ["graphql", "llm", "prom", "regex", "yaml"])
def test_removed_plugin_is_named_above_and_below_the_first_statement(name: str) -> None:
    """The place of the line does not matter."""
    sentence = (
        f"unknown language plugin '{name}': "
        f"the `{name}` plugin was removed in cobra4 1.0"
    )
    with pytest.raises(ValueError) as caught:
        preprocess(f"lang use {name}\nx = 1\n")
    first, last = str(caught.value).splitlines()
    assert first == sentence
    assert last.startswith("help: ") and last.endswith(GUIDE)
    error = _syntax_error(f"x = 1\nlang use {name}\n")
    assert (error.message, error.line) == (sentence, 2)


# Places for a line of its own in a program that is correct without the line. The
# loader blanks a directive in all of them, so nobody else would notice it.
LINES = {
    "data": "data E {\n    A(x: int)\nLINE\n    B(y: int)\n}\n",
    "data-first": "data E {\nLINE\n    A(x: int)\n}\n",
    "workflow": "workflow w {\nLINE\n    a = task print(1)\n}\n",
    "workflow-last": "workflow w {\n    a = task print(1)\nLINE\n}\n",
    "match-before-a-case": "match 1 {\nLINE\n    case 1 { pass }\n}\n",
    "match-after-a-case": "match 1 {\n    case 1 { pass }\nLINE\n}\n",
    "dict-first": 'd = {\nLINE\n    "a": 1,\n}\n',
    "dict-later": 'd = {\n    "a": 1,\nLINE\n    "b": 2\n}\n',
    "list-after-a-comma": "xs = [\n    1,\nLINE\n    2\n]\n",
    "list-after-a-value": "xs = [\n    1\nLINE\n]\n",
    "arguments": "print(\nLINE\n    1\n)\n",
    "parameters": "fn f(\nLINE\n    a\n) = a\n",
    "after-a-decorator": "@smart\nLINE\nfn f(x) = x\n",
    "after-an-operator": "x = (1 +\nLINE\n    2)\n",
    "after-an-attribute-dot": "use sys\nx = (sys.\nLINE\n    argv)\n",
    "between-branches": "if True { pass }\nLINE\nprint(1)\n",
    "sandbox": "sandbox [log] {\n    x = None\nLINE\n}\n",
    "after-return": "fn f() {\n    return\nLINE\n}\n",
    "class": "class A {\nLINE\n    x = 1\n}\n",
}
_places = pytest.mark.parametrize("place", LINES.values(), ids=LINES)


@_places
def test_directive_of_a_removed_plugin_is_never_blanked(c4, place: str) -> None:
    """Every line the loader takes for a directive is looked at first."""
    source = place.replace("LINE", "    lang use prom")
    for command in ("check", "run"):
        status, printed = c4(command, source)
        assert status == 2
        assert SYNTAX["plugin"][2] in printed
        assert GUIDE in printed
    error = _syntax_error(source)
    line = source[: source.index("lang use")].count("\n") + 1
    assert (error.line, error.column) == (line, 5)


@_places
def test_directive_of_a_kept_plugin_works_in_every_place(c4, place: str) -> None:
    """`lang use sql` is allowed wherever it was: the line is only blanked."""
    for line in ("    lang use sql", "", "    # lang use prom"):
        status, printed = c4("check", "x = 1\n" + place.replace("LINE", line))
        assert (status, "removed" in printed) == (0, False), printed


@_places
def test_directive_inside_a_string_is_text(place: str) -> None:
    """A string over several lines may hold such a line next to any place."""
    text = '\ns = """\nlang use prom\n"""\n'
    source = place.replace("LINE", "") + text
    assert _errors(preprocess(source).source) == []


def test_directive_in_a_string_does_not_hide_a_real_one() -> None:
    """Only the line that is code is reported."""
    source = 's = """\nlang use yaml\n"""\nxs = [\nlang use prom\n]\n'
    error = _syntax_error(source)
    assert "'prom'" in error.message
    assert error.line == 5


@pytest.mark.parametrize("blank", ["\t", "\u00a0", "\u3000"])
def test_directive_may_have_any_kind_of_blank(blank: str) -> None:
    """The loader takes these lines for directives, so they are looked at too."""
    source = f"x = 1\n{blank}lang{blank}use{blank}prom{blank}\n"
    error = _syntax_error(source)
    assert "'prom'" in error.message
    assert (error.line, error.column) == (2, 2)


def test_directive_after_a_continued_line_is_found() -> None:
    """A backslash joins the lines for the grammar, but not for the loader."""
    for start in ("y = \\\n", "fn f() {\n    return \\\n"):
        end = "}\n" if "{" in start else ""
        error = _syntax_error("lang = 1\n" + start + "lang use prom\n" + end)
        assert "'prom'" in error.message


def test_directive_after_a_backslash_is_found_where_no_name_can_stand(c4) -> None:
    """The lexer refuses the word there before it is a token."""
    source = 'match 1 { \\\nlang use prom\n    case 1 { pass }\n}\nprint("ran")\n'
    for command in ("check", "run"):
        status, printed = c4(command, source)
        assert status == 2
        assert SYNTAX["plugin"][2] in printed
    error = _syntax_error(source)
    assert (error.line, error.column) == (2, 1)


def _outcome(source: str) -> Optional[str]:
    """Return the message of the syntax error in ``source``, if it has one."""
    try:
        parse(preprocess(source).source)
    except ParseError as error:
        return error.message
    return None


# The last one is left alone only in text that does not come from a file: reading a
# file turns it into a new line.
@pytest.mark.parametrize(
    "line_end", ["\n", " \\\n", "\r"], ids=["new-line", "backslash", "return"]
)
@_places
def test_no_directive_between_two_tokens_is_silent(place: str, line_end: str) -> None:
    """Where the program is correct without the line, the line is the error."""
    # Above the first statement the loader itself refuses the plugin.
    program = "x = 1\n" + place.replace("LINE\n", "")
    starts = [token.start_pos for token in get_parser().lex(program)][1:]
    checked = 0
    for at in (*starts, len(program)):
        before, after = program[:at] + line_end, "\n" + program[at:]
        if _outcome(before + after) is None:
            checked += 1
            message = _outcome(before + "lang use prom" + after)
            assert message == SYNTAX["plugin"][2], before
    assert checked


def test_lang_as_a_value_before_a_use_is_legal() -> None:
    """On a line with other code this is no directive, but two statements."""
    source = "lang = 1\ny = lang use yaml\nprint(y)\n"
    assert _errors(preprocess(source).source) == []


def test_removed_plugin_is_found_below_a_block_of_sql() -> None:
    """The text of the query is not code, so it cannot hide the line."""
    source = (
        "lang use sql\n"
        "rows = sql { SELECT 'a;b' FROM t WHERE c = $1 }\n"
        "lang use prom\n"
    )
    assert _syntax_error(source).line == 3


def test_plugin_that_never_existed_is_not_called_removed() -> None:
    """Any other name keeps its message."""
    with pytest.raises(ValueError) as caught:
        preprocess("lang use nope\nx = 1\n")
    assert str(caught.value) == "unknown language plugin 'nope'"


@pytest.mark.parametrize("command", ["check", "run", "build", "fmt", "doc"])
@pytest.mark.parametrize(
    ("name", "sentence", "help_lines"),
    [
        ("prom", SYNTAX["plugin"][2], [f"help: {GUIDE}"]),
        ("nope", "unknown language plugin 'nope'", []),
    ],
)
def test_plugin_named_first_is_reported_like_any_syntax_error(
    c4, command: str, name: str, sentence: str, help_lines: list[str]
) -> None:
    """The whole report: the message, the place, the line, and the help if any."""
    status, printed = c4(command, f"lang use {name}\nx = 1\n")
    assert status == 2
    assert printed.splitlines() == [
        f"error: {sentence}",
        "  --> test_program.c4:1:1",
        "   |",
        f"   1 | lang use {name}",
        "   | ^",
        *help_lines,
    ]


def test_studio_marks_an_unknown_plugin_named_first() -> None:
    """The editor can show the place, below a plugin that exists too."""
    [error] = inspect_source("lang use sql\nlang use nope\nx = 1\n").diagnostics
    assert "unknown language plugin 'nope'" in error.message
    assert (error.line, error.column) == (2, 1)


# ---------- parallel ----------


@pytest.mark.parametrize(
    "source",
    [
        # Any value counts, and so does a loop that is not a value.
        'r = each i in xs in parallel(mode="thread") { i }\n',
        "r = each i in xs in parallel(mode=chosen) { i }\n",
        'each i in xs in parallel(mode="process") { print(i) }\n',
        "sandbox [log] { each i in xs in parallel(mode=1) { log(i) } }\n",
        'class A { fn m(self) = each i in xs in parallel(mode="process") { i } }\n',
    ],
)
def test_mode_of_a_parallel_loop_is_an_error(source: str) -> None:
    """The option is gone, whatever its value and wherever the loop stands."""
    [error] = _errors(source)
    assert error.message == "the `mode` option of `parallel` was removed in cobra4 1.0"
    assert error.loc is not None
    assert error.loc.column == source.index("mode=") + 1


# ---------- Effects ----------


def test_each_removed_effect_is_reported_at_its_name() -> None:
    """Two names give two findings; the kept and the unknown ones give none."""
    errors = _errors("fn go() with [ssh, fs, deploy, nonsense] = 1\n")
    assert [(e.message, e.loc.column) for e in errors] == [
        ("the `ssh` effect was removed in cobra4 1.0", 15),
        ("the `deploy` effect was removed in cobra4 1.0", 24),
    ]


def test_the_help_for_ssh_names_the_effect_of_run() -> None:
    """The effect that `run` needs now is part of the help."""
    [error] = _errors("sandbox [ssh] { pass }\n")
    assert "`run` needs `proc`" in error.help
    assert error.help.endswith(GUIDE)


def test_effect_names_are_still_plain_text() -> None:
    """Knowing where a name stands changes nothing for the other tools."""
    [declaration] = parse("fn go() with [log, fs] = 1\n").body
    assert declaration.effects == ["log", "fs"]
    assert repr(declaration.effects) == "['log', 'fs']"


def test_builtin_effect_of_run_is_proc() -> None:
    """`run` starts a local process: that is its only effect, and no built-in
    needs an effect of the removed remote features."""
    assert _BUILTIN_EFFECTS["run"] == frozenset({"proc"})
    assert not {"ssh", "deploy"} & frozenset().union(*_BUILTIN_EFFECTS.values())


# ---------- run(host=) ----------


@pytest.mark.parametrize(
    "source",
    [
        'fn go(h) = run("uptime", host=h)\n',
        'sandbox [proc] { run("uptime", host="web1") }\n',
        'workflow w { a = task run("uptime", host="web1") }\n',
        # Names that belong to another scope do not replace the built-in.
        'class A { fn run(self) = 1\n fn m(self) = run("x", host=1) }\n',
        'fn other(run) = 1\nrun("x", host=1)\n',
    ],
)
def test_host_of_the_built_in_run_is_an_error(source: str) -> None:
    """The keyword is refused where `run` is cobra4's own."""
    messages = [e.message for e in _errors(source)]
    assert messages == ["the `host` argument of `run` was removed in cobra4 1.0"]


@pytest.mark.parametrize(
    "source",
    [
        'fn run(cmd, host) = host\nrun("x", host=1)\n',
        'fn go(run) = run("x", host=1)\n',
        'fn go() { run = connect\n return fn() = run("x", host=1) }\n',
        'use tools as run\nrun("x", host=1)\n',
        'for run in tools { run("x", host=1) }\n',
        'match tool { case [run, *rest] { run("x", host=1) } }\n',
        # A handler of the user decides which arguments it takes.
        '@run.register(when=remote)\nfn over(cmd, host) = 1\nrun("x", host=1)\n',
        'run.register(over, priority=1)\nrun("x", host=1)\n',
        # Other functions and methods.
        'client.run("x", host=1)\nconnect(host=1)\n',
    ],
)
def test_host_of_another_run_is_legal(source: str) -> None:
    """A program may have a `run` of its own, with a host."""
    assert _errors(source) == []


# ---------- Undefined names ----------


@pytest.mark.parametrize(
    "name",
    "Host inventory fan_out env_from aws gcp azure k8s fly".split(),
)
def test_undefined_name_says_that_it_was_removed(name: str) -> None:
    """The finding stays the warning it was and gains the sentence."""
    [finding] = resolve(parse(f"x = {name}\n")).diagnostics
    assert (finding.severity, finding.code) == ("warning", "W003")
    assert finding.message == (
        f"undefined name '{name}': the `{name}` built-in was removed in cobra4 1.0"
    )
    assert finding.help.endswith(GUIDE)


def test_other_undefined_names_keep_their_text() -> None:
    """A name that never existed is only undefined."""
    [finding] = resolve(parse("x = nothing\n")).diagnostics
    assert str(finding) == "WARNING [W003] at 1:5: undefined name 'nothing'"


def test_a_name_the_program_defines_is_no_finding() -> None:
    """The removed names are free for everybody."""
    assert resolve(parse("inventory = [1]\nprint(inventory)\n")).diagnostics == []


# ---------- Not errors ----------


@pytest.mark.parametrize(
    "source",
    [
        "deploy = 3\nresource = 2\nto = 1\n",
        "fn resource(to) = to\nresource(1)\n",
        "fn deploy(resource) { return resource }\ndeploy(resource=1)\n",
        'd = {"deploy": 1, "resource": 2}\n',
        "deploy = 1\nto = 2\nd = {deploy: to}\n",
        # The words after something they belong to, and as operands.
        "x.deploy = 1\nx.resource = y\n",
        "r = deploy in to\nr = deploy if to else 1\nr = deploy and to\n",
        "r = [each_one, deploy if to else 1]\n{ deploy or to }\n",
        "if deploy { resource = to }\nfor resource in deploy { to = 1 }\n",
        "resource += 1\nresource == x\nresource.name = 1\nresource[0] = 1\n",
        # A line break ends the statement.
        "deploy\napi\nto\nresource\nx = 1\n",
        "lang\nuse prom\n",
        "resource\nx = 3\n",
        # Also where the lexer drops the line breaks.
        "sandbox [log] {\n    resource\n    x = 2\n}\n",
        "sandbox [log] {\n    deploy\n    api\n    to\n}\n",
        "sandbox [log] {\n    deploy api\n    to = 1\n}\n",
        "sandbox [log] {\n    lang\n    use prom\n}\n",
        "f(fn() {\n    x = 1\n    resource\n    x = 2\n})\n",
        # The end of a statement, before another one on the same line.
        "y = resource x = 1\ny = not resource x = 1\nuse a as resource x = 1\n",
        "use resource\nuse deploy as to\nuse yaml\nuse regex\n",
        # Text is not code.
        'print("deploy api to target")\n# resource x = y { }\n',
        '"""\ndeploy api to target\nresource x = y\nuse "a.c4"\nlang use prom\n"""\n',
        "x = 1  # use \"a.c4\" and lang use prom\ns = 'resource x = 1'\n",
        "r = each i in xs in parallel(workers=2, timeout=1) { i }\n",
        "f(mode=1, host=2)\n",
    ],
)
def test_the_words_stay_ordinary_names(source: str) -> None:
    """No removed form is seen where there is none."""
    assert _errors(preprocess(source).source) == []


# ---------- Commands, switches and settings ----------

# What `c4` says about each removed command, whatever follows its name.
_REMOVED = (
    "c4: the `{}` command was removed in cobra4 1.0{}. See docs/migration-1.0.md.\n"
)


@pytest.mark.parametrize(
    ("argv", "printed"),
    [
        (["infra"], _REMOVED.format("infra", "")),
        (["infra", "plan", "x.c4", "--state", "s"], _REMOVED.format("infra", "")),
        (["plugin"], _REMOVED.format("plugin", "")),
        (["plugin", "list"], _REMOVED.format("plugin", "")),
        (["plugin", "--help"], _REMOVED.format("plugin", "")),
        (["deps", "list"], _REMOVED.format("deps", "")),
        (["bench"], _REMOVED.format("bench", "")),
        (["idle", "--port", "0"], _REMOVED.format("idle", "; use `c4 studio`")),
        # A switch that is gone is an unknown argument of a command that stays.
        (["build", "x.c4", "--source-map"], None),
        (["check", "x.c4", "--no-types"], None),
        (["check", "x.c4", "--no-undefined"], None),
        (["check", "x.c4", "--no-shadowing"], None),
        (["check", "x.c4", "--no-dispatch"], None),
        (["doctor", "--online"], None),
    ],
    ids=lambda value: " ".join(value) if isinstance(value, list) else "",
)
def test_removed_commands_and_switches_exit_with_status_2(
    argv, printed, tmp_path, monkeypatch, capsys
):
    """A removed command or switch is refused by name and nothing runs."""
    # In this process, so that Studio cannot start if `idle` ever comes back.
    monkeypatch.setattr("cobra4.idle.serve", lambda **_options: 0)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "x.c4").write_text("x = 1\n", encoding="utf-8")
    try:
        status = cli.main(argv)
    except SystemExit as stopped:
        status = stopped.code
    assert status == 2
    out, err = capsys.readouterr()
    assert out == ""
    if printed is None:
        assert f"unrecognized arguments: {argv[-1]}" in err
    else:
        assert err == printed


def test_doctor_names_the_ignored_tables_of_an_earlier_version(
    tmp_path, monkeypatch, capsys
):
    """The tables that removed features read are named, and nothing fails."""
    (tmp_path / "cobra4.toml").write_text(
        '[project]\nname = "demo"\n[deps]\nrequests = "2.31.0"\n'
        '[lang]\nplugins = ["sql"]\n[hosts.web1]\naddr = "192.0.2.1"\n'
        '[hosts.web2]\n[groups]\nprod = ["web1"]\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    assert cli.main(["doctor"]) == 0
    assert (
        "[warn] cobra4.toml: ignored: [deps], [lang], [hosts], [groups]; "
        in capsys.readouterr().out
    )

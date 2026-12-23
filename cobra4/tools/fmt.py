"""Canonical formatter for cobra4 — emits stable cobra4 source from the AST.

Style:
- 4-space indent
- Opening ``{`` on the same line as the keyword/signature (K&R-ish)
- One blank line between top-level declarations
- ``,`` after every list/dict/tuple element (trailing OK)
- Operators surrounded by spaces; no space inside ``()`` ``[]`` ``{}``
- ``log("hi", n=3)`` — no space before ``=`` in keyword args
- ``fn name(a, b) { ... }`` — block bodies use newlines

Output is deterministic; running ``c4 fmt`` twice is a no-op.

Tools call ``format_source_safely``: it refuses, instead of returning a
text that differs from the source in more than spacing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, fields
from typing import Optional

from lark.exceptions import LarkError

from cobra4 import ast_nodes as N
from cobra4.lexer import get_parser, tokenize
from cobra4.parser import ParseError, parse
from cobra4.plugins.api import LanguagePlugin
from cobra4.plugins.loader import (
    _LANG_USE_RE,
    preprocess,
    preserve_plugin_constructs,
)


@dataclass
class _F:
    indent: int = 0
    out: list[str] = field(default_factory=list)

    def line(self, s: str = "") -> None:
        prefix = "    " * self.indent
        self.out.append((prefix + s) if s else "")

    def write_inline(self, s: str) -> None:
        if not self.out:
            self.out.append(s)
            return
        self.out[-1] += s

    def text(self) -> str:
        # Strip trailing blank lines; ensure exactly one trailing newline.
        while self.out and not self.out[-1].strip():
            self.out.pop()
        return "\n".join(self.out) + "\n"


def format_module(module: N.Module) -> str:
    f = _F()
    prev_kind: Optional[type] = None
    for s in module.body:
        # Insert blank line before fn/class declarations (after the first).
        if prev_kind is not None and isinstance(s, (N.FnDecl, N.ClassDecl)):
            f.line()
        _stmt(f, s)
        prev_kind = type(s)
    return f.text()


# ---------- Safe entry point ----------


class FormatRefused(Exception):
    """The formatted text would not be the same program.

    The message is the reason, as one sentence without a final period.
    """


@dataclass
class _Program:
    """What must survive formatting, read from one source text."""

    module: N.Module  # read with placeholders; this is what gets formatted
    compiled: N.Module  # what the compiler reads, plugin syntax expanded
    directives: list[str]  # leading `lang use NAME` lines
    constructs: list[tuple[str, str]]  # (placeholder, plugin construct)
    text: str  # the source with placeholders and without directives
    rewritten_by: Optional[str]  # plugin whose syntax did not survive in `text`


def format_source_safely(source: str, *, source_path: str = "<fmt>") -> str:
    """Format ``source``, or refuse when the result is not the same program.

    ``format_module`` works from the syntax tree, which has no comments, no
    redundant syntax and only the parsed value of a literal, so its output
    can differ from what was written. The finished text is therefore read
    again and compared with the input: only spacing may change.

    Raises ``ParseError`` when ``source`` does not parse, ``ValueError``
    when it asks for an unknown language plugin and ``FormatRefused`` when
    the result would lose or change something.
    """
    before = _read_input(source, source_path)

    try:
        formatted = format_module(before.module)
    except Exception:
        # Whatever went wrong in there, no text came out that could be used.
        raise FormatRefused("the formatter could not print this program") from None
    # Undo the replacements last to first: a construct found later can hold
    # the placeholder of an earlier one, and placeholder 1 is a prefix of
    # placeholder 10.
    for placeholder, construct in reversed(before.constructs):
        formatted = formatted.replace(placeholder, construct)
    if before.directives:
        formatted = "\n".join(before.directives) + "\n\n" + formatted

    try:
        after = _read_program(formatted, source_path)
    except Exception:
        # A result that cannot be read back, for any reason, proves nothing.
        raise FormatRefused("the result does not parse") from None
    if before.rewritten_by is not None:
        raise FormatRefused(
            "the formatter cannot keep the syntax of the plugin "
            f'"{before.rewritten_by}"'
        )
    if _has_directive(before.text):
        raise FormatRefused(
            'a "lang use" line below the first statement cannot be kept'
        )
    if (
        not _same_tree(before.module, after.module)
        or not _same_tree(before.compiled, after.compiled)
        or before.directives != after.directives
        or before.constructs != after.constructs
    ):
        raise FormatRefused("the result would compute something different")
    if not _same_tokens(before.text, after.text):
        raise FormatRefused("the result would change the code, not only its spacing")
    comments, kept = _comments(before.text), _comments(after.text)
    if comments != kept:
        # The formatter never writes a comment, so a difference is a loss.
        lost = len(comments) - len(kept)
        raise FormatRefused(f"{lost} comment(s) would be lost")
    return formatted


def _read_input(source: str, source_path: str) -> _Program:
    """Read the source to format, reporting unexpected failures as refusals.

    ``ParseError`` and the ``ValueError`` for an unknown plugin explain
    themselves and pass through.
    """
    unreadable = "the formatter could not read this program"
    try:
        # Loads the plugins only, so a ValueError here is about their names.
        preserve_plugin_constructs("\n".join(_split_header(source)[0]))
    except ValueError:
        raise
    except Exception:
        raise FormatRefused(unreadable) from None
    try:
        return _read_program(source, source_path)
    except ParseError:
        raise
    except Exception:
        # For example a tree too deep for the interpreter, or a value that
        # the grammar accepts and the transformer rejects.
        raise FormatRefused(unreadable) from None


def _read_program(source: str, source_path: str) -> _Program:
    """Parse ``source`` with its plugin constructs replaced by placeholders.

    Tokens and comments are later compared on the text with placeholders,
    so a ``#`` inside a plugin construct is not taken for a comment.
    """
    directives, header, original_body = _split_header(source)
    body, constructs, plugins = preserve_plugin_constructs(source)
    # `body` starts at the first statement. Putting the header back keeps
    # its comments in view and the line numbers of parse errors right.
    text = header + body
    return _Program(
        module=parse(text, source_path=source_path),
        compiled=parse(preprocess(source).source, source_path=source_path),
        directives=directives,
        constructs=constructs,
        text=text,
        rewritten_by=_rewriting_plugin(original_body, plugins),
    )


def _rewriting_plugin(body: str, plugins: list[LanguagePlugin]) -> Optional[str]:
    """Return the first plugin that expands its syntax in ``body``, if any.

    ``preserve_plugin_constructs`` runs the source rewriting of a plugin
    that cannot preserve its constructs, and does not report it. The same
    steps are repeated here to see whether that changed anything. When it
    did not, the text with placeholders is still what the user wrote.
    """
    for plugin in plugins:
        if plugin.preserve_for_format is not None:
            body, _constructs = plugin.preserve_for_format(body)
        elif plugin.transform_source(body) != body:
            return plugin.name
    return None


def _split_header(source: str) -> tuple[list[str], str, str]:
    """Return the leading ``lang use`` lines, the text above the body, the body.

    Directives are blanked in the returned text, because the grammar does
    not know them.
    """
    lines = source.splitlines(keepends=True)
    # The loader decides where the body starts. With every directive turned
    # into a comment it loads no plugin and returns the body untouched, so
    # the lines it left out are the header.
    plain = "".join("#\n" if _is_directive(line) else line for line in lines)
    body, _constructs, _plugins = preserve_plugin_constructs(plain)
    size = len(lines) - len(body.splitlines())

    directives = [line.strip() for line in lines[:size] if _is_directive(line)]
    header = ["\n" if _is_directive(line) else line for line in lines[:size]]
    return directives, "".join(header), "".join(lines[size:])


def _is_directive(line: str) -> bool:
    """Tell whether the compiler takes ``line`` for a ``lang use`` line."""
    return _LANG_USE_RE.match(line.rstrip("\n")) is not None


def _has_directive(text: str) -> bool:
    """Tell whether a ``lang use`` line is left below the header of ``text``.

    ``text`` has its leading directives blanked and its plugin constructs
    replaced. The compiler accepts such a line anywhere, but to the grammar
    it is two statements, which the formatter writes on two lines.
    """
    return any(_is_directive(line) for line in text.splitlines(keepends=True))


def _same_tokens(left: str, right: str) -> bool:
    """Tell whether two texts have the same tokens, line breaks left out.

    The lexer already leaves out blanks and comments. Line breaks can still
    matter, to end a statement or a ``lang use`` line; comparing the trees
    covers that. A text the lexer rejects counts as different, because
    nothing can be shown about it.
    """
    try:
        sides = [
            [(t.type, str(t)) for t in tokenize(text) if t.type != "_NL"]
            for text in (left, right)
        ]
    except LarkError:
        return False
    return sides[0] == sides[1]


def _comments(text: str) -> list[str]:
    """Return the comments of ``text``, a source that parses, in order.

    The patterns come from the grammar's own terminals, so strings are
    recognised exactly as the lexer does. Names are matched too: without
    them the ``r`` that ends a name could be read as a raw string prefix.
    """
    patterns = {t.name: t.pattern.to_regexp() for t in get_parser().terminals}
    scanner = re.compile(
        f"{patterns['STRING']}|{patterns['NAME']}|(?P<comment>{patterns['COMMENT']})"
    )
    found = (m.group("comment") for m in scanner.finditer(text))
    # A comment runs up to the line feed and so includes a carriage return.
    return [c.rstrip("\r") for c in found if c is not None]


def _same_tree(left: object, right: object) -> bool:
    """Compare two syntax trees, ignoring source positions.

    Uses an explicit stack, so a deeply nested program cannot exhaust the
    interpreter's recursion limit here.
    """
    pending = [(left, right)]
    while pending:
        a, b = pending.pop()
        if type(a) is not type(b):
            return False
        if isinstance(a, N.Node):
            pending.extend(
                (getattr(a, f.name), getattr(b, f.name))
                for f in fields(a)
                if f.name != "loc"
            )
        elif isinstance(a, (list, tuple)):
            if len(a) != len(b):
                return False
            pending.extend(zip(a, b))
        elif a != b:
            return False
    return True


# ---------- Statements ----------


def _stmt(f: _F, s: N.Stmt) -> None:
    if isinstance(s, N.Pass):
        f.line("pass")
    elif isinstance(s, N.Break):
        f.line("break")
    elif isinstance(s, N.Continue):
        f.line("continue")
    elif isinstance(s, N.Return):
        f.line("return" if s.value is None else f"return {_expr(s.value)}")
    elif isinstance(s, N.Raise):
        f.line("raise" if s.value is None else f"raise {_expr(s.value)}")
    elif isinstance(s, N.ExprStmt):
        f.line(_expr(s.value))
    elif isinstance(s, N.Assign):
        targets = ", ".join(_expr(t) for t in s.targets)
        f.line(f"{targets} = {_expr(s.value)}")
    elif isinstance(s, N.AugAssign):
        f.line(f"{_expr(s.target)} {s.op} {_expr(s.value)}")
    elif isinstance(s, N.If):
        _if_stmt(f, s)
    elif isinstance(s, N.While):
        f.line(f"while {_expr(s.cond)} {{")
        _block(f, s.body)
        f.line("}")
    elif isinstance(s, N.For):
        head = f"for {s.var} in {_expr(s.iterable)}"
        if s.where is not None:
            head += f" where {_expr(s.where)}"
        f.line(head + " {")
        _block(f, s.body)
        f.line("}")
    elif isinstance(s, N.Each):
        head = f"each {s.var} in {_expr(s.iterable)}"
        if s.parallel:
            opts = _arg_list(s.parallel_args)
            head += f" in parallel({opts})" if opts else " in parallel"
        if s.where is not None:
            head += f" where {_expr(s.where)}"
        f.line(head + " {")
        _block(f, s.body)
        f.line("}")
    elif isinstance(s, N.Every):
        f.line(f"every {_duration(s.seconds)} {{")
        _block(f, s.body)
        f.line("}")
    elif isinstance(s, N.OnEvent):
        f.line(f"on event from {_expr(s.source)} {{")
        _block(f, s.body)
        f.line("}")
    elif isinstance(s, N.Match):
        f.line(f"match {_expr(s.subject)} {{")
        f.indent += 1
        for c in s.cases:
            head = f"case {_pattern(c.pattern)}"
            if c.guard is not None:
                head += f" if {_expr(c.guard)}"
            f.line(head + " {")
            _block(f, c.body)
            f.line("}")
        f.indent -= 1
        f.line("}")
    elif isinstance(s, N.Try):
        f.line("try {")
        _block(f, s.body)
        f.line("}")
        for c in s.catches:
            head = f"catch {_expr(c.exc)}"
            if c.name:
                head += f" as {c.name}"
            f.line(head + " {")
            _block(f, c.body)
            f.line("}")
        if s.finally_body:
            f.line("finally {")
            _block(f, s.finally_body)
            f.line("}")
    elif isinstance(s, N.Serve):
        f.line(f"serve {_expr(s.handler)} on :{s.port}")
    elif isinstance(s, N.Deploy):
        head = f"deploy {_expr(s.handler)} to {_expr(s.target)}"
        if s.body:
            f.line(head + " {")
            _block(f, s.body)
            f.line("}")
        else:
            f.line(head)
    elif isinstance(s, N.Use):
        target = f'"{s.target}"' if s.is_string else s.target
        f.line(f"use {target}" + (f" as {s.alias}" if s.alias else ""))
    elif isinstance(s, N.FnDecl):
        _fn_decl(f, s)
    elif isinstance(s, N.ClassDecl):
        sup = "(" + ", ".join(_type(t) for t in s.supers) + ")" if s.supers else ""
        f.line(f"class {s.name}{sup} {{")
        _block(f, s.body)
        f.line("}")


def _if_stmt(f: _F, s: N.If) -> None:
    f.line(f"if {_expr(s.cond)} {{")
    _block(f, s.body)
    f.line("}")
    for cond, body in s.elifs:
        f.line(f"elif {_expr(cond)} {{")
        _block(f, body)
        f.line("}")
    if s.orelse:
        f.line("else {")
        _block(f, s.orelse)
        f.line("}")


def _block(f: _F, body: list[N.Stmt]) -> None:
    if not body:
        f.indent += 1
        f.line("pass")
        f.indent -= 1
        return
    f.indent += 1
    for s in body:
        _stmt(f, s)
    f.indent -= 1


def _fn_decl(f: _F, s: N.FnDecl) -> None:
    for d in s.decorators:
        head = f"@{d.name}"
        if d.has_call:
            head += f"({_arg_list(d.args)})"
        f.line(head)
    params = ", ".join(_param(p) for p in s.params)
    ret = f" -> {_type(s.return_type)}" if s.return_type is not None else ""
    head = f"fn {s.name}({params}){ret}"
    if s.body is not None:
        f.line(f"{head} = {_expr(s.body)}")
        return
    f.line(head + " {")
    _block(f, s.block or [])
    f.line("}")


def _param(p: N.Param) -> str:
    s = p.name
    if p.type_ref is not None:
        s += f": {_type(p.type_ref)}"
    if p.default is not None:
        s += f" = {_expr(p.default)}"
    return s


def _type(t: Optional[N.TypeRef]) -> str:
    if t is None:
        return "Any"
    base = t.name + ("?" if t.optional else "")
    if t.args:
        return base + "[" + ", ".join(_type(a) for a in t.args) + "]"
    return base


def _arg_list(args: list[N.Arg]) -> str:
    parts = []
    for a in args:
        if a.dstar:
            parts.append(f"**{_expr(a.value)}")
        elif a.star:
            parts.append(f"*{_expr(a.value)}")
        elif a.name:
            parts.append(f"{a.name}={_expr(a.value)}")
        else:
            parts.append(_expr(a.value))
    return ", ".join(parts)


def _duration(seconds: float) -> str:
    if seconds % 86400 == 0:
        return f"{int(seconds // 86400)} days"
    if seconds % 3600 == 0:
        return f"{int(seconds // 3600)} hours"
    if seconds % 60 == 0:
        return f"{int(seconds // 60)} minutes"
    return f"{seconds:g} seconds"


# ---------- Expressions ----------


_PRECEDENCE = {
    "or": 1,
    "and": 2,
    "not": 3,
    "compare": 4,
    "??": 5,
    "|": 6,
    "^": 7,
    "&": 8,
    "<<": 9,
    ">>": 9,
    "+": 10,
    "-": 10,
    "*": 11,
    "/": 11,
    "//": 11,
    "%": 11,
    "**": 13,
    "unary": 12,
}


def _expr(e: Optional[N.Expr]) -> str:
    if e is None:
        return "None"
    if isinstance(e, N.Name):
        return e.name
    if isinstance(e, N.Num):
        return str(int(e.value)) if e.is_int else str(e.value)
    if isinstance(e, N.Str):
        return _format_string(e)
    if isinstance(e, N.Bool):
        return "True" if e.value else "False"
    if isinstance(e, N.NoneLit):
        return "None"
    if isinstance(e, N.List):
        return "[" + ", ".join(_expr(x) for x in e.items) + "]"
    if isinstance(e, N.Tuple):
        if len(e.items) == 0:
            return "()"
        if len(e.items) == 1:
            return f"({_expr(e.items[0])},)"
        return "(" + ", ".join(_expr(x) for x in e.items) + ")"
    if isinstance(e, N.Dict):
        parts = []
        for k, v in e.entries:
            if k is None:
                parts.append(f"**{_expr(v)}")
            else:
                parts.append(f"{_expr(k)}: {_expr(v)}")
        return "{" + ", ".join(parts) + "}"
    if isinstance(e, N.Set):
        return "{" + ", ".join(_expr(x) for x in e.items) + "}"
    if isinstance(e, N.UnaryOp):
        if e.op == "not":
            return f"not {_expr(e.operand)}"
        return f"{e.op}{_expr(e.operand)}"
    if isinstance(e, N.BinOp):
        return f"{_expr(e.left)} {e.op} {_expr(e.right)}"
    if isinstance(e, N.BoolOp):
        return f" {e.op} ".join(_expr(x) for x in e.operands)
    if isinstance(e, N.Compare):
        out = _expr(e.left)
        for op, c in zip(e.ops, e.comparators):
            out += f" {op} {_expr(c)}"
        return out
    if isinstance(e, N.Nullish):
        return " ?? ".join(_expr(x) for x in e.operands)
    if isinstance(e, N.Ternary):
        return f"{_expr(e.if_true)} if {_expr(e.cond)} else {_expr(e.if_false)}"
    if isinstance(e, N.Attr):
        return f"{_expr(e.target)}.{e.name}"
    if isinstance(e, N.SafeAttr):
        return f"{_expr(e.target)}?.{e.name}"
    if isinstance(e, N.Index):
        return f"{_expr(e.target)}[{_subscript(e.key)}]"
    if isinstance(e, N.Slice):  # rare top-level use
        return _subscript(e)
    if isinstance(e, N.Call):
        return f"{_expr(e.func)}({_arg_list(e.args)})"
    if isinstance(e, N.Lambda):
        params = ", ".join(_param(p) for p in e.params)
        if e.body is not None:
            return f"fn({params}) = {_expr(e.body)}"
        return f"fn({params}) {{ ... }}"
    if isinstance(e, N.EachExpr):
        head = f"each {e.var} in {_expr(e.iterable)}"
        if e.parallel:
            head += " in parallel"
        if e.where is not None:
            head += f" where {_expr(e.where)}"
        # one-line body if simple
        if len(e.body) == 1 and isinstance(e.body[0], N.ExprStmt):
            return f"{head} {{ {_expr(e.body[0].value)} }}"
        return f"{head} {{ ... }}"
    return f"<{type(e).__name__}>"


def _subscript(e: Optional[N.Expr]) -> str:
    if isinstance(e, N.Slice):
        a = _expr(e.start) if e.start is not None else ""
        b = _expr(e.stop) if e.stop is not None else ""
        if e.step is not None:
            return f"{a}:{b}:{_expr(e.step)}"
        return f"{a}:{b}"
    return _expr(e)


def _format_string(e: N.Str) -> str:
    if e.is_raw:
        return f'r"{e.value}"'
    # cobra4's strings are interpolating by default; escape literal `{`/`}`.
    body = e.value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{body}"'


# ---------- Patterns ----------


def _pattern(p: Optional[N.Pattern]) -> str:
    if p is None:
        return "_"
    if isinstance(p, N.PatLiteral):
        return _expr(p.value)
    if isinstance(p, N.PatName):
        return p.name
    if isinstance(p, N.PatWildcard):
        return "_"
    if isinstance(p, N.PatCall):
        return f"{p.name}(" + ", ".join(_pattern(x) for x in p.items) + ")"
    if isinstance(p, N.PatList):
        return "[" + ", ".join(_pattern(x) for x in p.items) + "]"
    if isinstance(p, N.PatOr):
        return " | ".join(_pattern(x) for x in p.alternatives)
    return "_"

"""Name resolution and lvalue validation.

M2 expands beyond M1's flat scope to:

- Track nested function / class / block scopes.
- Emit warnings for undefined names (severity ``warning`` — cobra4 stays
  dynamic-friendly; ``c4 check`` can be configured to treat them as errors).
- Detect shadowing of outer-scope names by inner declarations.

Errors are reserved for things that prevent code generation (invalid
lvalues, malformed declarations) and for options, effects and arguments that
cobra4 no longer has.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, fields
from typing import Optional

from cobra4 import ast_nodes as N
from cobra4 import removed

# ---------- Diagnostics ----------


@dataclass
class Diagnostic:
    severity: str  # "error" | "warning"
    message: str
    loc: Optional[N.Loc] = None
    code: str = ""
    help: str = ""  # what to do about it; shown on a line of its own

    def __str__(self) -> str:
        prefix = self.severity.upper()
        loc = f"{self.loc}" if self.loc else "?:?"
        code = f"[{self.code}] " if self.code else ""
        text = f"{prefix} {code}at {loc}: {self.message}"
        return f"{text}\nhelp: {self.help}" if self.help else text


@dataclass
class ResolveResult:
    diagnostics: list[Diagnostic] = field(default_factory=list)

    @property
    def errors(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.severity == "error"]

    @property
    def warnings(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.severity == "warning"]

    def ok(self) -> bool:
        return not self.errors


# ---------- Builtins ----------


_PY_BUILTINS: frozenset[str] = frozenset(
    {
        "print",
        "len",
        "range",
        "list",
        "dict",
        "set",
        "tuple",
        "str",
        "int",
        "float",
        "bool",
        "bytes",
        "type",
        "isinstance",
        "open",
        "abs",
        "min",
        "max",
        "sum",
        "sorted",
        "enumerate",
        "zip",
        "map",
        "filter",
        "any",
        "all",
        "True",
        "False",
        "None",
        "Exception",
        "ValueError",
        "TypeError",
        "KeyError",
        "IndexError",
        "RuntimeError",
        "input",
        "repr",
        "object",
        "frozenset",
        "bytearray",
        "complex",
        "id",
        "hash",
        "iter",
        "next",
        "reversed",
        "round",
        "divmod",
        "pow",
        "hex",
        "oct",
        "bin",
        "ord",
        "chr",
        "ascii",
        "callable",
        "issubclass",
        "vars",
        "dir",
        "getattr",
        "setattr",
        "hasattr",
        "delattr",
        "globals",
        "locals",
    }
)

_C4_BUILTINS: frozenset[str] = frozenset(
    {
        # smart functions / runtime
        "read",
        "save",
        "log",
        "smart",
        "every",
        "on_event",
        "parallel_for",
        "secret",
        "queue",
        "fetch",
        "http",
        "run",
        "event",
        "self",
        "cls",
        # M4 daemon
        "serve_forever",
        # Result types
        "Result",
        "Ok",
        "Err",
    }
)

_BUILTINS = _PY_BUILTINS | _C4_BUILTINS


# ---------- Scope ----------


@dataclass
class _Scope:
    parent: Optional["_Scope"] = None
    kind: str = "module"  # "module" | "function" | "class" | "block"
    names: dict[str, N.Loc | None] = field(default_factory=dict)

    def define(self, name: str, loc: Optional[N.Loc] = None) -> None:
        self.names[name] = loc

    def lookup(self, name: str) -> bool:
        if name in self.names:
            return True
        if self.parent is not None:
            return self.parent.lookup(name)
        return False

    def is_local(self, name: str) -> bool:
        return name in self.names


# ---------- Resolver ----------


class Resolver:
    def __init__(
        self,
        *,
        warn_undefined: bool = True,
        warn_shadowing: bool = True,
        extra_builtins: tuple[str, ...] = (),
    ) -> None:
        self.result = ResolveResult()
        self.module_scope = _Scope(kind="module")
        # Seed with builtins so undefined-check skips them.
        for n in _BUILTINS:
            self.module_scope.define(n)
        # Plugin-provided names (e.g. `sql_run` when `lang use sql` is on).
        for n in extra_builtins:
            self.module_scope.define(n)
        self.scope: _Scope = self.module_scope
        self.warn_undefined = warn_undefined
        self.warn_shadowing = warn_shadowing

    # ---------- API ----------

    def resolve_module(self, module: N.Module) -> ResolveResult:
        # Two-pass for top level: collect declarations, then visit.
        for s in module.body:
            self._collect_top_decls(s)
        for s in module.body:
            self._visit_stmt(s)
        self.result.diagnostics.extend(_find_removed_forms(module))
        return self.result

    # ---------- helpers ----------

    def _enter(self, kind: str) -> _Scope:
        new = _Scope(parent=self.scope, kind=kind)
        self.scope = new
        return new

    def _leave(self) -> None:
        assert self.scope.parent is not None, "cannot leave module scope"
        self.scope = self.scope.parent

    def _err(self, msg: str, loc: Optional[N.Loc], code: str = "E001") -> None:
        self.result.diagnostics.append(Diagnostic("error", msg, loc, code))

    def _warn(self, msg: str, loc: Optional[N.Loc], code: str = "W001") -> None:
        self.result.diagnostics.append(Diagnostic("warning", msg, loc, code))

    def _warn_undefined(self, name: str, loc: Optional[N.Loc]) -> None:
        """Report an undefined name, and say so when cobra4 used to define it."""
        finding = Diagnostic("warning", f"undefined name '{name}'", loc, "W003")
        if removal := removed.NAMES.get(name):
            finding.message += f": {removal.sentence}"
            finding.help = removal.help
        self.result.diagnostics.append(finding)

    def _define(self, name: str, loc: Optional[N.Loc]) -> None:
        if (
            self.warn_shadowing
            and self.scope.parent is not None
            and self.scope.parent.lookup(name)
            and name not in _BUILTINS
            and not self.scope.is_local(name)
        ):
            self._warn(f"name '{name}' shadows an outer-scope binding", loc, "W002")
        self.scope.define(name, loc)

    def _collect_top_decls(self, s: N.Stmt) -> None:
        if isinstance(s, N.FnDecl):
            self.module_scope.define(s.name, s.loc)
        elif isinstance(s, N.ClassDecl):
            self.module_scope.define(s.name, s.loc)
        elif isinstance(s, N.DataClassDecl):
            self.module_scope.define(s.name, s.loc)
        elif isinstance(s, N.DataSumDecl):
            self.module_scope.define(s.name, s.loc)
            for v in s.variants:
                self.module_scope.define(v.name, v.loc)
        elif isinstance(s, N.WorkflowDecl):
            # Each task var becomes a module-level binding after run().
            for t in s.tasks:
                self.module_scope.define(t.var, t.loc)
        elif isinstance(s, N.Use):
            self.module_scope.define(s.alias or _last_segment(s.target), s.loc)
        elif isinstance(s, N.Assign):
            for t in s.targets:
                if isinstance(t, N.Name):
                    self.module_scope.define(t.name, t.loc)

    # ---------- lvalues ----------

    def _validate_lvalue(self, target: N.Expr) -> None:
        if isinstance(target, N.Name):
            return
        if isinstance(target, (N.Attr, N.Index)):
            return
        if isinstance(target, N.Tuple):
            for it in target.items:
                self._validate_lvalue(it)
            return
        self._err("invalid assignment target", target.loc, "E002")

    def _bind_lvalue(self, target: N.Expr) -> None:
        if isinstance(target, N.Name):
            self._define(target.name, target.loc)
        elif isinstance(target, N.Tuple):
            for it in target.items:
                self._bind_lvalue(it)

    # ---------- statements ----------

    def _visit_stmts(self, body: list[N.Stmt]) -> None:
        for s in body:
            self._visit_stmt(s)

    def _visit_stmt(self, s: N.Stmt) -> None:
        if isinstance(s, N.Assign):
            for t in s.targets:
                self._validate_lvalue(t)
            self._visit_expr(s.value)
            for t in s.targets:
                self._bind_lvalue(t)
        elif isinstance(s, N.AugAssign):
            if s.target is not None:
                self._validate_lvalue(s.target)
            self._visit_expr(s.value)
        elif isinstance(s, N.ExprStmt):
            self._visit_expr(s.value)
        elif isinstance(s, N.Return):
            self._visit_expr(s.value)
        elif isinstance(s, N.Raise):
            self._visit_expr(s.value)
        elif isinstance(s, (N.Break, N.Continue, N.Pass)):
            pass
        elif isinstance(s, N.If):
            self._visit_expr(s.cond)
            self._visit_stmts(s.body)
            for cond, body in s.elifs:
                self._visit_expr(cond)
                self._visit_stmts(body)
            self._visit_stmts(s.orelse)
        elif isinstance(s, N.While):
            self._visit_expr(s.cond)
            self._visit_stmts(s.body)
        elif isinstance(s, N.For):
            self._visit_expr(s.iterable)
            self._define(s.var, s.loc)
            self._visit_stmts(s.body)
        elif isinstance(s, N.Each):
            self._visit_expr(s.iterable)
            self._define(s.var, s.loc)
            self._visit_stmts(s.body)
        elif isinstance(s, N.Every):
            self._visit_stmts(s.body)
        elif isinstance(s, N.OnEvent):
            self._visit_expr(s.source)
            self._define("event", s.loc)
            self._visit_stmts(s.body)
        elif isinstance(s, N.Match):
            self._visit_expr(s.subject)
            for c in s.cases:
                self._enter("block")
                self._bind_pattern(c.pattern)
                if c.guard is not None:
                    self._visit_expr(c.guard)
                self._visit_stmts(c.body)
                self._leave()
        elif isinstance(s, N.Try):
            self._visit_stmts(s.body)
            for c in s.catches:
                self._visit_expr(c.exc)
                if c.name:
                    self._define(c.name, c.loc)
                self._visit_stmts(c.body)
            self._visit_stmts(s.finally_body)
        elif isinstance(s, N.Serve):
            self._visit_expr(s.handler)
        elif isinstance(s, N.FnDecl):
            self._define(s.name, s.loc)
            self._enter("function")
            for p in s.params:
                self._define(p.name, p.loc)
                if p.default is not None:
                    self._visit_expr(p.default)
            if s.body is not None:
                self._visit_expr(s.body)
            if s.block is not None:
                self._visit_stmts(s.block)
            self._leave()
        elif isinstance(s, N.DataClassDecl):
            self._define(s.name, s.loc)
            for f in s.fields:
                if f.default is not None:
                    self._visit_expr(f.default)
        elif isinstance(s, N.DataSumDecl):
            self._define(s.name, s.loc)
            for v in s.variants:
                self._define(v.name, v.loc)
                for f in v.fields:
                    if f.default is not None:
                        self._visit_expr(f.default)
        elif isinstance(s, N.WorkflowDecl):
            # Walk task call expressions inside a fresh scope where each
            # earlier task var is already defined — that way a Name
            # reference to a previous task doesn't get flagged as
            # undefined.
            self._enter("workflow")
            for t in s.tasks:
                self._define(t.var, t.loc)
                if t.call is not None:
                    self._visit_expr(t.call)
            self._leave()
        elif isinstance(s, N.ClassDecl):
            self._define(s.name, s.loc)
            self._enter("class")
            self._define("self", s.loc)
            self._define("cls", s.loc)
            self._visit_stmts(s.body)
            self._leave()
        elif isinstance(s, N.Use):
            self._define(s.alias or _last_segment(s.target), s.loc)

    def _bind_pattern(self, p: Optional[N.Pattern]) -> None:
        if p is None:
            return
        if isinstance(p, N.PatName):
            self._define(p.name, p.loc)
        elif isinstance(p, N.PatCall):
            for it in p.items:
                self._bind_pattern(it)
        elif isinstance(p, N.PatList):
            for it in p.items:
                self._bind_pattern(it)
        elif isinstance(p, N.PatDict):
            for _k, v in p.entries:
                self._bind_pattern(v)
            if p.rest_name:
                self._define(p.rest_name, p.loc)
        elif isinstance(p, N.PatRest):
            self._define(p.name, p.loc)
        elif isinstance(p, N.PatOr):
            for alt in p.alternatives:
                self._bind_pattern(alt)
        elif isinstance(p, N.PatTuple):
            for it in p.items:
                self._bind_pattern(it)

    # ---------- expressions ----------

    def _visit_expr(self, e: Optional[N.Expr]) -> None:
        if e is None:
            return
        if isinstance(e, N.Name):
            if self.warn_undefined and not self.scope.lookup(e.name):
                self._warn_undefined(e.name, e.loc)
            return
        if isinstance(e, (N.Num, N.Str, N.Bool, N.NoneLit)):
            return
        if isinstance(e, N.UnaryOp):
            self._visit_expr(e.operand)
        elif isinstance(e, N.BinOp):
            self._visit_expr(e.left)
            self._visit_expr(e.right)
        elif isinstance(e, N.BoolOp):
            for op in e.operands:
                self._visit_expr(op)
        elif isinstance(e, N.Compare):
            self._visit_expr(e.left)
            for c in e.comparators:
                self._visit_expr(c)
        elif isinstance(e, N.Nullish):
            for op in e.operands:
                self._visit_expr(op)
        elif isinstance(e, N.Ternary):
            self._visit_expr(e.cond)
            self._visit_expr(e.if_true)
            self._visit_expr(e.if_false)
        elif isinstance(e, (N.Attr, N.SafeAttr)):
            self._visit_expr(e.target)
        elif isinstance(e, N.Index):
            self._visit_expr(e.target)
            self._visit_expr(e.key)
        elif isinstance(e, N.Call):
            self._visit_expr(e.func)
            for a in e.args:
                self._visit_expr(a.value)
        elif isinstance(e, (N.List, N.Tuple, N.Set)):
            for it in e.items:
                self._visit_expr(it)
        elif isinstance(e, N.Dict):
            for k, v in e.entries:
                self._visit_expr(k)
                self._visit_expr(v)
        elif isinstance(e, N.Lambda):
            self._enter("function")
            for p in e.params:
                self._define(p.name, p.loc)
            if e.body is not None:
                self._visit_expr(e.body)
            if e.block is not None:
                self._visit_stmts(e.block)
            self._leave()
        elif isinstance(e, N.EachExpr):
            self._visit_expr(e.iterable)
            self._enter("block")
            self._define(e.var, e.loc)
            self._visit_stmts(e.body)
            self._leave()


# ---------- Removed forms ----------


def _find_removed_forms(module: N.Module) -> list[Diagnostic]:
    """Return an error for each option, effect and argument that was removed.

    This is a walk of its own because the resolver does not enter every part of a
    program, such as the body of a ``sandbox`` or the options of a loop.
    """
    found: list[Diagnostic] = []

    def report(removal: Optional[removed.Removal], loc: Optional[N.Loc]) -> None:
        """Add the error for ``removal`` at ``loc``; nothing when it is ``None``."""
        if removal is not None:
            found.append(
                Diagnostic("error", removal.sentence, loc, "E003", removal.help)
            )

    # Nodes still to look at, each with the names that are not the built-in there.
    # A stack, so that a long expression cannot exhaust the interpreter's own.
    pending = [(module, _bound_names(module.body) | _extended_builtins(module))]
    while pending:
        node, own = pending.pop()
        if isinstance(node, (N.Each, N.EachExpr)):
            for option in node.parallel_args:
                report(removed.PARALLEL_OPTIONS.get(option.name), option.loc)
        elif isinstance(node, (N.FnDecl, N.Sandbox)):
            for effect in node.effects or ():
                report(removed.EFFECTS.get(effect), getattr(effect, "loc", None))
        elif isinstance(node, N.Call) and isinstance(node.func, N.Name):
            if node.func.name not in own:
                arguments = removed.ARGUMENTS.get(node.func.name, {})
                for argument in node.args:
                    report(arguments.get(argument.name), argument.loc)

        if isinstance(node, N.ClassDecl):
            # The methods of a class do not see the names of its body.
            inside = own | _bound_names(node.body)
            pending += [
                (child, own if isinstance(child, N.FnDecl) else inside)
                for child in _children(node)
            ]
            continue
        if isinstance(node, (N.FnDecl, N.Lambda)):
            own = own | {p.name for p in node.params} | _bound_names(node.block or [])
        pending += [(child, own) for child in _children(node)]

    # In the order of the text, whatever the order of the walk.
    found.sort(key=lambda d: (d.loc.line, d.loc.column) if d.loc else (0, 0))
    return found


def _children(node: N.Node) -> Iterator[N.Node]:
    """Yield the nodes directly below ``node``, also those in lists and tuples."""
    values = [getattr(node, f.name) for f in fields(node)]
    while values:
        value = values.pop()
        if isinstance(value, N.Node):
            yield value
        elif isinstance(value, (list, tuple)):
            values.extend(value)


def _bound_names(body: Iterable[N.Node]) -> set[str]:
    """Return the names that ``body`` binds in the scope it belongs to.

    Functions and classes bind their name and keep the rest to themselves.
    """
    names: set[str] = set()
    pending = list(body)
    while pending:
        node = pending.pop()
        if isinstance(node, (N.FnDecl, N.ClassDecl)):
            names.add(node.name)
            continue
        if isinstance(node, N.Lambda):
            continue
        if isinstance(node, (N.For, N.Each, N.EachExpr, N.TaskAssign)):
            names.add(node.var)
        elif isinstance(node, (N.DataClassDecl, N.DataSumDecl, N.DataVariant)):
            names.add(node.name)
        elif isinstance(node, (N.Catch, N.PatName, N.PatRest)) and node.name:
            names.add(node.name)
        elif isinstance(node, N.PatDict) and node.rest_name:
            names.add(node.rest_name)
        elif isinstance(node, N.Use):
            names.add(node.alias or _last_segment(node.target))
        elif isinstance(node, N.Assign):
            targets: list[Optional[N.Expr]] = list(node.targets)
            while targets:
                target = targets.pop()
                if isinstance(target, N.Name):
                    names.add(target.name)
                elif isinstance(target, N.Tuple):
                    targets.extend(target.items)
        pending.extend(_children(node))
    return names


def _extended_builtins(module: N.Module) -> set[str]:
    """Return the built-ins to which the program adds handlers of its own.

    A handler registered with ``@run.register(...)`` or ``run.register(...)``
    decides which arguments it takes, so a call that reaches it can be correct.
    """
    names: set[str] = set()
    pending: list[N.Node] = [module]
    while pending:
        node = pending.pop()
        if isinstance(node, N.Decorator):
            owner, _dot, method = node.name.rpartition(".")
            if method == "register":
                names.add(owner)
        elif isinstance(node, N.Attr) and node.name == "register":
            if isinstance(node.target, N.Name):
                names.add(node.target.name)
        pending.extend(_children(node))
    return names


# ---------- Public API ----------


def resolve(
    module: N.Module,
    *,
    warn_undefined: bool = True,
    warn_shadowing: bool = True,
    extra_builtins: tuple[str, ...] = (),
) -> ResolveResult:
    return Resolver(
        warn_undefined=warn_undefined,
        warn_shadowing=warn_shadowing,
        extra_builtins=extra_builtins,
    ).resolve_module(module)


def _last_segment(dotted: str) -> str:
    return dotted.rsplit(".", 1)[-1]

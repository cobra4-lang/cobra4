"""cobra4 CLI — ``c4`` and ``cobra4`` commands."""

from __future__ import annotations

import argparse
import codecs
import importlib.util
import json
import platform
import runpy
import shutil
import sys
import tempfile
import textwrap
import traceback
import weakref
from pathlib import Path
from typing import Any, Optional

from cobra4 import __version__
from cobra4.parser import parse, ParseError
from cobra4.removed import COMMANDS as REMOVED_COMMANDS
from cobra4.resolver import resolve
from cobra4.typecheck import check as typecheck
from cobra4.dispatch_analysis import analyze as dispatch_analyze
from cobra4.lowering import lower
from cobra4.codegen import generate
from cobra4.plugins import preprocess


def _compile_file(path: Path) -> tuple[str, "object"]:
    src = path.read_text(encoding="utf-8")
    try:
        pre = preprocess(src, str(path))
        module = parse(pre.source, source_path=str(path))
    except ParseError as e:
        sys.stderr.write(str(e) + "\n")
        sys.exit(2)
    # Only fail on errors; warnings flow to stderr but don't block run/build.
    rr = resolve(module)
    for d in rr.errors:
        sys.stderr.write(f"{d}\n")
    if not rr.ok():
        sys.exit(2)
    module = lower(module)
    result = generate(module, cobra4_path=str(path))
    code = result.code
    # Inject plugin runtime imports if any plugin needs them.
    if pre.plugins:
        plugin_imports = "\n".join(
            f"from {p.runtime_module} import *  # noqa: F401,F403  (plugin: {p.name})"
            for p in pre.plugins
            if p.runtime_module
        )
        if plugin_imports:
            code = code.replace(
                "# DO NOT EDIT",
                plugin_imports + "\n# DO NOT EDIT",
                1,
            )
    return code, result.source_map


# What `_escape_unencodable_output` changed: for each stream, the error handler it
# had and the one it got. A stream is known by identity and forgotten when it is
# gone, so an entry never speaks for a stream that took its place.
_REPLACED_HANDLERS: weakref.WeakKeyDictionary[Any, tuple[str, str]] = (
    weakref.WeakKeyDictionary()
)


def _can_write_program(stream, text: str) -> bool:
    """Tell whether ``stream`` could write ``text`` without the help of cobra4.

    For messages, a character that the encoding lacks is written as an escape
    (see ``_escape_unencodable_output``). In the text of a program an escape
    would change comments, raw strings and names in silence, so a command that
    prints a program asks here first and prints nothing if the answer is no.

    The answer is no only where the error handler that cobra4 replaced would have
    raised. A stream that cobra4 left alone, because its encoding has every
    character, the user chose its handler, or it is an unusual object, counts as
    able.
    """
    try:
        replaced = _REPLACED_HANDLERS.get(stream)
        # A different handler by now is a later choice of the program or user.
        if replaced is None or stream.errors != replaced[1]:
            return True
        text.encode(stream.encoding, replaced[0])
    except UnicodeEncodeError:
        return False
    except Exception:  # noqa: BLE001 - the stream cannot be judged
        return True
    return True


def _print_program(text: str, command: str, path: Path, remedy: str) -> int:
    """Print ``text``, the program ``command`` made from ``path``.

    Returns the exit status: 0, or 1 when the output cannot write the program
    (see ``_can_write_program``). Then nothing is printed but an error, which
    names ``remedy``, the way of this command to write a file.
    """
    if not _can_write_program(sys.stdout, text):
        sys.stderr.write(
            f"c4 {command}: cannot print the program of {path}: the output, encoded "
            f"as {sys.stdout.encoding}, cannot write one of its characters. Write to "
            f"a file with {remedy}, or set PYTHONUTF8=1 or PYTHONIOENCODING=utf-8.\n"
        )
        return 1
    sys.stdout.write(text)
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    path = Path(args.file)
    code, _smap = _compile_file(path)
    if args.output and args.output != "-":
        Path(args.output).write_text(code, encoding="utf-8")
    else:
        return _print_program(code, "build", path, "-o FILE")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    path = Path(args.file)
    code, smap = _compile_file(path)
    program_args = list(getattr(args, "program_args", []) or [])
    # Write generated module to a temp file so tracebacks can point to a
    # real location; we still rewrite frames via source_map for clarity.
    with tempfile.NamedTemporaryFile(
        suffix=".py",
        prefix=f"{path.stem}__c4_",
        mode="w",
        encoding="utf-8",
        delete=False,
    ) as tmp:
        tmp.write(code)
        tmp_path = tmp.name
    try:
        # Make sure the project package is importable (for `from cobra4.runtime import ...`).
        proj_root = Path(__file__).resolve().parent.parent
        if str(proj_root) not in sys.path:
            sys.path.insert(0, str(proj_root))
        old_argv = sys.argv[:]
        sys.argv = [str(path), *program_args]
        ns = {
            "__name__": "__main__",
            "__file__": tmp_path,
            "__package__": None,
            "__cached__": None,
        }
        exec(compile(Path(tmp_path).read_text(encoding="utf-8"), tmp_path, "exec"), ns)
    except SystemExit:
        raise
    except BaseException:
        _print_traceback_with_source_map(tmp_path, smap, str(path))
        return 1
    finally:
        if "old_argv" in locals():
            sys.argv = old_argv
        try:
            Path(tmp_path).unlink()
        except OSError:
            pass
    return 0


def _print_traceback_with_source_map(py_path: str, smap, c4_path: str) -> None:
    """Rewrite Python tracebacks to point at the original cobra4 source.

    Three improvements over plain ``traceback.format_exc()``:
    1. Frames inside the temp .py get their file/line replaced with the
       corresponding ``.c4:line:col`` and the *cobra4* source code line
       (not the transpiled Python).
    2. Frames inside cobra4's own machinery (cli.py, runpy, this
       function) are dropped — they're never the user's bug. Set
       ``COBRA4_TRACE_VERBOSE=1`` to keep them.
    3. The ``(transpiled from ...)`` annotation is suppressed by
       default; only shown in verbose mode for debugging the compiler.
    """
    import os as _os

    verbose = _os.environ.get("COBRA4_TRACE_VERBOSE") == "1"

    # Read the cobra4 source once so we can show the actual c4 line text.
    try:
        c4_lines = Path(c4_path).read_text(encoding="utf-8").splitlines()
    except OSError:
        c4_lines = []

    # `format_exc` produces our paragraph; we walk it line-by-line and
    # rewrite. Each frame is two lines: a `File "..."` header and a
    # source-text line.
    raw = traceback.format_exc().splitlines()
    out: list[str] = []
    i = 0

    # The headers of internal frames start like this. The path of this file is
    # taken as Python itself writes it in a traceback, so that it matches on
    # every system and no file of the user's program is taken for it.
    this_file = _print_traceback_with_source_map.__code__.co_filename
    internal_headers = (f'  File "{this_file}", ', '  File "<frozen runpy>", ')

    def _is_internal_frame_header(ln: str) -> bool:
        return ln.startswith(internal_headers)

    def _is_frame_header(ln: str) -> bool:
        return ln.startswith("  File ")

    while i < len(raw):
        ln = raw[i]

        # If we hit an internal frame header, skip it AND all of its
        # body lines (source line + optional caret markers) until the
        # next frame header (or the final exception line).
        if not verbose and _is_internal_frame_header(ln):
            i += 1
            while (
                i < len(raw) and not _is_frame_header(raw[i]) and raw[i].startswith(" ")
            ):
                i += 1
            continue

        # Rewrite a user frame that points into our temp .py file.
        if py_path in ln and ", line " in ln:
            try:
                left, rest = ln.split(", line ", 1)
                num_str, *tail = rest.split(",", 1)
                py_line = int(num_str)
                c4_line, c4_col = smap.lookup_position(py_line, 0)
                if c4_line:
                    pos = f"{c4_line}" if c4_col == 0 else f"{c4_line}:{c4_col}"
                    suffix = (
                        f" (transpiled from {Path(py_path).name}:{py_line})"
                        if verbose
                        else ""
                    )
                    new_ln = f'  File "{c4_path}", line {pos}'
                    if tail:
                        new_ln += "," + tail[0]
                    new_ln += suffix
                    out.append(new_ln)
                    # Replace this frame's body (source line + optional
                    # caret markers) with the actual cobra4 source.
                    if 0 < c4_line <= len(c4_lines):
                        out.append("    " + c4_lines[c4_line - 1].strip())
                    i += 1
                    while (
                        i < len(raw)
                        and not _is_frame_header(raw[i])
                        and raw[i].startswith(" ")
                    ):
                        i += 1
                    continue
            except Exception:
                pass

        out.append(ln)
        i += 1

    sys.stderr.write("\n".join(out) + "\n")


def cmd_fmt(args: argparse.Namespace) -> int:
    """Canonical formatter: parse → re-emit from AST.

    Plugin-aware: ``lang use NAME`` directives and plugin-specific
    constructs (``sql { ... }``) are preserved verbatim — the formatter
    only reformats the surrounding cobra4 code.

    Idempotent: running ``c4 fmt`` twice produces the same output.

    Returns 1, without output, when the result would not be the same
    program, would lose a comment, or cannot be written in the encoding of
    the output, and 2 when the file does not parse.
    """
    from cobra4.tools.fmt import FormatRefused, format_source_safely

    path = Path(args.file)
    src = path.read_text(encoding="utf-8")

    try:
        formatted = format_source_safely(src, source_path=str(path))
    except (ParseError, ValueError) as e:
        sys.stderr.write(str(e) + "\n")
        return 2
    except FormatRefused as e:
        sys.stderr.write(
            f"c4 fmt: refusing to format {path}: {e}. The file was not changed.\n"
        )
        return 1

    if args.write:
        path.write_text(formatted, encoding="utf-8")
    else:
        return _print_program(formatted, "fmt", path, "-w")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    path = Path(args.file)
    src = path.read_text(encoding="utf-8")
    try:
        pre = preprocess(src, str(path))
        module = parse(pre.source, source_path=str(path))
    except ParseError as e:
        sys.stderr.write(str(e) + "\n")
        return 2

    rr = resolve(module, extra_builtins=pre.extra_builtins)
    type_diags = typecheck(module)
    disp_diags = dispatch_analyze(module)

    all_diags = list(rr.diagnostics) + type_diags + disp_diags
    errors = [d for d in all_diags if d.severity == "error"]
    warnings = [d for d in all_diags if d.severity == "warning"]

    for d in all_diags:
        sys.stderr.write(f"{d}\n")

    if errors:
        sys.stderr.write(
            f"{path}: {len(errors)} error(s), {len(warnings)} warning(s)\n"
        )
        return 2
    if warnings and args.strict:
        sys.stderr.write(f"{path}: {len(warnings)} warning(s) (strict mode)\n")
        return 2
    sys.stdout.write(f"{path}: OK ({len(warnings)} warning(s))\n")
    return 0


def cmd_repl(args: argparse.Namespace) -> int:  # noqa: ARG001
    """Multi-line REPL with auto-continuation on unbalanced braces."""
    from cobra4.tools.repl import run_repl

    return run_repl()


def cmd_idle(args: argparse.Namespace) -> int:
    """Run the browser-based Cobra4 Studio."""
    from cobra4.idle import serve as serve_idle

    return serve_idle(
        host=args.host,
        port=args.port,
        open_browser=not args.no_browser,
        verbose=args.verbose,
        allow_remote=args.allow_remote,
    )


def cmd_serve(args: argparse.Namespace) -> int:
    """Run a .c4 file as a long-lived daemon.

    The module is imported once (registering ``every`` / ``on event`` /
    ``serve`` callbacks); then the runtime takes over the loop.
    """
    from cobra4.runtime.schedule import serve_forever
    from cobra4.runtime.core import reset_registries

    reset_registries()  # fresh per invocation
    path = Path(args.file)
    code, smap = _compile_file(path)
    with tempfile.NamedTemporaryFile(
        suffix=".py",
        prefix=f"{path.stem}__c4serve_",
        mode="w",
        encoding="utf-8",
        delete=False,
    ) as tmp:
        tmp.write(code)
        tmp_path = tmp.name
    try:
        proj_root = Path(__file__).resolve().parent.parent
        if str(proj_root) not in sys.path:
            sys.path.insert(0, str(proj_root))
        runpy.run_path(tmp_path, run_name="__main__")
        serve_forever(timeout=args.timeout)
    except SystemExit:
        raise
    except BaseException:
        _print_traceback_with_source_map(tmp_path, smap, str(path))
        return 1
    finally:
        try:
            Path(tmp_path).unlink()
        except OSError:
            pass
    return 0


def cmd_doc(args: argparse.Namespace) -> int:
    """Extract docstrings + signatures from a .c4 file → markdown or HTML."""
    path = Path(args.file)
    src = path.read_text(encoding="utf-8")
    try:
        pre = preprocess(src, str(path))
        module = parse(pre.source, source_path=str(path))
    except ParseError as e:
        sys.stderr.write(str(e) + "\n")
        return 2

    if args.html:
        out_path = Path(args.output) if args.output else path.with_suffix(".html")
        cmd_doc_html(module, out_path)
        sys.stdout.write(f"wrote {out_path}\n")
        return 0

    from cobra4 import ast_nodes as N

    out = [f"# {path.stem}\n"]
    for s in module.body:
        if isinstance(s, N.FnDecl):
            params = ", ".join(_param_doc(p) for p in s.params)
            ret = f" -> {_type_doc(s.return_type)}" if s.return_type else ""
            out.append(f"## `fn {s.name}({params}){ret}`\n")
            doc = _extract_docstring(s.block)
            if doc:
                out.append(doc + "\n")
        elif isinstance(s, N.ClassDecl):
            sup = (
                "(" + ", ".join(_type_doc(t) for t in s.supers) + ")"
                if s.supers
                else ""
            )
            out.append(f"## `class {s.name}{sup}`\n")
            doc = _extract_docstring(s.body)
            if doc:
                out.append(doc + "\n")
            for inner in s.body:
                if isinstance(inner, N.FnDecl):
                    params = ", ".join(_param_doc(p) for p in inner.params)
                    out.append(f"### `{inner.name}({params})`\n")
                    idoc = _extract_docstring(inner.block)
                    if idoc:
                        out.append(idoc + "\n")
    text = "\n".join(out)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


def _param_doc(p) -> str:
    s = p.name
    if p.type_ref is not None:
        s += f": {_type_doc(p.type_ref)}"
    if p.default is not None:
        from cobra4.tools.fmt import _expr as _fmt_expr

        s += f" = {_fmt_expr(p.default)}"
    return s


def _type_doc(t) -> str:
    if t is None:
        return "Any"
    base = t.name + ("?" if t.optional else "")
    if t.args:
        return base + "[" + ", ".join(_type_doc(a) for a in t.args) + "]"
    return base


def _extract_docstring(body):
    """If the first statement is a string literal, return it as the doc."""
    from cobra4 import ast_nodes as N

    if not body:
        return None
    s = body[0]
    if isinstance(s, N.ExprStmt) and isinstance(s.value, N.Str):
        return s.value.value.strip()
    return None


def cmd_init(args: argparse.Namespace) -> int:
    """Scaffold a new project from a template."""
    from cobra4 import templates as _templates

    if args.list_templates:
        print("Available templates:")
        for name, fn in sorted(_templates.TEMPLATES.items()):
            doc = (fn.__doc__ or "").strip().split("\n")[0]
            print(f"  {name:<14}  {doc}")
        return 0

    if not args.name:
        print(
            "error: missing project name. Usage: c4 init NAME [--template TYPE]",
            file=sys.stderr,
        )
        return 1

    target = Path(args.name)
    if target.exists() and not args.force:
        print(
            f"error: {target}/ already exists. Use --force to overwrite.",
            file=sys.stderr,
        )
        return 1

    try:
        files = _templates.render(args.template, target.name)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    for rel, content in files.items():
        out = target / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        # cobra4 reads its sources as UTF-8 on every system, so they are written so.
        out.write_text(content, encoding="utf-8")

    print(f"created {len(files)} files in {target}/")
    print()
    print("Next steps:")
    print(f"  cd {target}")
    if args.template == "etl-pipeline":
        print(f"  c4 run src/main.c4")
    elif args.template in ("http-service", "daemon"):
        print(f"  c4 run src/main.c4   # one-shot smoke test")
        print(f"  c4 serve src/main.c4 # boot the daemon")
    return 0


def cmd_test(args: argparse.Namespace) -> int:
    """Discover + run cobra4 tests.

    Looks under each ``paths`` arg for ``test_*.c4``; defaults to
    ``tests`` and ``test``. Each top-level ``test_*`` function in those
    files is run as an isolated test case.
    """
    from cobra4.test_runner import run as run_tests

    summary = run_tests(args.paths, verbose=args.verbose, junit_xml=args.junit_xml)
    return 0 if summary.failed == 0 else 1


def cmd_run_watch(args: argparse.Namespace) -> int:
    """Run a .c4 file, then re-run on every change to it (or its imports)."""
    import time as _time

    path = Path(args.file).resolve()
    sources = [path]
    if args.watch_dir:
        for d in args.watch_dir:
            for p in Path(d).rglob("*.c4"):
                sources.append(p.resolve())

    last_mtimes: dict[Path, float] = {}

    def _mtimes() -> dict[Path, float]:
        out: dict[Path, float] = {}
        for s in sources:
            if s.exists():
                out[s] = s.stat().st_mtime
        return out

    sys.stdout.write(f"watching {len(sources)} file(s) — Ctrl-C to stop\n")
    last_mtimes = _mtimes()

    # First run
    cmd_run(argparse.Namespace(file=str(path)))

    try:
        while True:
            _time.sleep(0.5)
            cur = _mtimes()
            if cur != last_mtimes:
                sys.stdout.write("\n--- change detected, re-running ---\n")
                last_mtimes = cur
                # reset registries between runs for isolation
                from cobra4.runtime.core import reset_registries

                reset_registries()
                try:
                    cmd_run(argparse.Namespace(file=str(path)))
                except SystemExit:
                    pass
    except KeyboardInterrupt:
        sys.stdout.write("\nstopped\n")
        return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    """Report local cobra4 installation and project health."""

    checks: list[dict[str, str]] = []

    def add(status: str, name: str, detail: str) -> None:
        checks.append({"status": status, "name": name, "detail": detail})

    py_ok = sys.version_info >= (3, 11)
    add(
        "ok" if py_ok else "fail",
        "python",
        f"{platform.python_version()} at {sys.executable}",
    )
    add("ok", "cobra4", f"{__version__} from {Path(__file__).resolve().parent}")

    c4_path = shutil.which("c4")
    cobra4_path = shutil.which("cobra4")
    invoked = Path(sys.argv[0])
    invoked_cli = invoked.name in {"c4", "cobra4", "c4.exe", "cobra4.exe"}
    if c4_path or cobra4_path or invoked_cli:
        entries = []
        if invoked_cli:
            entries.append(f"invoked={sys.argv[0]}")
        if c4_path:
            entries.append(f"c4={c4_path}")
        if cobra4_path:
            entries.append(f"cobra4={cobra4_path}")
        found = ", ".join(entries)
        add("ok", "cli", found)
    else:
        add("warn", "cli", "`c4` is not on PATH; `python -m cobra4.cli` still works")

    try:
        module = parse("x = 1\n", source_path="<doctor>")
        rr = resolve(module)
        if rr.ok():
            generate(lower(module), cobra4_path="<doctor>")
            add("ok", "compiler", "parse, resolve, lower, and codegen passed")
        else:
            add("fail", "compiler", "; ".join(str(d) for d in rr.errors))
    except Exception as exc:
        add("fail", "compiler", f"{type(exc).__name__}: {exc}")

    try:
        import cobra4.stdlib as stdlib

        mods = stdlib.list_modules()
        detail = f"{len(mods)} module(s): " + ", ".join(sorted(mods)[:8])
        if len(mods) > 8:
            detail += ", ..."
        add("ok" if mods else "warn", "stdlib", detail if mods else "no modules found")
    except Exception as exc:
        add("fail", "stdlib", f"{type(exc).__name__}: {exc}")

    project_file = _find_upward(Path.cwd(), "cobra4.toml")
    if project_file:
        add("ok", "project", f"found {project_file}")
        _doctor_project_config(project_file, add)
    else:
        add("warn", "project", f"no cobra4.toml found from {Path.cwd()}")

    _doctor_optional_extras(add)

    failed = any(c["status"] == "fail" for c in checks)
    result = {"ok": not failed, "checks": checks}
    if args.json:
        sys.stdout.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    else:
        sys.stdout.write("cobra4 doctor\n")
        for check in checks:
            sys.stdout.write(
                f"[{check['status']}] {check['name']}: {check['detail']}\n"
            )
    return 1 if failed else 0


def _find_upward(start: Path, filename: str) -> Path | None:
    cur = start.resolve()
    for candidate_dir in (cur, *cur.parents):
        candidate = candidate_dir / filename
        if candidate.exists():
            return candidate
    return None


def _doctor_project_config(project_file: Path, add) -> None:
    """Report whether ``cobra4.toml`` can be read, and what in it has no effect.

    cobra4 knows the tables ``[project]`` and ``[secrets]``. Anything else is
    ignored, so it is named: the user may expect it to do something.
    """
    import tomllib

    try:
        with project_file.open("rb") as f:
            config = tomllib.load(f)
    except Exception as exc:
        add("fail", "cobra4.toml", f"{type(exc).__name__}: {exc}")
        return

    add("ok", "cobra4.toml", "valid TOML")
    # A value outside every table is shown as it is written, without brackets.
    ignored = [
        f"[{name}]" if isinstance(value, (dict, list)) else name
        for name, value in config.items()
        if name not in ("project", "secrets")
    ]
    if ignored:
        add(
            "warn",
            "cobra4.toml",
            f"ignored: {', '.join(ignored)}; only [project] and [secrets] have a meaning",
        )


def _doctor_optional_extras(add) -> None:
    """Report which run-time extras of ``pyproject.toml`` are installed."""
    # The name of each extra and the modules its packages provide.
    extras = {
        "yaml": ["yaml"],
        "sql": ["sqlalchemy"],
    }
    installed = []
    missing = []
    for extra, modules in extras.items():
        if all(_module_available(module) for module in modules):
            installed.append(extra)
        else:
            missing.append(extra)
    detail = "installed: " + (", ".join(installed) if installed else "none")
    if missing:
        detail += "; optional groups not installed: " + ", ".join(missing)
    add("info", "optional extras", detail)


def _module_available(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except ModuleNotFoundError:
        return False


def cmd_doc_html(module, output_path: Path) -> None:
    """Render module → standalone HTML doc."""
    from cobra4 import ast_nodes as N

    parts = [
        "<!DOCTYPE html><html><head><meta charset='utf-8'>",
        "<style>",
        "body{font-family:system-ui;max-width:48rem;margin:2rem auto;padding:0 1rem;line-height:1.5;color:#222}",
        "h1{border-bottom:2px solid #0aa;padding-bottom:.5rem}",
        "h2{margin-top:2rem;color:#0aa}",
        "h3{color:#666;font-size:1.05rem}",
        "code{background:#f4f4f4;padding:.1rem .3rem;border-radius:3px;font-size:.9em}",
        "pre{background:#f4f4f4;padding:.8rem;border-radius:5px;overflow-x:auto}",
        ".doc{margin:.5rem 0 1.5rem;color:#444}",
        "</style></head><body>",
    ]
    for s in module.body:
        if isinstance(s, N.FnDecl):
            params = ", ".join(_param_doc(p) for p in s.params)
            ret = f" -&gt; {_type_doc(s.return_type)}" if s.return_type else ""
            parts.append(f"<h2><code>fn {s.name}({params}){ret}</code></h2>")
            doc = _extract_docstring(s.block)
            if doc:
                parts.append(f"<p class='doc'>{_html_escape(doc)}</p>")
        elif isinstance(s, N.ClassDecl):
            sup = (
                "(" + ", ".join(_type_doc(t) for t in s.supers) + ")"
                if s.supers
                else ""
            )
            parts.append(f"<h2><code>class {s.name}{sup}</code></h2>")
            doc = _extract_docstring(s.body)
            if doc:
                parts.append(f"<p class='doc'>{_html_escape(doc)}</p>")
            for inner in s.body:
                if isinstance(inner, N.FnDecl):
                    params = ", ".join(_param_doc(p) for p in inner.params)
                    parts.append(f"<h3><code>{inner.name}({params})</code></h3>")
                    idoc = _extract_docstring(inner.block)
                    if idoc:
                        parts.append(f"<p class='doc'>{_html_escape(idoc)}</p>")
    parts.append("</body></html>")
    output_path.write_text("\n".join(parts), encoding="utf-8")


def _html_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def cmd_unimplemented(name: str):
    def _inner(_args: argparse.Namespace) -> int:
        sys.stderr.write(
            f"`c4 {name}` is not implemented yet (planned for a later milestone).\n"
        )
        return 64

    return _inner


# The name under which `_keep_bytes_or_escape` is registered as an error handler.
_KEEP_BYTES_OR_ESCAPE = "cobra4-keep-bytes-or-escape"


def _keep_bytes_or_escape(error: UnicodeError) -> tuple[str | bytes, int]:
    """Error handler for output: write back undecoded bytes, escape the rest.

    When ``surrogateescape`` reads a byte that the encoding does not define, it
    turns it into a character from U+DC80 to U+DCFF. This handler writes such a
    character as that same byte, as ``surrogateescape`` does, and any other
    character as ``backslashreplace`` does, where ``surrogateescape`` raises.

    Returns the replacement and the position where encoding goes on. Any error
    but a ``UnicodeEncodeError`` is raised again.
    """
    if not isinstance(error, UnicodeEncodeError):
        raise error

    def is_byte(position: int) -> bool:
        """Tell whether the character at ``position`` stands for a byte."""
        return "\udc80" <= error.object[position] <= "\udcff"

    # The failing range can mix both kinds. Handle the leading characters of one
    # kind; the encoder calls again for what follows. The kinds need different
    # results: bytes go out as they are, while the text of an escape must still
    # be encoded, which matters where ASCII letters are not ASCII bytes.
    undecoded = is_byte(error.start)
    end = error.start + 1
    while end < error.end and is_byte(end) == undecoded:
        end += 1
    if undecoded:
        run = error.object[error.start : end]
        return bytes(ord(char) - 0xDC00 for char in run), end
    return codecs.backslashreplace_errors(
        UnicodeEncodeError(error.encoding, error.object, error.start, end, error.reason)
    )


codecs.register_error(_KEEP_BYTES_OR_ESCAPE, _keep_bytes_or_escape)


def _escape_unencodable_output() -> None:
    """Make standard output and error escape what their encoding cannot write.

    On Windows, output that goes to a file or a pipe is encoded with the system
    code page. A character outside that code page would raise
    ``UnicodeEncodeError`` and end the command; with this it is written as an
    escape such as ``\\u2192``. Text that could be written before is written as
    before: the encoding, the line ends and the buffering stay the same, and a
    byte that ``surrogateescape`` let through undecoded when it was read still
    comes out as the same byte.

    This changes the two standard streams of the whole process, so it also
    covers what a program started by ``c4 run`` prints. A stream that can write
    every character, or whose error handler cannot fail (``replace``, for
    example), is left alone, and so is one that cannot be judged or changed.
    The function never raises, and calling it again changes nothing.

    A program that caught ``UnicodeEncodeError`` from ``print``, to fall back to
    other text, no longer gets that error under ``c4``: the escape is printed. A
    program that wants the error back sets the handler of its own stream before
    it prints, with ``sys.stdout.reconfigure(errors="strict")``.

    Not covered: a file made by ``c4 build`` and started with plain ``python``.
    There the output is set up by Python alone.
    """
    for stream in (sys.stdout, sys.stderr):
        # The streams can be None, closed, or objects of another program with
        # any behaviour. An error here must never be the end of the command, so
        # whatever goes wrong means that the stream stays as it is.
        try:
            # The encodings that can write any character are the UTF ones.
            if codecs.lookup(stream.encoding).name.startswith("utf-"):
                continue
            # These two handlers raise for a missing character. The second, the
            # default of Python for a pipe on Windows, can also write a byte that
            # was read undecoded, so its replacement must do that too.
            before = stream.errors
            if before == "strict":
                after = "backslashreplace"
            elif before == "surrogateescape":
                after = _KEEP_BYTES_OR_ESCAPE
            else:
                continue
            # Program text must not get the escapes, and its check reads this
            # record. The record comes first, so that a stream that cannot be
            # recorded keeps its handler, and goes if the change fails.
            _REPLACED_HANDLERS[stream] = (before, after)
            try:
                stream.reconfigure(errors=after)
            except Exception:
                del _REPLACED_HANDLERS[stream]
                raise
        except Exception:  # noqa: BLE001 - see above
            continue


def main(argv: Optional[list[str]] = None) -> int:
    # Before anything can print, the messages of argparse included.
    _escape_unencodable_output()
    argv = list(sys.argv[1:] if argv is None else argv)
    # Before the arguments are read: a removed command has none that could be wrong.
    if argv and argv[0] in REMOVED_COMMANDS:
        sys.stderr.write(f"c4: {REMOVED_COMMANDS[argv[0]]}\n")
        return 2
    run_program_args: list[str] = []
    if argv and argv[0] == "run" and "--" in argv:
        sep = argv.index("--")
        run_program_args = argv[sep + 1 :]
        argv = argv[:sep]

    p = argparse.ArgumentParser(prog="c4", description="cobra4 CLI")
    p.add_argument("--version", action="version", version=f"cobra4 {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="Transpile and execute a .c4 file")
    p_run.add_argument("file")
    p_run.add_argument("--watch", action="store_true", help="Re-run on file changes")
    p_run.add_argument("--watch-dir", action="append", help="Additional dir to watch")
    p_run.set_defaults(handler=lambda a: cmd_run_watch(a) if a.watch else cmd_run(a))

    p_test = sub.add_parser("test", help="Run cobra4 tests (test_*.c4)")
    p_test.add_argument("paths", nargs="*", default=["tests", "test"])
    p_test.add_argument("-v", "--verbose", action="store_true")
    p_test.add_argument("--junit-xml", help="Write JUnit XML report to PATH")
    p_test.set_defaults(handler=cmd_test)

    p_build = sub.add_parser("build", help="Transpile to Python without running")
    p_build.add_argument("file")
    p_build.add_argument(
        "-o", "--output", default="-", help="Output path or '-' for stdout"
    )
    p_build.set_defaults(handler=cmd_build)

    p_fmt = sub.add_parser("fmt", help="Format / validate a .c4 file")
    p_fmt.add_argument("file")
    p_fmt.add_argument("-w", "--write", action="store_true", help="Write back in place")
    p_fmt.set_defaults(handler=cmd_fmt)

    p_check = sub.add_parser("check", help="Lint / validate a .c4 file (no execution)")
    p_check.add_argument("file")
    p_check.add_argument(
        "--strict", action="store_true", help="Treat warnings as errors"
    )
    p_check.set_defaults(handler=cmd_check)

    p_repl = sub.add_parser("repl", help="Interactive REPL")
    p_repl.set_defaults(handler=cmd_repl)

    p_doctor = sub.add_parser(
        "doctor", help="Check the local cobra4 install and project health"
    )
    p_doctor.add_argument(
        "--json", action="store_true", help="Emit machine-readable JSON"
    )
    p_doctor.set_defaults(handler=cmd_doctor)

    p_studio = sub.add_parser("studio", help="Open Cobra4 Studio")
    p_studio.add_argument("--host", default="127.0.0.1")
    p_studio.add_argument("--port", type=int, default=0)
    p_studio.add_argument("--no-browser", action="store_true")
    p_studio.add_argument("--verbose", action="store_true")
    p_studio.add_argument(
        "--allow-remote",
        action="store_true",
        help="Allow a --host that other machines can reach",
    )
    p_studio.set_defaults(handler=cmd_idle)

    p_lsp = sub.add_parser("lsp", help="Run the cobra4 language server on stdio")
    p_lsp.set_defaults(
        handler=lambda _a: __import__("cobra4.tools.lsp", fromlist=["run"]).run()
    )

    p_serve = sub.add_parser(
        "serve", help="Run .c4 file as a daemon (every/on event/serve)"
    )
    p_serve.add_argument("file")
    p_serve.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="Stop after N seconds (used for tests; default = run until Ctrl-C)",
    )
    p_serve.set_defaults(handler=cmd_serve)

    p_init = sub.add_parser(
        "init", help="Scaffold a new cobra4 project from a template"
    )
    p_init.add_argument(
        "name", nargs="?", help="Project directory name (must not exist)"
    )
    p_init.add_argument(
        "--template",
        "-t",
        default="http-service",
        help="Template: http-service | etl-pipeline | daemon (default: http-service)",
    )
    p_init.add_argument(
        "--list",
        action="store_true",
        dest="list_templates",
        help="List available templates and exit",
    )
    p_init.add_argument(
        "--force", action="store_true", help="Allow writing into an existing directory"
    )
    p_init.set_defaults(handler=cmd_init)

    p_doc = sub.add_parser("doc", help="Extract docstrings + signatures to markdown")
    p_doc.add_argument("file")
    p_doc.add_argument("-o", "--output", help="Output file (default: stdout)")
    p_doc.add_argument(
        "--html", action="store_true", help="Output a standalone HTML page"
    )
    p_doc.set_defaults(handler=cmd_doc)

    args = p.parse_args(argv)
    if getattr(args, "cmd", None) == "run":
        args.program_args = run_program_args
    return args.handler(args)


if __name__ == "__main__":
    raise SystemExit(main())

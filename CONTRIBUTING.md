# Contributing to cobra4

Thanks for considering a contribution. cobra4 is alpha — every bug
report, doc fix, and small PR is genuinely welcome.

## Quick map

```
cobra4/                # the package
  cli.py               # CLI entry point (run, build, fmt, check, repl, lsp, serve, test, …)
  grammar.lark         # LALR(1) grammar
  parser.py            # Tree → AST transformer (+ parse_collect_errors recovery)
  ast_nodes.py         # AST dataclasses
  resolver.py          # Scope check + lvalue validation
  typecheck.py         # Gradual type checker (advisory) + flow narrowing
  dispatch_analysis.py # Smart-dispatch overlap detector
  lowering.py          # Surface AST → core AST
  codegen.py           # Core AST → Python source
  source_map.py        # line:col mapping
  import_hook.py       # `.c4` import + mtime-keyed bytecode cache
  runtime/             # smart, io, concurrency, process, secrets, schedule, workflow, effects, observe
  stdlib/              # cobra4-written stdlib (.c4 files)
  plugins/             # SQL blocks (`lang use sql`)
  tools/               # repl, fmt, lsp
docs/                  # mkdocs source — published to cobra4-lang.github.io
examples/              # 9 end-to-end programs runnable with `c4 run`
tests/                 # pytest — must stay green
editor/vscode/cobra4/  # VS Code extension (TextMate + LSP client)
AI_HELPER.md           # spec for AI assistants writing cobra4 — keep accurate
```

## Setup

```bash
git clone https://github.com/cobra4-lang/cobra4.git
cd cobra4
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,yaml,sql]"
pytest -q                       # must be green
```

For the docs site:

```bash
pip install mkdocs-material
mkdocs serve   # http://127.0.0.1:8000
```

For the VS Code extension:

```bash
cd editor/vscode/cobra4
npm install
# F5 in VS Code launches a dev host with the extension active.
```

## Workflow

1. **Open an issue first** for anything beyond a one-line typo. We'd
   rather agree on the shape of a change before you spend an evening on
   it.
2. **Branch from `main`**: `git checkout -b fix-<short-name>`.
3. **Tests required** for any code change. Bugfixes ship with a
   regression test that fails *without* the fix and passes *with* it.
4. **Run before pushing**:
   ```bash
   pytest -q                     # all tests
   c4 check examples/*.c4        # examples still parse & lint
   mkdocs build --strict         # if you touched docs/
   ```
5. **Commit message**: `<area>: <imperative one-line summary>` — e.g.
   `parser: support trailing comma in case patterns`. Body explains
   *why*, not *what* (the diff already shows what).
6. **Open a PR** against `main`. CI must be green.

## Style

- **Python**: 4-space indent, type hints on public APIs, `black`-clean.
- **cobra4**: `c4 fmt -w` formats the `.c4` files it can write back safely. It
  leaves the others unchanged, including every file with a comment, and exits
  with status 1 (see "Formatting" in `docs/tooling/cli.md`); format those by
  hand.
- **Tests**: pytest, no class wrappers unless fixtures demand it. No test is
  skipped: `pytest --forbid-skips` fails if one is. A test for some systems only
  carries `@pytest.mark.only_on("windows", reason="...")`; elsewhere it is
  deselected, and the last lines of the run count such tests.
- **Comments**: explain *why*, not *what*. If the code needs a comment
  to be readable, it probably needs renaming first.

## What's especially welcome

- Bug reports with a minimal reproducer (`.c4` snippet + expected vs
  actual).
- Stdlib expansions written *in cobra4* under [`cobra4/stdlib/`](cobra4/stdlib/).
- Real-world examples in `examples/` — short, complete, exercising
  multiple features end-to-end. Each needs a row in
  `tests/test_examples_run.py`, which says how to run it and what comes out.
- Docs improvements. Anything in `docs/` ships to GitHub Pages
  automatically on merge to `main`.

## What's discouraged

- "Drive-by" PRs touching dozens of files for cosmetic reasons.
- New language syntax without a discussion issue first — surface area
  changes are commitments.
- Removing `read.register(...)` patterns to "simplify" — smart dispatch
  is the design, not an accident.

## Reporting a security issue

Please do **not** open a public issue. Email the maintainers via the
contact in the GitHub org settings. We'll respond within 7 days.

## License

By contributing you agree your code is released under cobra4's
[MIT license](LICENSE).

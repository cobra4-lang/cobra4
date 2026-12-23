# CLI reference

```bash
c4 run    FILE                # transpile + execute
c4 build  FILE -o OUT.py      # transpile only
c4 fmt    FILE [-w]           # canonical re-format from AST (-w writes)
c4 check  FILE [--strict]     # lint + types + dispatch overlap (no exec)
c4 doctor [--json] [--online] # local install + project health checks
c4 repl                       # multi-line REPL with completion + history
c4 studio                     # Cobra4 Studio with generated Python + graph
c4 idle                       # compatibility alias for c4 studio
c4 lsp                        # language server on stdio
c4 serve  FILE                # daemon: every / on event from / serve
c4 test                       # discover & run tests/test_*.c4
c4 doc    FILE [--html]       # extract docstrings + signatures
c4 deps   add|list|remove|install [--venv]
c4 plugin list|add NAME
```

## Studio

```bash
c4 studio [--host HOST] [--port PORT] [--no-browser] [--verbose] [--allow-remote]
```

`c4 studio` starts Cobra4 Studio in the current directory. If `--port` is
omitted, Cobra4 asks the operating system for a free random local port to
avoid conflicts with other development servers. Use `c4 idle` only as a
compatibility alias.

The command prints a link with a secret that is new at every start; open
that link, because Studio refuses requests without the secret.
`--allow-remote` is needed when `--host` is an address that other machines
can reach; without it, Studio does not start on such an address. See
[Access](idle.md#access) for details.

## Formatting

```bash
c4 fmt FILE
c4 fmt FILE -w
```

`c4 fmt` prints the formatted source, and `-w` writes it back to the file.
It changes spacing only. When the result would change anything else, for
example what the program does, or would drop a comment, `c4 fmt` refuses:
it leaves the file unchanged, prints the reason on standard error, and
exits with status `1`:

```text
c4 fmt: refusing to format hello.c4: 1 comment(s) would be lost. The file was not changed.
```

The formatter cannot keep comments yet, so it refuses every file that has
one outside a plugin construct. It also refuses many files without comments,
because it cannot yet write back some common syntax, for example
`try`/`catch`, `else` and `elif`, escapes such as `\n` in strings,
multi-line and single-quoted strings, parentheses that group an expression,
and trailing commas. A reason such as `the result does not parse` is about the
formatter's result, not about your file.

The Format action of Studio follows the same rule and lists the reason as a
problem. The language server returns no edits in that case.

## Doctor

```bash
c4 doctor
c4 doctor --json
c4 doctor --online
```

`c4 doctor` checks the local Python version, cobra4 version, CLI
availability, compiler smoke path, stdlib import hook, nearby
`cobra4.toml`, declared project dependencies, configured language
plugins, and optional extras. Missing optional extras are informational;
compiler, stdlib, or invalid project/plugin checks fail the command.

`--json` prints machine-readable output for CI or bug reports. `--online`
also queries PyPI and warns when the local version is behind the latest
published release.

## `--watch`

`c4 run FILE --watch` reruns on file change.

## Exit codes

| Code | Meaning                                                   |
|------|-----------------------------------------------------------|
| `0`  | Success.                                                  |
| `1`  | Runtime exception in user code, test failures, or `c4 fmt` refused to format. |
| `2`  | Parse / lint errors (`c4 check`, `c4 build`, `c4 fmt`), or `c4 studio` could not start. |

## Configuration

A project's `cobra4.toml` (top of repo) configures dependencies,
language plugins, secrets backend, and host inventory. See
[Fleet & secrets](../cloud/fleet.md) for the inventory schema.

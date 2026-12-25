# Contract suite

A contract is one small cobra4 program with its expected outcome written in the
same file. Each one proves a behaviour that cobra4 promises. The promises are the
rows of section 5 of [the design](../../docs/rfc/0004-road-to-1.0.md).

```cobra4
# Operators follow Python's precedence.
#: row S3
print(2 + 3 * 4)
#: stdout
#| 14
```

## Running

From the root of the repository:

```bash
python -m pytest tests/contract                             # every contract
python -m pytest tests/contract/core/arithmetic.c4          # one contract
python -m pytest tests/contract --contract-require-installed
```

Each contract runs as `python -m cobra4.cli ...` in a fresh temporary directory,
with the interpreter that runs pytest. Which cobra4 that is depends on the
environment, and the session prints it at the start: install the package, or set
`PYTHONPATH` to the absolute path of the repository to test the source tree. The
session stops before the first contract, and says why, when no cobra4 is found or
its command line cannot be loaded, as when a dependency is missing. With
`--contract-require-installed` the session stops at once unless the package lies
outside the repository. pytest knows this option only when `tests/contract` is
named on the command line.

The program does not see the caller's `COBRA4_*` variables, and its requests to
other machines fail. A setting it needs is stated with `#: env`.

## Format

A contract is a UTF-8 file `<area>/<name>.c4` and a complete cobra4 program.
Both names start with a letter and use lower-case letters, digits, `-` and `_`.
The area is not `build`, `dist`, `node_modules` or `venv`, which pytest skips. A
`.c4` file anywhere else in the suite stops the session: it would never run.

A line that starts with `#:` in column one is a directive. A line that starts
with `#|` continues the directive right above it: `#|`, one space, the text; `#|`
alone is an empty line. Indented, either of them is a mistake and not a comment. For
cobra4 both are comments, so line numbers are the file's own. Directives may stand anywhere in the file.

| Directive | Meaning |
|---|---|
| `#: row ID[, ID...]` | The rows this contract proves. Required. |
| `#: check` | Only `c4 check FILE` runs. Without it, `c4 run FILE` runs. |
| `#: args A B "C D"` | Program arguments, split as a POSIX shell does. |
| `#: env NAME=VALUE` | An environment variable. Repeatable. The value is the rest of the line, without quotes. |
| `#: stdin` + lines | Standard input. Empty when absent. |
| `#: file NAME` + lines | A file written next to the program before it runs. Repeatable. |
| `#: exit N` | Expected exit status, 0 to 255. Default 0. |
| `#: stdout` + lines | The exact standard output. Not compared when absent. |
| `#: stderr-has TEXT` | A text that standard error contains. Repeatable. |
| `#: error LINE [CODE] TEXT` | `c4 check` reports an error at that line whose message contains the text. Repeatable. |
| `#: warning LINE [CODE] TEXT` | The same for a warning. |
| `#: timeout S` | Seconds the program may take. Default 20. |

- `[CODE]` is optional and written with its brackets: `#: error 4 [E002] invalid`.
- A contract with an `error` or `warning` line is a check contract even without
  `#: check`. A check contract lists every line that has an error or a warning: a
  finding on any other line fails it.
- A contract that expects an error states its `#: exit`.
- A contract that runs its program and expects a status other than 0 also states a
  `#: stdout` that is not empty or a `#: stderr-has`. A status alone does not say
  what failed, and neither does an empty output: a crash at the start gives both.
- When `c4 check` fails without a finding at a line, the contract states the reason
  with `#: stderr-has`.
- When `c4 check` accepts the program, its summary line must be there and must count
  the findings that were read. Otherwise the contract fails: the command may have
  printed something in a layout that `runner.py` does not know.
- A check contract runs no program, so it has no `args`, `stdin` or `stdout`.
- Every line of a block ends with a line end, the last one included. Windows line
  ends in the output count as ordinary ones.
- `NAME` in `#: file` is relative, uses `/`, stays inside the directory and is
  valid on every platform.
- A mistake in the format, such as an unknown directive, is a collection error.

Keep a contract short and plain: one behaviour, a first line that says it in
words, and no dependence on the clock, the network or the platform. The manual
includes these files as they are.

## Rows without a contract

`uncovered-rows.txt` lists the rows that no contract names yet; `test_rows.py`
fails when the list is not true. After adding contracts, bring it up to date from
the root of the repository:

```bash
python -m tests.contract.rows
```

The list only gets shorter: the command refuses to add a row that lost its
contract.

Rows that have no identifier in the design get one: `CMD:run` for a command, and
`FMT:n`, `LSP:n`, `STU:n`, `EXT:n` for the n-th bullet under "Formatter",
"Language server", "Studio" and "Editor extension".

## Files

- `runner.py` reads a contract, runs it and compares. `parse_diagnostics` and
  `parse_counts` are the only places that know what `c4 check` prints.
- `conftest.py` turns every `.c4` file into a pytest test.
- `rows.py` reads the rows of the design and maintains the list.
- `test_runner.py`, `test_collection.py` and `test_rows.py` test the three.

# RFC 0004 — Road to 1.0

**Status:** Accepted by the owner on 2026-12-23.
**Scope:** everything that happens between 0.6.2 and the 1.0.0 release.

## 1. Intent

cobra4 1.0 is a promise: **the language works**. Every feature that ships
in the package is specified, tested, and behaves the way the manual says
it does. A 1.0 may still have flaws and vulnerabilities, like any
technology, but it must not contain features that are known to be broken
or that nobody has ever seen working.

cobra4 is aimed at **AI models that write automation code**. Python is
already a high-level language and models write it very well, because
they have seen a great deal of it. They have never seen cobra4. The
language therefore earns its place only if a model that has read nothing
but the manual:

1. writes a correct program more often than it would in Python, or with
   clearly less code, for the tasks cobra4 targets;
2. is told about its mistakes *before* the program runs, by messages that
   say how to fix them;
3. can hold the whole language in its context, because the language and
   its manual are small.

Everything in this document follows from those two paragraphs.

## 2. Goals, non-goals, anti-goals

### Goals

- **G1 — Everything shipped works.** Each feature has a *contract*: small
  cobra4 programs with their expected outcome. The contract suite passes
  on Linux, Windows and macOS, on every supported Python version.
- **G2 — No silent wrong behaviour.** A construct the compiler cannot
  translate faithfully is a compile error with a source location. The
  static checker rejects every mistake of the kinds listed in rule C1.
- **G3 — The documentation is true.** Every cobra4 code block in the
  README, the docs site and the manual is compiled, and where it claims
  an output, executed, by the test suite.
- **G4 — Fitness for AI authors is measured, not assumed.** An *exam*
  (section 7) has fresh agents solve the same tasks in cobra4 and in
  Python. Its results decide whether the release claim holds.
- **G5 — A small, coherent surface.** Features that cannot be proven, or
  that only rename something Python already offers, are removed.
- **G6 — Safe defaults.** Local tools authenticate their callers, file
  access is confined to the project, queries are parameterised, servers
  bind to loopback.
- **G7 — A stability policy from 1.0 on** (section 9).

### Non-goals

- New language features. The only additions are the Python forms marked
  **add** in section 5.2, which exist so that ordinary Python-shaped
  code is either accepted or rejected with a useful hint.
- Performance work, beyond not making things slower by accident.
- Cloud deployment, infrastructure as code, SSH fleets, cloud secret
  managers, cloud queues, object storage and LLM agent blocks. They are
  removed (section 5.6) and may return later as separate packages.
- A rewrite of the compiler architecture. Lark, the AST and the
  string-emitting code generator stay.
- Publishing. Merging to `main`, tagging and releasing to PyPI or Open
  VSX are done by the owner, not by the builder.

### Anti-goals

These would make 1.0 a failure even if every test were green:

- passing tests by weakening or deleting them;
- features kept inside the package under an "experimental" label;
- silent fallbacks that hide an error from the author of a program;
- a manual that grows instead of shrinking;
- an exam whose tasks are tuned until cobra4 looks good.

## 3. Constraints

- Python 3.11 to 3.14. Generated code must be valid on 3.11, so it may
  not rely on newer syntax (for example nested quotes in f-strings).
- Core dependencies stay `lark` and `requests`. Optional extras are
  limited to what the kept features need (section 5).
- Linux, Windows and macOS are all first-class. Text I/O always states
  its encoding; paths are never compared as raw strings.
- Tests run offline. Loopback servers started and stopped by a test are
  allowed; the public internet is not.
- Repository conventions hold: English everywhere, comments that explain
  intent, `black`-clean Python, commit subjects in the form
  `<area>: <imperative summary>`, one logical change per commit, and a
  regression test that fails without the fix for every bug fix.
- Work lands on the `release/1.0` branch, published as one draft pull
  request against `main`. `main`, tags and package registries are not
  touched by the builder.
- Breaking changes are allowed now and only now. Each one is recorded in
  a migration guide (`docs/reference/migration-1.0.md`).

## 4. Approaches considered

1. **Contract first (chosen).** For every feature that stays, write its
   contract, fix the implementation until it passes, then treat the
   feature as closed. Deterministic and repeatable; it is the only
   approach that lets the release say "everything works". It costs more
   up front.
2. **Exam first.** Start from tasks given to agents and fix only what
   they trip over. It goes straight at the purpose of the language, but
   it only covers what the tasks happen to touch and its results vary
   from run to run.
3. **Defect list.** Fix the defects already found, add Windows to CI,
   bump the version. Fastest, but it only proves that the known defects
   are gone; they were found in one afternoon, so more exist.

The owner chose approach 1, with the exam of approach 2 used as the
judge at three points: before any change, after the core and runtime
phases, and before release.

## 5. The 1.0 surface

An audit of 0.6.2 ran about 330 small programs against every construct
of the grammar. It found that the core is less finished than its test
count suggests: statements need no separator (`x = 1 y = 2` runs, so
`yield 1` or `0xFF` silently become two expressions), `(1,)` is `1`,
`for k, v in d.items()` and `a, b = 1, 2` do not parse, common names
such as `data` cannot be variables, and a string holding JSON text
crashes at run time. The decisions below settle each of those cases.

### 5.1 Design rules

Every decision in this section follows from five rules.

- **R1 — Python parity for the Python-shaped subset.** Where cobra4
  looks like Python, it means what Python means. A Python form that
  cobra4 does not support is rejected by the checker with a hint naming
  the cobra4 form. Models already know Python; every silent difference
  is a trap and every identical rule is a rule the manual need not state.
- **R2 — One way.** No aliases and no two spellings of the same thing.
- **R3 — Fail before running.** A mistake that is certain to fail when
  the program loads is a checker error, not a run-time surprise.
- **R4 — Nothing silent.** The compiler never drops, reorders or
  reinterprets what the author wrote.
- **R5 — Earn the place.** A feature stays only if it is part of the
  Python-shaped subset or replaces something that needs a library or a
  small program in Python.

### 5.2 Core language

Rows marked **add** introduce syntax that 0.6.2 does not parse. They are
the price of R1: without them a model writing ordinary Python-shaped
code fails on its first lines.

#### Lexical structure

| Id | Decision |
|---|---|
| L1 | Source files are UTF-8. A byte-order mark is accepted. |
| L2 | A statement ends at a newline or at `;`. Two statements on one line with no separator are an error. |
| L3 | The innermost open bracket decides what a newline means. Inside `( )` and `[ ]` it is ignored. Inside `{ }` it is a token: it separates the statements of a block, and the grammar allows it between the items of a dict or set literal, so the lexer no longer guesses which of the two a `{` opens. Outside brackets and inside blocks, a newline does not end a statement after a binary operator, `=`, an augmented assignment or `->`, nor before `.`, `?.`, `else`, `elif`, `catch` and `finally`. It does end a statement after `,`. |
| L4 | Integers are exact at any size. **add:** `0x`, `0o`, `0b` prefixes and `_` digit separators. A float literal that overflows is an error. `.5` and `1.` are rejected with a hint. |
| L5 | String escapes are Python's, processed in one pass. Raw strings (`r"..."`) have no escapes. |
| L6 | **Changed (owner decision, 5.7):** interpolation requires the `f` prefix, as in Python. A plain string never interpolates, so JSON text, regular expressions and templates are safe. The expression inside `{ }` is a cobra4 expression, parsed at compile time, so errors have locations and names are resolved. The checker warns when a plain string contains `{name}` and `name` is in scope. An interpolated expression may not contain the quote character that delimits its string, as in Python 3.11. |
| L7 | Reserved words are the cobra4 control words plus every Python keyword, because names are emitted into Python. Using one as a name is a checker error that says so. Words that are only special inside one construct stay usable as names; at least `data`, `task`, `event`, `to`, `on`, `where` and `parallel` must be. |

#### Statements and expressions

| Id | Decision |
|---|---|
| S1 | **add:** tuples as in Python: `(1,)` is a tuple; bare tuples in assignment, `return a, b`, loop targets (`for k, v in d.items()`, also in `each`); starred items in targets and in list, tuple and set literals; chained assignment `a = b = 1`. A bare tuple may not end in a comma: `x = 1,` is an error whose hint shows `(1,)`. |
| S2 | **add:** annotated assignment `x: int = 1`. Type annotations accept any Python-style type expression, plus `T?` for an optional `T`. Annotations are never evaluated at run time, identically under `c4 run` and `c4 build`. |
| S3 | Operators follow Python precedence and associativity: `-2 ** 2` is `-4`, `2 ** 3 ** 2` is `512`, and `**=` exists. |
| S4 | **add:** every Python slice form, including `[::2]` and negative steps, and tuple keys `d[1, 2]`. |
| S5 | `a ?? b` evaluates `b` only when `a` is `None`. `a?.b` evaluates `a` once; when it yields `None` the rest of that access chain yields `None`. On an object without the attribute that is a mapping, `?.` looks up the key. |
| S6 | The postfix `?` works anywhere inside a function body, at any nesting. Inside a lambda it returns from the lambda. At module level it is an error. `?.` is always safe navigation; write `(x?).attr` to propagate and then access. |
| S7 | Literals are `True`, `False`, `None`. `true`, `false`, `null`, `nil` and `undefined` are errors with the correct spelling in the hint. |
| S8 | **add (one-to-one with Python):** `with expr as name { }`, `global`, `nonlocal`, `assert`, `del`, `raise X from e`, keyword-only parameters, class decorators, dotted base classes, and in `match`: negative numbers, `as`, keyword and dotted patterns. |
| S9 | Rejected with a hint, not supported in 1.0: `import` and `from ... import` (use `use`), `def`, `lambda`, comprehensions (use `each ... where`), `yield`, `try ... else`, loop `else`, `:=`, nested classes, `async for`, `async with`, and the JavaScript forms `&&`, <code>&#124;&#124;</code>, `!x`, `===`, `let`, `const`, `var`, `function`, `=>`, `new`, `this`, `else if`. |
| S10 | `use a.b` binds `a`, as Python's `import a.b` does. `.c4` modules are found in the directory of the importing file, then in the `src` directory of the project, then in the project directory (PR1); packages are supported. A `.c4` file named like an installed Python module is never imported under that name, and the checker reports the clash. The string form `use "./file.c4"` is removed. |
| S11 | Kept with their 0.6.2 meaning, each with contracts: `fn f(x) = expr` bodies and lambdas; default, `*args` and `**kwargs` parameters; decorators; classes with inheritance; `data class`; sum types (`data Shape { Circle(r) Square(side) }`) with `match`; `for ... where` and `each ... where`; `while`; `if`, `elif`, `else`; `try`, `catch`, `finally`; `async fn` and `await`. A construct of the 0.6.2 grammar that this document neither keeps nor removes is reported to the owner, not decided by the builder. |

#### Blocks, values and scope

| Id | Decision |
|---|---|
| B1 | A block may contain any statement, wherever it appears. Blocks that become Python functions (`every`, `on event from`, `each` used as an expression, parallel bodies, block lambdas) are compiled to real functions; nothing is dropped. |
| B2 | Each iteration of an `each` yields the value of its block. The value of a block is that of its last statement: an expression gives its value; an `if`, `match` or `try` gives the value of the branch that ran, by the same rule; any other statement gives `None`. A `fn` or lambda returns with `return`, as in Python; the checker warns when a block lambda ends in an expression whose value is discarded. |
| B3 | `for` is the loop statement; `each` is the expression that maps a block over a sequence. An `each` means the same wherever it appears; used as a statement, its list is discarded. `return` always returns from the nearest `fn` or lambda, and is an error directly inside an `each`, `every` or `on event from` block. `break` and `continue` are valid only in `for` and `while`. |
| B4 | `fn` and lambda scoping is Python's. The checker reports a read of a name that a later assignment makes local, with the `nonlocal` or `global` fix in the hint. |
| B5 | `if`, `for`, `while`, `match`, `try` and `sandbox` blocks share the enclosing scope. |
| B6 | `every` and `on event from` blocks live at module scope (D1). Assigning a name that exists at module level rebinds it; a name first assigned inside the block is local to the block. |
| B7 | In an `each` block, parallel or not, the loop variable and the names assigned inside are local to each iteration. Assigning a name of an enclosing scope there is an error whose hint points to `for` or to the value of the block. |
| B8 | `data class` fields without a default must precede fields with one, otherwise it is an error. Field defaults are evaluated per instance. Function defaults are evaluated once, as in Python. |
| B9 | `await` is valid inside an `async fn` and inside the blocks written in it, at any nesting. A lambda that awaits is written `async fn(...)` (**add**); `await` anywhere else is a checker error. A plain `fn` nested in an `async fn` is an ordinary function. |

#### Checker and diagnostics

| Id | Decision |
|---|---|
| C1 | `c4 check` is a gate. Its errors are exactly the mistakes certain to fail: syntax, undefined names, reserved words used as names, misplaced `return`, `break`, `continue` or `?`, the rules B3, B7, B8, unknown effect names, removed constructs. As a safety net it also compiles the generated Python and reports a failure as a compiler defect at the right source line. |
| C2 | The set of known names has one source of truth: what the runtime really exports plus Python's builtins. No hand-written list. |
| C3 | No false positives: every contract, example, standard library module and template passes `c4 check --strict`. |
| C4 | `c4 run`, `c4 serve` and `c4 test` refuse a program that has checker errors. `--no-check` skips the gate, so a checker mistake can never make a valid program impossible to run. |
| C5 | Every diagnostic has a stable code, a `file:line:column`, the offending line, and a `help:` line that states the fix. Each hint in S9 has a contract asserting its text. |
| C6 | Run-time tracebacks show the `.c4` file and line for the main program and for imported `.c4` modules, on every platform, including when a plugin is active and when the source is not ASCII. |
| C7 | Type findings are warnings, because the gradual type checker cannot be certain. Effect findings follow E6. Shadowing warnings are limited to builtins. |

### 5.3 Built-in constructs and runtime

A second audit covered the runtime, the standard library, the plugins
and the tools. Its findings are folded into the rows below. Appendix A lists,
row by row, what 0.6.2 does today where that differs.

#### Built-in names

| Id | Decision |
|---|---|
| N1 | Besides Python's builtins, every program sees exactly these names: `read`, `save`, `run`, `log`, `secret`, `queue`, `smart`, `Ok`, `Err`, `Result`, and the exception types those built-ins raise. Nothing else is injected, and the package imports no optional dependency until a feature that needs it is used. |

#### Reading and writing

| Id | Decision |
|---|---|
| IO1 | `read(target)` and `save(value, target)` pick a handler from the target. Local files by extension: `.json`, `.jsonl`, `.csv`, `.yaml` and `.yml` (optional `yaml` extra), `.txt`, `.md`. Any other local file is read as text; saving to it accepts a string and rejects anything else with an error that lists the known extensions. |
| IO2 | Both functions accept a string or a `pathlib.Path`. Text is UTF-8. A local write is atomic and survives many concurrent writers on every platform. |
| IO3 | `read(url)` sends a GET: JSON responses are decoded, CSV responses become rows, anything else is text. `save(value, url)` sends a PUT with the value encoded by the URL's extension. A status outside 2xx raises an error naming the status and the URL. Every request has a timeout (30 seconds unless `timeout=` is given). |
| IO4 | Handlers are added with `@read.register(...)` and `@save.register(...)`, selecting on `scheme`, `ext`, value `type` or a `when` predicate; registration behaves the same for both functions. The most specific handler wins and `priority=` breaks ties. A user handler that ties with a built-in one wins. Two user handlers with the same selection, the same priority and no `when` predicate are an error when the second is registered; a tie that involves a predicate is an error at the call, naming both handlers. |
| IO5 | A local target needs the `fs` effect and a URL needs `http` (0.6.2 asks for `fs` in both cases). |

#### Running commands

| Id | Decision |
|---|---|
| P1 | `run(cmd)` runs a local program and waits. A list is the exact argument vector on every platform. A string is split with POSIX shell rules on Linux and macOS and passed unchanged as the command line on Windows. No shell is involved unless `shell=True` is given. |
| P2 | The result has `ok`, `returncode`, `stdout`, `stderr` and `cmd`. A non-zero exit is reported in the result, not raised. A missing program and an expired `timeout` (60 seconds by default) raise. |
| P3 | `run` needs the `proc` effect. The `host=` argument and everything remote are removed. |

#### Parallel loops

| Id | Decision |
|---|---|
| PA1 | `each x in xs in parallel { ... }` runs the block once per item on a pool of threads, or as asyncio tasks inside an `async fn`, and returns the results in input order. |
| PA2 | Options are `parallel(workers=N, timeout=S)`. `mode` is removed; passing it is a checker error. |
| PA3 | If iterations raise, the loop waits for the iterations already running, cancels those not started, and raises the exception of the earliest failing item. To collect failures, the block ends in a `try` whose branches give `Ok(value)` and `Err(e)` (B2). |
| PA4 | `timeout` is a deadline for the whole loop. When it expires the loop raises `TimeoutError` at that moment. Threads cannot be stopped, so iterations still running are abandoned and finish in the background; asyncio tasks are cancelled. |

#### Daemon constructs

| Id | Decision |
|---|---|
| D1 | `every`, `on event from` and `serve` are declarations. They are allowed at module scope only (inside top-level `if`, `for` and `try` blocks, not inside a function or class). `c4 serve FILE` runs them. When `c4 run` ends a program that declared some, it prints a note naming `c4 serve`. |
| D2 | `every N unit { }`, with units `second`, `minute`, `hour` and their plurals. The block runs when the daemon starts and then every interval. Schedules are independent: a slow one does not delay the others. Runs of the same schedule never overlap; a run that is due while the previous one is still going is skipped. An exception is logged with its `.c4` location and the schedule continues. |
| D3 | `on event from source { }` binds each event to the name `event`. A source is any object with a `poll` method; `queue(name)` provides an in-memory queue, or a file-backed one with `kind="file"` or `COBRA4_QUEUE_BACKEND=file`. Events from one source are handled one at a time, in order. If the block raises, the exception is logged and the event is not delivered again. |
| D4 | `serve handler on :PORT` binds an HTTP server; `:0` picks a free port. The daemon logs the address it bound. A port that is taken is an error and a non-zero exit, on every platform. The handler receives a request with `method`, `path`, `params`, `headers`, `body`, `json()` and `text()`. |
| D5 | Handler results: a dict or list is JSON with status 200, a string is text, bytes are sent as they are, `(status, body)` and `(status, headers, body)` set the rest, and the body in a tuple follows the same rules. A handler that raises produces a 500 with a generic body and the detail in the log. A request body above a fixed size limit is refused with 413. A malformed request never stops the server. |
| D6 | The server binds to `127.0.0.1` unless `COBRA4_HTTP_BIND` says otherwise. |
| D7 | `c4 serve` stops on Ctrl+C or a termination signal, lets running blocks finish within a short grace period, and exits with status 0. `--timeout S` stops it the same way after S seconds. |

#### Workflows

| Id | Decision |
|---|---|
| W1 | A `workflow name { }` block contains only lines of the form `x = task call(...)`. Anything else is a checker error. |
| W2 | **Changed:** task options are written after the keyword, `x = task(retries=3, timeout=60, on_failure=handler) call(...)`, so they can no longer be confused with the arguments of the call. This mirrors `parallel(...)`. |
| W3 | A task depends on every earlier task whose name appears anywhere in its call. Tasks whose dependencies are complete run concurrently. Generated code is identical from one compilation to the next. |
| W4 | A failed task is retried `retries` times. If it still fails, the value of `on_failure(error)` becomes its result when given; otherwise the workflow raises `WorkflowError` naming the task, the tasks that depend on it do not run, and the tasks already running finish. |
| W5 | When the block completes, each task name is bound to its result in the enclosing scope. |

#### Effects

| Id | Decision |
|---|---|
| E1 | The effect names are `fs`, `http`, `db`, `proc`, `secret` and `log`. Any other name is a checker error. |
| E2 | `sandbox [a, b] { }` allows only the listed effects inside the block. `fn f() with [a, b]` means that the body of `f` runs in that sandbox. Nested sandboxes can only narrow the set. |
| E3 | Every built-in and every standard library function that reaches files, the network, a database, a process or a secret checks its effect and raises `EffectViolation` when it is not allowed. |
| E4 | The allowed set follows the code into parallel iterations, asyncio tasks and workflow tasks, and never leaks from one task into another. |
| E5 | The sandbox restricts cobra4's own built-ins and standard library. It does not restrict Python modules, so it is a guard against mistakes and not a security boundary. The manual says this in one plain sentence. |
| E6 | A built-in called directly inside a sandbox block, or inside a function declared `with [...]`, that excludes its effect is certain to fail and is a checker error. A violation the checker can only suspect, through other functions, is a warning. |

#### Other built-ins

| Id | Decision |
|---|---|
| O1 | `log(message, key=value, ...)` writes one line to standard error, as key-value text or as JSON when `COBRA4_LOG_FORMAT=json`. `log.info`, `log.warn` and `log.error` set the level. Line breaks inside values are escaped. |
| O2 | `secret(name)` reads from the environment, or from files in `COBRA4_SECRETS_DIR` when the file backend is selected with `COBRA4_SECRETS_BACKEND` or with `[secrets] backend` in `cobra4.toml`. Names are validated, the file backend never reads outside its directory, and a missing secret raises `SecretNotFound`. |
| O3 | `@smart fn f(x) { }` defines a function with a default body; `@f.register(...)` adds handlers as in IO4. |
| O4 | `Ok(v)`, `Err(e)` and the postfix `?` (S6) are the only error-as-value mechanism. |

### 5.4 Standard library and SQL

| Id | Decision |
|---|---|
| SL1 | Standard library modules are imported as `use cobra4.stdlib.NAME as NAME`. Python's own standard library stays available through `use`, as today. |
| SL2 | **Owner decision (5.7):** all seventeen modules ship: `cache`, `cli`, `crypto`, `data`, `fs`, `http`, `json`, `math`, `path`, `random`, `retry`, `strings`, `test`, `time`, `url`, `uuid`, `validate`. Every public function, about two hundred, has a contract and one line in the manual, and is covered by the stability policy. |
| SL3 | Every public function behaves the same on the three platforms and raises the module's documented error type on bad input (for example `validate.schema` raises `ValidationError`, never `TypeError`). Numeric helpers in `data` accept numeric strings, because `read` returns CSV values as strings, and name the column and the value when one is not numeric. A function offered by two modules under one name (`fs` and `path` share `join`, `home`, `cwd`, `exists`, `list_dir`) has one implementation. Functions that touch the disk or the network check their effect (E3). |
| SL4 | Tracebacks through a standard library module show its `.c4` lines (C6). |
| Q1 | `lang use sql` turns on SQL blocks for a file: `rows = sql { SELECT ... WHERE age >= {min_age} }`. The block may span lines. Inside it, `{expr}` is a cobra4 expression sent to the database as a bound parameter; its text never becomes part of the query. |
| Q2 | SQL blocks are recognised by the compiler's lexer, not by rewriting source text, so a name that merely contains `sql` is unaffected and line numbers do not shift. In a file without `lang use sql`, `sql` is an ordinary name. |
| Q3 | `sql.configure(url)` or `COBRA4_SQL_URL` selects the database, through the optional `sql` extra (SQLAlchemy). A block that runs with no database configured raises an error; it does not return an empty result. A query that returns rows gives a list of dicts; any other statement gives the number of affected rows. Each block is one transaction. SQL needs the `db` effect. |
| Q4 | **Owner decision (5.7):** the public API for third-party language plugins is not part of 1.0 and returns in a 1.x release, redesigned on top of the lexer. `regex`, `yaml`, `prom`, `graphql` and `llm` are removed. |

### 5.5 Command line and tools

#### Projects

| Id | Decision |
|---|---|
| PR1 | The project directory is the nearest directory, from the file or the working directory upwards, that contains `cobra4.toml`. Without one it is the directory of the file being run, or the working directory. `c4 init` writes `cobra4.toml`. |
| PR2 | In 1.0 `cobra4.toml` holds `[project]` (name and version) and `[secrets] backend`. Other tables are ignored, and `c4 doctor` names them. |
| PR3 | `c4 test`, the language server and Studio resolve `use` exactly as `c4 run` does (S10). Studio confines file access to the project directory. |

#### Commands

| Command | 1.0 |
|---|---|
| `run` | Kept. Refuses a program with checker errors; `--no-check` skips the gate. `--watch` also reloads imported `.c4` modules and forwards program arguments. |
| `check` | Kept, as specified in 5.2. `--strict` turns warnings into errors. The four `--no-*` switches are removed. A missing file is a one-line error. |
| `build` | Kept. Output is UTF-8 wherever it is written, including a redirected console. `--source-map` is removed: nothing reads the file it writes. |
| `fmt` | Kept, rebuilt (see below). |
| `test` | Kept. `async fn` tests are awaited, tests can `use` modules of their project, a path that does not exist is an error, and a run that collects no tests does not report success. |
| `serve` | Kept (D7). |
| `init` | Kept with the templates `http-service`, `etl-pipeline` and `daemon`. A freshly generated project passes `c4 check --strict` and `c4 test` on the three platforms. |
| `repl` | Kept. Expression results are printed, a syntax error clears the pending input, and nothing is written outside the user's own state directory. |
| `doc` | Kept. Includes data classes; HTML output is escaped. |
| `doctor` | Kept, without `--online`. |
| `studio` | Kept. The `idle` alias is removed. |
| `lsp` | Kept. |
| `infra`, `plugin`, `deps`, `bench` | Removed. `deps` only wraps `pip`; `bench` measures the compiler and moves to a developer script outside the package. |

#### Formatter

The 0.6.2 formatter re-prints the syntax tree and loses whatever the
tree does not hold: `(1 + 2) * 3` becomes `1 + 2 * 3`, comments
disappear, some blocks are deleted. For 1.0 it is rebuilt with a
narrower job.

- It changes indentation, spacing and blank lines. It never moves,
  joins or splits statements and never removes a comment.
- It refuses to write a result that does not parse to the same program
  as its input, and says so.
- It is idempotent. These three properties are checked over every
  contract file (6.3).

#### Language server

- Kept features: diagnostics, completion, hover, go to definition,
  references, document symbols, signature help, formatting.
- Diagnostics are the checker's, with the same codes and positions.
- Malformed input never stops the server, and every request gets a
  response, an error response included.
- Each feature has a contract that talks to a real server process over
  standard input and output.

#### Studio

- Studio keeps its current features: editor with completion and hover,
  file tree, search, snippets, run, format, save, terminal, themes.
- Every request must carry a token created at start-up and handed to
  the browser in the address Studio opens. Requests with a `Host` that
  is not the address Studio bound, with a foreign `Origin`, or with a
  body that is not JSON are refused before any handler runs.
- File operations are confined to the project directory after symbolic
  links are resolved. The terminal runs in the project directory.
- Binding to an address other than loopback needs an explicit flag and
  prints a warning.
- A bad request gets a 4xx answer. A file that is not UTF-8 is opened
  read-only and never overwritten. Program output is decoded as UTF-8.
- The HTTP interface has contracts in CI. The pages themselves are
  checked by a scripted browser pass at the end of phase 5 and before
  release; that pass is recorded, not run in CI.

#### Editor extension

- The VS Code extension keeps its own version number. Its grammar,
  snippets and commands are brought in line with the 1.0 language.
- It can be packaged from a clean checkout; a CI job builds the package.
- Format on save formats the text in the editor, not the file on disk.

### 5.6 Removed

Removal follows one of three reasons: the feature cannot be proven
without a real external service (**X1**), it only renames something
Python or a kept feature already does (**X2**), or it has never worked
as documented and nothing kept depends on it (**X3**).

Everything removed stays available at tag `v0.6.2`; a branch
`archive/pre-1.0` is created from that tag so it is easy to find.
Adding a feature back in a 1.x release breaks nobody. Removing one after
1.0 is not allowed. That asymmetry is why doubtful cases are removed.

| What | Reason |
|---|---|
| `deploy ... to ...`, `resource` blocks, `c4 infra`, the cloud adapters and `env_from` | X1 |
| `Host`, `inventory`, `fan_out`, remote `run`, SSH | X1 |
| LLM agent blocks, the `llm` plugin and runtime, the `agent` template | X1 |
| S3 targets; SQS and Redis queues; Vault, AWS and GCP secret backends; OpenTelemetry export | X1 |
| `c4 doctor --online`, `c4 plugin add` and `remove` | X1 |
| Parquet files (needs pandas and pyarrow, never exercised) | X3 |
| `parallel(mode="process")`, `use "file.c4"`, `c4 build --source-map` | X3 |
| The `graphql` plugin; the stream module (its queue source never worked, and the language has no way to iterate a stream) | X3 |
| The `regex`, `yaml` and `prom` plugins | X2 |
| The public API for writing language plugins, plugin discovery and `c4 plugin list` | owner decision; returns in 1.x |
| `c4 idle`, `c4 deps`, `c4 bench`, the `--no-*` switches of `c4 check` | X2 |
| Examples 06 and 11, the documentation pages and tests of everything above | follows |

Optional extras that remain: `yaml`, `sql`, `dev`. All others are
removed from the package metadata.

### 5.7 Decisions taken by the owner

Three decisions shape the language visibly. The owner took them on
2026-12-23.

1. **Interpolation (L6).** Only `f"..."` strings interpolate, as in
   Python. The alternative, every string interpolating as in 0.6.2, was
   rejected.
2. **Standard library (SL2).** All seventeen modules ship. The proposal
   to ship ten and leave out the seven that rename Python's standard
   library was rejected.
3. **Plugin API (Q4).** SQL blocks stay, built into the compiler. The
   public API for writing plugins leaves 1.0 and returns later.

## 6. How "works" is proven

### 6.1 Contract suite

- One file per behaviour under `tests/contract/<area>/`, readable by a
  person, runnable on every platform, deterministic.
- A contract states the program and its expected outcome: checker
  diagnostics, exit status, standard output, or the error identifier and
  line for programs that must be rejected.
- Every row of the surface tables in section 5 has contracts for the
  normal case, the edge cases listed in the row, and the failure cases
  (the text of the error message is part of the contract).
- The exact file format and the pytest integration are left to the
  builder, provided contracts can also be included verbatim in the
  manual, so the manual cannot drift from the tests.

### 6.2 Documentation tests

- Every fenced `cobra4` block in `README.md`, `docs/` and the manual is
  extracted and passed through `c4 check`. Blocks that show output are
  executed and compared.
- A block that cannot stand alone is marked as a fragment with a reason.
  Fragments are counted; the count is reported at every phase and may
  only go down.

### 6.3 Compiler properties

- Code generation is deterministic (same output under any hash seed).
- The formatter is idempotent and preserves the AST and every comment,
  checked over all contract files.
- Generated Python compiles on every supported Python version.

### 6.4 Continuous integration

- Matrix: Ubuntu, Windows, macOS by Python 3.11, 3.12, 3.13, 3.14.
- A job builds the wheel, installs it in a clean environment and runs
  the contract suite against the installed package, not the source tree.
- Every example and every project template is checked and run.

### 6.5 Manual

- One manual, written for a model that has never seen cobra4. It
  replaces `AI_HELPER.md`, is written in English, and is the only text
  the exam gives to an agent.
- It states the differences from Python first, then the constructs
  Python does not have, then the standard library, one line per function.
- Its examples are contract files included verbatim (6.1).
- It is shorter than the 0.6.2 manual (1,564 lines); the target is under
  900 lines, of which the standard library takes about 200. A test enforces the limit and each exam reports the size.

## 7. The exam

The exam answers the question "does cobra4 make sense for an AI author".
Its rules are fixed here, before any result exists.

- **Tasks.** Twelve tasks, all solvable offline. Nine are *home tasks*,
  where cobra4 has a dedicated construct: file and data transformation
  with `read` and `save`, an HTTP client against a local fixture, a
  small HTTP service, scheduled work, a queue consumer, parallel fan-out
  with failures, a workflow with retries, SQL on SQLite, validation of
  input records. Three are *control tasks*, where it has none: data
  modelling with pattern matching, a script with arguments, text
  processing. Each task has a plain-language goal, input fixtures and a
  deterministic checker that does not care which language produced the
  result.
- **Arms.** The same model solves every task in cobra4 and in Python.
  The Python arm may use the standard library and the packages cobra4
  itself may use (`requests`, `SQLAlchemy`, `PyYAML`). The cobra4 arm
  receives the manual and nothing else about the language.
- **Runs.** A run is one fresh agent on one task. It works in an empty
  directory with the fixtures, may use any `c4` command or `python`, and
  may execute and correct its program up to three times before handing
  it in. The harness then runs the checker.
- **Recorded for each run.** Pass or fail, number of corrections, size
  of the solution in tokens (counted by each language's own lexer,
  comments excluded) and in lines, and for each failure a triage:
  language defect, manual gap, misleading tool message, or model error.
- **Three exams.**
  - *Baseline*, on untouched 0.6.2 with its own manual (`AI_HELPER.md`):
    one run per task and arm.
  - *Mid-term*, after phase 3, with the draft of the new manual: one run
    per task and arm.
  - *Final*, before release, with the final manual: three runs per task
    and arm. A task is solved when at least two of its three runs pass.
    One more cobra4 run per task, with a smaller model, is reported and
    does not count for the gate.
- **Gate for release**, on the final exam.
  1. No failed run is attributable to cobra4 (defect, manual gap or
     misleading message). Each such failure becomes a contract and a fix,
     and the task is run again.
  2. At least eleven of the twelve tasks are solved in the cobra4 arm.
  3. The comparison with Python is published with the release, whatever
     it says. If the cobra4 solutions of the home tasks are not smaller,
     in total tokens, than the Python ones, the builder stops and brings
     that to the owner before release.
- The task checkers and fixtures live in the repository (`evals/`) and
  are ordinary tested code. Running agents is done by the builder during
  development; it is not part of CI. The sample is small, so results are
  read as evidence to triage, not as statistics.
- Tasks are written before the baseline exam and not edited afterwards,
  except to fix a checker bug, which is recorded.

## 8. Method

### 8.1 Cycle for every phase

1. **Plan.** The phase is broken into tasks sized as atomic commits.
2. **Implement.** Subagents work in isolated worktrees, in parallel only
   when their file sets do not overlap. Each task starts from failing
   contracts and ends with the full suite green.
3. **Adversarial review.** A fresh subagent that has not seen the
   implementers' reasoning receives the diff, the relevant part of this
   document and the contracts. Its job is to break the work: programs
   that misbehave, tests that were weakened, platform assumptions,
   unsafe defaults. Every finding comes with a reproduction.
4. **Verify and fix.** The orchestrator reproduces each finding before
   accepting it, then findings are fixed and only the fixes are reviewed
   again. A phase closes after a review round with no confirmed finding
   of medium or higher severity. After three rounds anything left is
   brought to the owner.
5. **Report.** The owner gets a short report: what changed, what the
   reviewers found, what remains, and the fragment count from 6.2.

Decisions that change the language beyond what this document states go
back to the owner.

### 8.2 Phases and exit criteria

| Phase | Content | Exit criteria |
|---|---|---|
| 0. Baseline | Exam tasks, fixtures and checkers; baseline exam on untouched 0.6.2 | Baseline numbers recorded; tasks frozen |
| 1. Cut and safety net | Remove the features in 5.6 from code, grammar, tools, docs, examples, templates, editor grammar and extras, together with their tests; then the CI matrix, the contract runner and the documentation test extractor | No reference to removed features remains; package imports with no optional dependency; what is left of the suite is green on the whole matrix, with no test skipped |
| 2. Core | Syntax, literals, operators, blocks, scoping, strings, checker, error messages, source maps | Every core row of section 5 has passing contracts |
| 3. Runtime constructs | I/O, parallelism, scheduling, events, HTTP serving, workflows, effects, smart dispatch; draft of the manual for 5.2 and 5.3 | Every runtime row has passing contracts; mid-term exam run and triaged |
| 4. Standard library and SQL | The seventeen modules; SQL blocks | Every public function and every SQL row has passing contracts on all platforms |
| 5. Tools | Formatter, test runner, project templates, REPL, language server, Studio, editor extension | Every item of 5.5 has passing contracts; Studio request checks in place; browser pass recorded |
| 6. Manual and documentation | Manual rewritten (6.5); README and site corrected; migration guide; changelog | Fragment count is zero or justified one by one; final exam passes the gate |
| 7. Release preparation | Version, metadata, stability policy, wheel verification, whole-diff review, release checklist for the owner | A reviewer asked to find a documented feature that does not work finds none |

Two defects of 0.6.2 can damage a user's work today: the Studio
request-handling weakness, and `c4 fmt -w`, which can change what a
program computes. Fixes for both are prepared first, on their own branch
from `main`, so the owner can release them as a 0.6.x patch without
waiting for 1.0. For the formatter the patch is only the guard of 5.5:
it refuses to write a result that is not the same program.

## 9. Stability policy from 1.0

- Semantic versioning. A program that is valid under the 1.0 manual stays
  valid, with the same meaning, for every 1.x release.
- Covered: syntax and semantics described in the manual, built-in
  functions, standard library modules, CLI commands with their exit
  codes, and the Python extension point `SmartFn.register`.
- Not covered: the text of generated Python, internal modules, the
  wording of diagnostics (their codes are covered).
- A feature is deprecated with a checker warning for at least one minor
  release before it is removed in a major one.

## 10. Left to the builder

- File layout of tests, contracts and evaluation code.
- Hand-written scanning in front of the Lark lexer where a regular
  expression cannot do the job (SQL blocks, interpolated strings).
- Internal refactors needed to reach the behaviour specified here,
  including how blocks are turned into Python functions and how string
  interpolation is represented in the AST.
- The order of tasks inside a phase and how they are split across
  subagents.
- Wording of diagnostics, as long as each one names the location, the
  problem and the fix.

## 11. Risks

- **Size.** The work is large, and the standard library alone is about
  two hundred functions to prove. Mitigation: the cut comes first, so
  later phases have less to prove; library contracts are written by
  module, in parallel.
- **Exam noise.** Few tasks and non-deterministic agents. Mitigation:
  fixed tasks, triage of every failure, conclusions stated modestly.
- **Platforms not available locally.** Only Windows with Python 3.13 can
  be run by the builder; the rest depends on CI and therefore on the
  branch being published.
- **Formatter and string interpolation.** Both touch the lexer, parser,
  code generator, formatter and language server at once. Mitigation:
  contracts first, and the properties in 6.3.
- **Hidden coupling** between kept and removed code. The local `run`
  lives in the SSH module, the code generator imports the cloud names
  into every program, and the editor tools list removed constructs.
  Mitigation: phase 1 ends with an import test in an environment with no
  optional packages.
- **Statement termination (L2, L3).** It changes the contract between
  lexer and parser that everything else relies on. Mitigation: it is the
  first task of phase 2, with the whole existing suite as a regression
  net.
- **A checker that blocks valid programs.** Errors are now a gate.
  Mitigation: C3, and `--no-check` as a way out.
- **Studio pages.** They are the one part proven by a recorded browser
  pass instead of CI. If that is not acceptable, Studio moves to its own
  package with its own version.

## Appendix A — What 0.6.2 does today

Findings of the two audits (Windows 11, Python 3.13, commit `09a7acb`),
keyed by the rows of section 5. Each was reproduced with a small
program unless marked *reported*. File and line refer to 0.6.2.

### Core language

| Row | 0.6.2 behaviour |
|---|---|
| L1 | A byte-order mark is a syntax error. Non-ASCII source plus any run-time error crashes the traceback printer on Windows (`cli.py:142`). |
| L2 | `x = 1 y = 2 print(x, y)` runs. `yield 1`, `print "x"`, `"a" "b"` and `0xFF` silently become two expressions. |
| L3 | A `{` literal in a compound header (`fn f(opts={}) {`, `if x in {1, 2} {`, `case {"type": t} {`) drops the newlines of the body (`lexer.py:147`). `y = 5` followed by `-y` on the next line becomes `y = 5 - y`. `}` followed by `else` on the next line is rejected. |
| L4 | Integers pass through `float` (`parser.py:796`): `9007199254740993` prints `...992`. Hex, binary and `_` are unsupported; `1e400` is a `NameError`. |
| L5 | Escapes are decoded by sequential replacement (`parser.py:1031`): `"C:\\new"` contains a newline; `\x41` and `\u00e9` stay literal. |
| L6 | Strings are emitted as Python f-strings: `'{"a": 1}'` raises `ValueError` at run time, `"{{x}}"` is inconsistent, a docstring with braces gives no docstring. |
| L7 | `data`, `match`, `on`, `use`, `each`, `every`, `serve`, `sandbox` and `workflow` cannot be variable names. Python keywords (`from`, `with`, `as`) pass the checker and fail as `SyntaxError`. |
| S1 | `(1,)` is `1`. `a, b = 1, 2`, `for k, v in ...`, star unpacking, `a = b = 1` and `return 1, 2` do not parse. |
| S2 | `fn(x: int) = x` emits invalid Python. `c4 run` never evaluates annotations but the output of `c4 build` does (`cli.py:109`). |
| S3 | `-2 ** 2` is `4`; `2 ** 3 ** 2` and `**=` are parse errors (`grammar.lark:245`). |
| S4 | `[::2]`, `[::-1]` and `d[1, 2]` are parse errors. |
| S5 | `1 ?? boom()` calls `boom` (`codegen.py:644`). `d?.get("a")` on a dict raises `TypeError` (`core.py:38`). |
| S6 | `?` escapes as a raw internal exception in call arguments, `case` and `catch` bodies, lambdas and at module level (`codegen.py:363`). `p()?.upper()` is read as `?.`. |
| S7, S9 | `true`, `null`, `let`, `import os` and similar pass the checker with at most a warning and fail at run time. Python and JavaScript forms produce token lists without hints. |
| S10 | `use os.path` binds `os` but the resolver records `path`. `use "./x.c4"` raises `TypeError`. `use pkg.sub` fails for `pkg/sub.c4`. Sibling modules are resolved against the working directory. A sibling `statistics.c4` is shadowed by Python's module. |
| B1 | Statements that are not expressions are dropped from `every`, `on event from` and parallel bodies (`codegen.py:807`), and the checker approves. Multi-statement lambdas fail with an internal error. |
| B3 | `each` as a statement returns from the enclosing function and leaks its variable; as an expression it does neither. |
| B4 | No `global` or `nonlocal`: `count += 1` in an inner function raises `UnboundLocalError`. |
| B8 | `data class P(a: int = 0, b: int)` silently reorders its fields. A mutable default crashes. |
| B9 | A plain `fn` nested in an `async fn` gets `await` emitted; `await` is emitted inside lambdas. |
| C1, C2 | The checker's list of built-in names is hand-written and includes names that do not exist (`fetch`, `http`, `host`). Top-level `return`, nested classes and `raise X from e` pass the checker and fail on load. |
| C3 | False warnings on `ZeroDivisionError`, `super`, `__name__`, names bound by `match`, every workflow task, and plain rebinding; `--strict` therefore rejects valid programs. |
| C6 | With a plugin active, traceback lines are off by one (`cli.py:62`). Imported and standard library `.c4` modules show generated-Python lines (`import_hook.py:99`). The frame filter matches POSIX paths only (`cli.py:157`). |

### Runtime

| Row | 0.6.2 behaviour |
|---|---|
| N1 | Every program imports the SSH, deployment and LLM modules (`runtime/__init__.py`, `codegen.py:33`). |
| IO1, IO2 | `save` rejects `Path` targets and unknown extensions that `read` accepts. Many parallel saves to one file raise `PermissionError` on Windows (`io.py:49`). |
| IO4 | Handlers registered on `save` are never reached (`io.py:432`). Registering over a built-in extension raises at call time. The documented `register(fn=...)` form cannot be written in cobra4, because `fn` is a keyword. |
| IO5 | `sandbox [fs]` allows an HTTP `read`. |
| P1, P3 | A list is joined and split again (`fleet.py:323`), so `run([sys.executable, "-c", ...])` fails on Windows. Local `run` asks for the effect `ssh`. |
| PA2, PA4 | `mode="process"` always fails. `timeout` is per item and is only observed once every item has finished: a 0.5 s timeout raised after 4 s. |
| D1 | Callbacks run only under `c4 serve`; the examples drive the registries by hand. |
| D2 | All schedules share one thread, so a slow one delays the rest. |
| D4, D5 | A handler returning `(401, {}, {"error": "x"})` produces a corrupt response (`schedule.py:283`). Two servers on one port both report success on Windows (`schedule.py:454`). |
| W2 | Keyword arguments named `retries`, `timeout` and `on_failure` are taken from the call (`codegen.py:476`): `task fetch("u", timeout=5)` never passes `timeout` to `fetch`. |
| W3 | Tasks run one at a time. Dependencies are seen only in arguments: `task a.lower()` raises `NameError`. Generated code depends on the hash seed (`codegen.py:527`). |
| E1, E2, E4 | Unknown effect names are accepted. `fn ... with [...]` is not enforced at run time. The allowed set is thread-local (`effects.py:43`): it is lost in parallel loops and shared between asyncio tasks. |
| O1 | Line breaks in values are written raw in key-value output. |
| O2 | `secret("../x")` reads a file outside the secrets directory (`secrets.py:95`). |

### Standard library and SQL

| Row | 0.6.2 behaviour |
|---|---|
| SL3 | `validate.schema` raises `TypeError` instead of `ValidationError`. `data.sum_col` on CSV rows raises `TypeError`. `time.parse_duration("abc")` returns `0.0`. `strings.truncate(s, 2)` returns more than its input. The message of `http.HttpError` cannot be printed on a cp1252 console. |
| Q1, Q2 | `sql { }` is rewritten by a regular expression before parsing (`plugins/builtin/sql.py:28`): `{name}` is spliced into the query text, a block that spans lines fails the checker, and `if use_sql {` is rewritten too. |
| Q3 | With no database configured, a query logs a line and returns `[]`. |

### Tools

| Item | 0.6.2 behaviour |
|---|---|
| `fmt` | `a = (1 + 2) * 3` becomes `a = 1 + 2 * 3`. Comments, `data class`, `async` and `sandbox` blocks are deleted. Its own output (`}` then `else {` on the next line) no longer parses (`tools/fmt.py:303`). |
| `test` | `async fn` tests are never awaited, so a failing one passes (`test_runner.py:230`). `use helper` fails. A path that does not exist exits with 0. |
| `init` | Every template writes test files with literal `{{ }}`, so `c4 test` fails on a fresh project. Files are written in the platform encoding (`cli.py:664`). The daemon template loses statements (B1). |
| `build` | Redirected output is not UTF-8 on Windows (`cli.py:77`). |
| `repl` | Expressions print nothing. One unbalanced line swallows all later input (`tools/repl.py:187`). |
| `run --watch` | Imported modules stay cached; program arguments are dropped (`cli.py:778`). |
| `doc` | Omits data classes; HTML output is not escaped. |
| `lsp` | *Reported.* False errors on files that use a plugin; malformed input stops the server; a failing handler sends no reply. |
| Studio | Weaknesses in request handling and path confinement, described to the owner privately until a patch is released. *Reported:* bad requests drop the connection; saving after opening a file that is not UTF-8 overwrites it with the previous buffer. |
| VS Code | *Reported.* Cannot be packaged from a clean checkout; format on save formats the file on disk and discards unsaved edits. |
| Test suite | On Windows: 508 passed, 9 failed, 5 of them only because of text encoding. |
| Documentation | The scheduled-job example on the first page of the README cannot run. `docs/reference/stdlib.md` names functions that do not exist. The counts of tests, modules and plugins are stale. |

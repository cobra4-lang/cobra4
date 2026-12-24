# Development workflow

A Cobra4 project usually starts with a template, then uses the same
compiler path from the CLI, Studio, tests, and CI.

## Start a project

```bash
c4 init my-service --template http-service
cd my-service
c4 doctor
c4 studio
```

Useful templates:

| Template | Use it for |
|---|---|
| `http-service` | API handlers and `serve` workflows. |
| `etl-pipeline` | `read` / transform / `save` data jobs. |
| `daemon` | `every`, `on event from`, scheduler, and queue work. |

List templates with:

```bash
c4 init --list
```

## Daily loop

```bash
c4 check src/main.c4 --strict
c4 fmt src/main.c4 -w
c4 run src/main.c4
c4 test
```

`c4 fmt` leaves a file that has a comment, and many files without one,
unchanged and exits with status `1`. This includes the `src/main.c4` that
each template creates; see [Formatting](../tooling/cli.md#formatting).

Use `c4 run FILE --watch` while iterating on one entry point. Use
`c4 studio` when you want the project tree, snippets, terminal, graph,
and generated Python/source-map view in one place.

## Inspect generated Python

```bash
c4 build src/main.c4 -o build/main.py
```

Studio shows the same generated Python interactively and highlights the
mapping between Cobra4 source lines and generated Python lines.

## Project file

`cobra4.toml` in the root of the project holds the name and the version of
the project and can select the [secrets backend](../cloud/secrets.md).

```bash
c4 doctor
```

`c4 doctor` checks that the file can be read, names the tables in it that
cobra4 ignores, and lists the optional extras that are installed or missing.

## Daemons and services

For long-running files that contain `every`, `on event from`, or `serve`
handlers:

```bash
c4 serve src/main.c4
```

During development you can still smoke-test the same file with:

```bash
c4 run src/main.c4
c4 check src/main.c4 --strict
```

## CI baseline

A minimal CI job should run:

```bash
c4 doctor
c4 check src/main.c4 --strict
c4 test
```

For libraries, also build the generated Python:

```bash
c4 build src/main.c4 -o build/main.py
```

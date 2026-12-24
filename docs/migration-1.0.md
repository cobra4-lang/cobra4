# Migrating to 1.0

cobra4 1.0 keeps what can be proven to work and removes the rest. This page
lists what was removed, why, and what to do instead.

A program that still uses a removed statement is told so:

```text
error: the `deploy` statement was removed in cobra4 1.0
  --> app.c4:5:1
   |
   5 | deploy api to aws.lambda(region="eu-west-1")
   | ^
help: See docs/migration-1.0.md.
```

`c4 check` finds the removed forms of the language without running the program:

- **Errors**, which also stop `c4 run`: `deploy` statements and `resource`
  blocks, `use` with a file path, `lang use` with a removed plugin, the `host`
  argument of `run`, the `mode` option of `parallel`, and the effects `ssh` and
  `deploy`. The last three stop `c4 run` only in the file given to it: in an
  imported module, or under `c4 test`, nothing is reported before the call fails,
  and a removed effect that nothing needs is not reported at all.
- **Warnings**: a removed built-in name such as `inventory` or `fan_out`.
  `c4 check` accepts the program unless you ask for `--strict`; `c4 run` stops
  with a `NameError` when it reaches the name.

`c4 check` does not look for the rest, which shows only when the program runs:

- An `s3://` target, `save` to a `.parquet` file, and a removed queue kind or
  secret backend stop the program with an error. `read` takes a `.parquet` file
  for text, so it fails on most of them with a `UnicodeDecodeError`.
- A removed module or function, such as `cobra4.runtime.stream` or
  `register_plugin`, stops it with Python's own error about a missing module or name.
- `COBRA4_OTEL_EXPORT` is ignored without a message.

The command line names a removed command as removed. It reports the removed
switches, such as `--no-types`, `--source-map` and `--online`, and the removed
template `agent` as unknown, without saying that they were removed.

The words themselves are free again: a variable may be called `deploy`,
`resource` or `inventory`.

Everything removed is still in the release tagged `v0.6.2`.

## What was removed

The reason is one of these:

- **External service:** it cannot be proven without a real account or machine.
- **Never worked:** it did not do what the documentation said.
- **Duplicate:** it only renamed something that Python or cobra4 already has.
- **Later:** it leaves 1.0 and is planned for a later 1.x release.
- **Unused:** it served only features that were removed.

### In a program

| Removed | Reason | What to do instead |
|---|---|---|
| `deploy NAME to TARGET`, with the adapters `aws`, `gcp`, `azure`, `k8s` and `fly` | External service | Deploy with the provider's own tool, from your build or [with `run`](#remote-commands-and-deployments) |
| `env_from` | External service: it served `deploy` | Set the variables where the program is started, and read them with `os.environ` or [`secret`](cloud/secrets.md) |
| `resource NAME = ...` blocks | External service | Use an infrastructure tool, such as Terraform or the provider's templates |
| `Host`, `inventory`, `fan_out` | External service | Keep the machines in a list and [call `ssh` with `run`](#remote-commands-and-deployments) |
| `run(..., host=...)` | External service | `run` starts local programs; [call `ssh` with it](#remote-commands-and-deployments) |
| The effect `ssh` | External service | `run` needs the effect [`proc`](#effects) |
| The effect `deploy` | External service | Delete the name from the list |
| `parallel(mode=...)` | Never worked: `mode="process"` always failed | [Delete the option](#parallel-loops): loops use threads. For heavy computation use Python's `multiprocessing` from a Python module |
| `use "file.c4"` | Never worked reliably | [Write the module name](#modules) without quotes and without the extension |
| `lang use llm` and `agent` blocks | External service | Call the provider's Python package |
| `lang use graphql` | Never worked as documented | Send the query with an HTTP request, or use a Python package |
| `lang use regex` | Duplicate | [Python's `re`](#regular-expressions) |
| `lang use yaml` | Duplicate | `read` and `save` handle `.yaml` and `.yml` files, with the extra `cobra4[yaml]` |
| `lang use prom` | Duplicate | The Python package `prometheus_client` |
| `cobra4.runtime.stream` | Never worked: its queue source failed, and no statement goes through a stream | [`on event from`](cloud/serve.md) for events, a Python generator for the rest |
| Your own language plugins: `register_plugin`, `list_plugins`, `parse_with_plugins` and packages named `cobra4_lang_NAME` | Later | Write a function; `lang use sql` stays |

### In files, services and settings

| Removed | Reason | What to do instead |
|---|---|---|
| `s3://` targets of `read` and `save` | External service | Use `boto3`; for `read` you can also [register a handler](language/smart-dispatch.md) for `s3` |
| `.parquet` files in `read` and `save` | Never worked as documented | Use `pandas` or `pyarrow`, or save as `.csv` or `.jsonl` |
| The queue kinds `sqs` and `redis`, also in `COBRA4_QUEUE_BACKEND` | External service | The kinds `memory` and `file`, or an object of yours with a `poll` method |
| The secret backends `vault`, `aws-sm` and `gcp-sm`, in `COBRA4_SECRETS_BACKEND` or `[secrets]` | External service | [The backends `env` and `file`](cloud/secrets.md), or `register_backend` from `cobra4.runtime` |
| `COBRA4_OTEL_EXPORT` and `enable_otel` | External service | `log` writes to standard error, for a collector to read |
| The tables `[deps]`, `[lang]`, `[hosts.*]` and `[groups]` of `cobra4.toml` | Unused: they served `c4 deps`, your own language plugins and `inventory` | Delete them: they are ignored, and `c4 doctor` names them |
| The pip extras `aws`, `data`, `ssh`, `llm`, `graphql`, `prom`, `redis`, `vault`, `gcp` and `otel` | Unused | List the packages your project imports in its own requirements. pip only warns about an extra that a version does not provide, so `cobra4[aws]` still installs and `boto3` simply stops arriving |

### On the command line

| Removed | Reason | What to do instead |
|---|---|---|
| `c4 infra` | External service: it applied `resource` blocks | An infrastructure tool |
| `c4 plugin` | External service (`add`, `remove`) and later (`list`) | Nothing to do: `sql` is built in |
| `c4 deps` | Duplicate | `pip` with a requirements file |
| `c4 bench` | Duplicate: it measured the compiler, not your program | Python's `timeit` or `cProfile` |
| `c4 idle` | Duplicate | `c4 studio` |
| `c4 build --source-map` | Never worked as documented | Nothing to do: error reports show the lines of the `.c4` file by themselves |
| `--no-types`, `--no-undefined`, `--no-shadowing` and `--no-dispatch` of `c4 check` | Duplicate | Delete the switch: warnings do not make `c4 check` fail unless you ask for `--strict` |
| `c4 doctor --online` | External service | `c4 doctor` checks the local installation |
| The `agent` template of `c4 init` | External service | The templates `http-service`, `etl-pipeline` and `daemon` |

## Examples

### Remote commands and deployments

Before:

```text
hosts = inventory("prod")
results = fan_out("uptime", hosts)
```

After, with the `ssh` program of your system:

```cobra4
hosts = ["web1.example.com", "web2.example.com"]
results = each h in hosts in parallel(workers=10) {
    run(["ssh", h, "uptime"])
}
```

Any other tool, such as the one that deploys to your provider, starts the same
way. The result says whether it worked:

```cobra4
done = run(["kubectl", "apply", "-f", "app.yaml"], timeout=300)
if not done.ok { raise RuntimeError(done.stderr) }
```

### Effects

`run` starts a local program, so the effect it needs is `proc`:

```cobra4
fn restart(service) with [proc, log] {
    log("restart", service=service)
    return run(["systemctl", "restart", service])
}
```

### Parallel loops

Before, `in parallel(mode="process")`; after:

```cobra4
squares = each n in range(10) in parallel(workers=4) { n * n }
print(squares[3])
```

```output
9
```

### Modules

For a file `helpers.c4` in the same directory, `use "helpers.c4"` becomes
`use helpers`. This works when the program is started with
`python -m cobra4.cli run`; the installed `c4` command does not yet look for
modules in the working directory. A Python module is written the same way:

```cobra4
use json
print(json.dumps({"ready": True}))
```

```output
{"ready": true}
```

### Regular expressions

```cobra4
use re
found = re.search(r"[0-9]+", "order 42")
print(found.group())
```

```output
42
```

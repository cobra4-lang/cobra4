"""No file of the project refers to a feature that cobra4 1.0 removed.

``docs/rfc/0004-road-to-1.0.md``, section 5.6, lists what was removed. The words
of those features are searched for in every file, so that a sentence, a table, a
snippet or an extra does not come back or stay behind. The few files whose job is
to name removed things are listed in ``ALLOWED``, each with its reason.

Many of the words are ordinary ones as well: a program may have a variable called
``deploy``, and Studio has a ``--host``. Each pattern of ``VOCABULARY`` therefore
comes with a text it must find and one it must leave alone.
"""

from __future__ import annotations

import os
import re
import subprocess
from collections import Counter
from pathlib import Path
from typing import NamedTuple

import pytest

from cobra4 import removed
from cobra4.parser import ParseError, parse
from cobra4.plugins import preprocess

ROOT = Path(__file__).resolve().parent.parent

# Top-level modules that only removed features imported. ``google`` is the
# namespace package of the Google Cloud clients. ``test_minimal_install.py``
# imports this list, so that the names stand in one place.
REMOVED_PACKAGES = (
    "anthropic",
    "boto3",
    "google",
    "graphql",
    "hvac",
    "opentelemetry",
    "pandas",
    "paramiko",
    "prometheus_client",
    "pyarrow",
    "redis",
)

# ---------- Where the words may stand ----------

# A name that ends with "/" stands for everything below that folder.
ALLOWED = {
    "CHANGELOG.md": "the history of the releases that had the features",
    "docs/rfc/": "design records: they explain what was built and what was removed",
    "docs/migration-1.0.md": "tells users of an earlier version what to do instead",
    "cobra4/removed.py": "the table behind the errors about removed forms",
    "tests/contract/removed/": "contracts: programs with a removed form are refused",
    "tests/test_removed_constructs.py": "tests that removed forms are refused by name",
    "tests/test_removed_backends.py": "tests that removed backends are unknown",
    "tests/test_plugins_kept.py": "tests that only the SQL plugin is left",
    "evals/results/baseline-0.6.2/": "recorded solutions, written for that version",
    "tests/test_no_removed_features.py": "this test",
}

# ---------- The words ----------


class Word(NamedTuple):
    """One pattern, with a text it must match and one it must not match."""

    pattern: str
    found: str
    left_alone: str


# A blank in a pattern matches any run of white space, a line end included, so a
# form that is broken over two lines of prose is found too.
VOCABULARY = {
    # Statements, blocks and the words of the grammar.
    "deploy statement": Word(
        r"\bdeploy (?:\w+|\.\.\.) to (?:(?:target|TARGET|k8s|fly)\b|\w+\.\w|\.\.\.)",
        'deploy api to aws.lambda(region="eu-west-1")',
        "Then deploy it to production, or deploy the program to a server.",
    ),
    "deploy tooling": Word(
        r"(?i:\bdeploy (?:adapters?|blocks?|builders?|targets?|scripts?)\b)"
        r"|\b(?:register_adapter|list_adapters|DeployTarget|deploy_registry)\b",
        "about: Language reference, smart dispatch, LSP, deploy adapters.",
        "to = 1\nresource = 2\ndeploy = 3\nprint(to + resource + deploy)",
    ),
    "deploy in a list of features": Word(
        # Without a comma, an assignment to a variable of this name is no list.
        r"\b(?:secrets|serve|time)`?(?:,\s*`?deploy\b|\s+`?deploy\b(?!\s*=))"
        r"(?! \w+ to)",
        "runtime/  # smart, io, concurrency, secrets, deploy, http, queues",
        "uses: actions/deploy-pages@v4",
    ),
    "deploy as a word of the language": Word(
        # The sample table of ``tests/contract/test_rows.py`` has a made-up row
        # for it, with an identifier (X1) that no real table uses.
        r"`deploy`(?!\s*\|\s*X\d)",
        "`deploy` is a dry run by default",
        "| `deploy` | X1 |",
    ),
    "deploy section": Word(
        r"(?m)^#{2,}.*\b[Dd]eploy\b",
        "### 3.9 Serve / Deploy",
        "  deploy:\n    runs-on: ubuntu-latest",
    ),
    "keyword list with removed words": Word(
        r"\bfrom to parallel\b|\btask resource\b",
        "use as where every on event from to parallel",
        "use as where every on event from parallel",
    ),
    "resource block": Word(
        r"\bresource \w+\s*=\s*(?:\w+\.\w|\.\.\.|\w+\s*\{)|`resource`"
        r"|\bdeclare_resource\b",
        "resource bucket = aws.s3 {",
        "resource = 2\ndeploy = 3",
    ),
    "infrastructure as code": Word(
        r"\bIaC\b|\bc4 infra\b|\bruntime[./]infra|\b_?infra_(?:aws|k8s)\b",
        "c4 infra plan ./infra.c4",
        '- "0003 — Infra-as-code": rfc/0003-infra-as-code.md',
    ),
    "env_from": Word(
        r'\benv_from\b|\benv from "',
        'env from ".env"',
        "Read them from the environment: env, from the shell.",
    ),
    "agent block": Word(
        r"\bagent \w+\(|`agent`|--template agent\b|\bLLM agents?\b|\bagent blocks?\b",
        "agent customer_support(query: str) -> str with [http, log] {",
        "# Local Claude/AI agent notes — never commit",
    ),
    "use with a path": Word(
        r"""(?m)^\s*use ["']|\buse ["'](?:\.|[^"'\s]+\.c4)""",
        'use "./mylib"                        # path-style (rare)',
        "// '\"use strict\"' is JavaScript, and `use json` names a module",
    ),
    # Remote execution.
    "fleet": Word(
        r"(?i)fleet",
        "Runtime (smart dispatch, fleet, secrets, deploy)",
        "Runtime (smart dispatch, secrets)",
    ),
    "Host object": Word(
        r"\bHost\(|\b[Rr]emote hosts?\b|\badd_host\b|\bcopy_to_host\b"
        # The bare name in prose or as a type, but not the header of a request.
        r"|`Host`(?! (?:(?:request )?header|value))|(?:\w:|->)\s*Host\b(?! header)",
        'Host(extra={"host_key_policy": "auto"})',
        'c4 studio [--host HOST]; headers["Host"]; host = url.hostname',
    ),
    "inventory": Word(
        r"\binventory\(|`inventory`|\bhost inventory\b|\binventory \+",
        'hosts = inventory("prod")',
        'inventory = [item]  # written to "inventory.json"',
    ),
    "fan_out": Word(
        r"\bfan_out\b",
        'fan_out("uptime", hosts)',
        "Scheduled job + parallel fan-out",
    ),
    "remote run": Word(
        # The call may take several lines. ``app.run`` belongs to web frameworks.
        r"(?<!app\.)\brun\([^()]*(?:\([^()]*\)[^()]*)*\bhost\s*=",
        'results = each h in hosts in parallel { run("df -h", host=h) }',
        'run("uptime"); serve(host="127.0.0.1", port=0)',
    ),
    "SSH": Word(
        r"(?i)\bssh\b|\bparamiko\b|\bcobra4_ssh\w*",
        "`shell=False` by default, paramiko `RejectPolicy`, SSH host keys",
        "`shell=False` by default",
    ),
    # Agents, metrics, GraphQL and the other plugins.
    "LLM runtime": Word(
        r"\bllm\b|_llm_run\b|(?i:\banthropic\b)|\b(?:Anthropic|Mock|LLM)Provider\b"
        r"|\bset_provider\b|\bAgentError\b",
        "pip install cobra4[llm]",
        "If you let an LLM write cobra4 code, point it at the guide.",
    ),
    "GraphQL": Word(r"(?i)graphql", "graphql-core -> GraphQL syntax", "a graph view"),
    "Prometheus": Word(
        r"(?i)\bprom\b|prometheus|\bmetric (?:counter|gauge|histogram)\b",
        "lang use prom",
        "a prompt, a promise and a metric",
    ),
    "removed plugin": Word(
        # ``yaml`` is also an extra: "`sql`, `yaml` and `dev`" lists the extras.
        r"(?m)\blang use (?:regex|yaml)\b"
        r"|\bsql`?(?:,| /) `?(?:regex|yaml)\b(?!`?,? and `?dev\b)"
        r"|\b[Pp]lugins?`?\s*[:(][^\n]*\byaml\b"
        r'''|"sql", "regex"|^\| `(?:regex|yaml)`|[=`]\s*re"''',
        "Language plugin (sql / regex / yaml / new)",
        "The extras are `yaml`, `sql` and `dev`; `lang use sql` needs `sql`.",
    ),
    "plugin API": Word(
        r"\b(?:register_plugin|list_plugins|parse_with_plugins)\b"
        r"|\bcobra4[-_]lang[-_]\w|\bpublic `?LanguagePlugin\b|\bLanguagePlugin`? API\b",
        "`sql`, `regex`, `yaml` (and a public `LanguagePlugin` API)",
        "from cobra4.plugins.api import LanguagePlugin; cobra4-lang.github.io",
    ),
    "stream module": Word(
        r"\bruntime[./]stream\b|\bfrom_queue\(|\bfrom_async\(|\btumbling\b",
        "use cobra4.runtime.stream as s",
        "observe.set_stream(buffer); on event from queue(name)",
    ),
    # Clouds, stores and services.
    "S3": Word(
        r"""\bs3\b|(?<!row\s)(?<!["'])\bS3\b(?!["'])""",
        'read("s3://bucket/data.csv")  # an S3 bucket',
        "#: row S3\nassert rows == ('S3',)",
    ),
    "cloud provider": Word(
        r"(?i)\baws\b|\bgcp\b|\bboto3\b|\bk8s\b|\bkubernetes\b|\bgoogle[-.]cloud\b"
        r"|\bsecretmanager\b|\bazure\.\w+\(|\bcobra4_lambda_role\b",
        "`COBRA4_SECRETS_BACKEND` is `env`, `file`, `aws-sm` or `gcp-sm`",
        "Sign in with an account of the Azure DevOps organisation.",
    ),
    "cloud function": Word(
        r"\bLambda (?:deploy|function|handler)s?\b",
        "When a Lambda handler starts",
        "Lambda: an inline function, `N.Lambda` in the syntax tree",
    ),
    "queue service": Word(
        r"(?i)\bsqs\w*|\bredis(?!play|trib)\w*|\bcobra4_redis_url\b",
        "Backend via `COBRA4_QUEUE_BACKEND` (memory/file/sqs/redis).",
        "Backend via `COBRA4_QUEUE_BACKEND` (memory/file).",
    ),
    "secret service": Word(
        r"(?i)\bvault\b|\bhvac\b|\bvault_\w+",
        'backend = "vault"',
        'backend = "file"',
    ),
    "Parquet": Word(
        r"(?i)parquet|\bpyarrow\b|(?<!use\s)\bpandas\b(?!/polars)",
        'data = ["pandas>=2.1", "pyarrow>=15.0"]',
        "For heavy lifting use pandas/polars directly, via `use pandas`.",
    ),
    "OpenTelemetry": Word(
        r"(?i)\botel\b|\bcobra4_otel\w*|opentelemetry|\botlp\b|\benable_otel\b",
        "`COBRA4_OTEL_EXPORT=1`: forward log records to OTel",
        "`COBRA4_LOG_FORMAT=json`: one JSON object for each line",
    ),
    "dry-run switch": Word(
        r"\bCOBRA4_DEPLOY\w*",
        "`COBRA4_DEPLOY_DRY_RUN=0`",
        "`COBRA4_TRACE_DISPATCH=1`",
    ),
    # Options, commands, switches and settings.
    "removed effect": Word(
        r"\b(?:with|sandbox)\s*\[[^\]\n]*\b(?:ssh|deploy)\b|`\[(?:ssh|deploy)\]`",
        "fn restart(service) with [deploy, log] {",
        "fn restart(service) with [proc, log] { deploy = 1 }",
    ),
    "process pool": Word(
        r"\bparallel\([^)\n]*\bmode\s*=|\bmode\s*=\s*[\"']process[\"']|(?i:process pool)",
        'each i in big_list in parallel(mode="process") { compute(i) }',
        'each i in big_list in parallel(workers=4) { open(i, mode="w") }',
    ),
    "removed command": Word(
        r"\b(?:c4|cobra4) (?:infra|plugin|deps|bench|idle)\b",
        "c4 deps add requests --version 2.31.0",
        "c4 studio; cobra4.idle; python scripts/bench.py; the deps of a task",
    ),
    "removed switch": Word(
        r"--source-map\b|--online\b|--no-(?:types|undefined|shadowing|dispatch)\b",
        "c4 build src/main.c4 -o build/main.py --source-map",
        "c4 studio --no-browser shows the source-map view",
    ),
    "removed project setting": Word(
        # After a name the brackets are an index. After "=" the two words that
        # are common names of variables stand in a list.
        r"(?<!\w)\[(?:deps|groups)\]|\[hosts\."
        r"|(?<!\w)(?<!=)(?<!=\s)\[(?:hosts|lang)\]",
        '[deps]\nrequests = "2.31.0"',
        '[secrets]\nbackend = "file"\n# and in a program: names[lang]',
    ),
    "removed extra": Word(
        # ``.[name]`` installs the extra from a checkout; ``\.[a-z]`` is a regular
        # expression.
        r"(?:\bcobra4|(?<![\w.\])\\])\.(?=\[\s*[A-Za-z]))"
        r"\[(?!\s*(?:yaml|sql|dev)(?:\s*,\s*(?:yaml|sql|dev))*\s*\])",
        "pip install cobra4[data,yaml]",
        'pip install "cobra4[yaml,sql]"',
    ),
    "removed module of the package": Word(
        r"\bruntime[./](?:deploy|llm|prom)\b" r"|\bbuiltin[./](?:llm|prom|regex|yaml)\b"
        # Names imported from the package, on one line or between parentheses.
        r"|\bruntime import (?:\([^)]*|[^\n]*)\b(?:Host|deploy|env_from|fan_out"
        r"|fleet|graphql|infra|inventory|llm|prom|stream)\b"
        r"|\bbuiltin import (?:\([^)]*|[^\n]*)\b(?:graphql|llm|prom|regex|yaml)\b"
        r"|\b(?:docs/)?(?:plugins/authoring|cloud/deploy)\b|code_reviewer\b",
        "use cobra4.runtime.deploy as d",
        "from cobra4.plugins.builtin import sql",
    ),
}

# A program is judged by the parser, which refuses the removed statements by name.
# These patterns are for a program that it refuses: the error names the first
# removed form only, and what stands behind a syntax error is not reached at all.
# They are wide, because the file needs a look anyway.
_GAP = r"[^\S\n]+"
PROGRAM_FORMS = {
    "deploy statement in a program": Word(
        # Any expression on one line may stand between the two words.
        rf"(?<![\w.])deploy{_GAP}(?!(?:and|if|in|is|not|or)\b)"
        r"[^\W\d][^\n]*?(?:[^\S\n]|[)\]])to\b",
        "deploy a.b(1)[2] to 'prod'",
        "deploy = 3\ndeploy if to else 1",
    ),
    "resource block in a program": Word(
        rf"(?<![\w.])resource{_GAP}\w+\s*=(?!=)",
        "resource bucket = make { }",
        "resource = 2\nresource == bucket",
    ),
}

# The tools of the language keep its words in lists: what an editor completes, what
# a grammar colours. There a removed word has nothing around it that the patterns
# above could tell from ordinary text, so these look for the list. They are for the
# files of the product only; elsewhere such a list may be about anything.
PRODUCT = ("cobra4/", "editor/")


def _in_a_word_list(name: str) -> str:
    """Return a pattern for ``name`` as an item of an alternation or of a list."""
    quote = "[\"']"
    # The word may have a blank behind it, as the completions of the REPL do.
    item = rf"{quote}{name}\s*{quote}"
    # A key of a mapping is no item, and neither is the value behind a key.
    not_a_key = r"(?!\s*:)"
    not_a_value = r"(?<!:)(?<!:\s)"
    return "|".join(
        (
            # Between the bars of a regular expression, or at one of its ends.
            rf"(?<=[|(^\"'])\b{name}(?=\|)",
            rf"(?<=\|){name}(?=[|)$\\\"'])",
            # Before another string, but not as the first argument of a call.
            rf"(?<!\w\(){not_a_value}{item}\s*,\s*{quote}",
            # Behind another string.
            rf"{quote}\s*,\s*{item}{not_a_key}",
            # First or alone between brackets that are not an index.
            rf"(?<![\w)\]])\[\s*{item}\s*[,\]]",
            rf"\{{\s*{item}\s*[,}}]",
        )
    )


# The words that make a list one of keywords, and what may stand between one of
# them and ``to``: more words of the alternation, or more strings of the list.
_REMOVED_KEYWORD = r"(?:deploy|resource|agent|inventory|fan_out|fleet)\b"
_MORE_WORDS = r"(?:[\w?]+\|)*"
_MORE_STRINGS = r"""(?:["'][^"'\n]*["']\s*,\s*)*["']"""

PRODUCT_FORMS = {
    **{
        f"`{name}` in a list of words": Word(
            _in_a_word_list(name),
            f'keywords = [\n    "serve ",\n    "{name} ",\n]',
            f'{name} = f({name}) | {name}\nd["{name}"] = d.get("{name}", "")\n'
            f'e = {{"a": "b", "{name}": 1, "kind": "{name}", "c": 2}}',
        )
        for name in ("deploy", "resource", "agent", "inventory", "fan_out", "fleet")
    },
    # An ordinary word, unless its list has one that only the language had. When
    # that one comes first, the line reported is that of the other word.
    "`to` in a list of words": Word(
        rf"\bto\|{_MORE_WORDS}{_REMOVED_KEYWORD}"
        rf"|\b{_REMOVED_KEYWORD}\|{_MORE_WORDS}to\b"
        rf"""|["']to\s*["']\s*,\s*{_MORE_STRINGS}{_REMOVED_KEYWORD}"""
        rf"""|["']{_REMOVED_KEYWORD}\s*["']\s*,\s*{_MORE_STRINGS}to\b""",
        'names = ["from", "to", "deploy"]',
        'copy("from", "to")\nmessage = ["from", "to", "subject"]',
    ),
    "snippet of a removed statement": Word(
        r"\b(?:deploy|resource) \$(?:\{|\d)",
        '"deploy ${1:name} to ${2:target}"',
        '"each ${1:x} in ${2:deploy} {"',
    ),
}

# The first line of each error about a form that the parser refuses by name.
REMOVAL_SENTENCES = {
    removed.USE_PATH.sentence,
    *(statement.removal.sentence for statement in removed.STATEMENTS.values()),
    *(removal.sentence for removal in removed.PLUGINS.values()),
}


def _compiled(words: dict[str, Word]) -> dict[str, re.Pattern[str]]:
    """Compile the pattern of each word, a blank standing for any white space."""
    return {
        name: re.compile(word.pattern.replace(" ", r"\s+"))
        for name, word in words.items()
    }


PATTERNS = _compiled(VOCABULARY)
PROGRAM_PATTERNS = _compiled(PROGRAM_FORMS)
PRODUCT_PATTERNS = _compiled(PRODUCT_FORMS)

# More forms, for the patterns that join several words: each must be found.
MORE_FORMS = (
    *(f'"{name}>=1.0"' for name in REMOVED_PACKAGES if name != "google"),
    *(f"cobra4[{name}]" for name in ("aws", "data", "ssh", "llm", "graphql", "prom")),
    *(f"cobra4[{name}]" for name in ("redis", "vault", "gcp", "otel")),
    *(f"c4 {name}" for name in ("infra", "plugin", "deps", "bench", "idle")),
    *(f"lang use {name}" for name in ("regex", "yaml", "prom", "graphql", "llm")),
    *(f"--no-{name}" for name in ("types", "undefined", "shadowing", "dispatch")),
    *(f"COBRA4_{name}" for name in ("DEPLOY_DRY_RUN", "LAMBDA_ROLE", "OTEL_EXPORT")),
    *(f"COBRA4_{name}" for name in ("REDIS_URL", "SSH_HOST_KEY_POLICY")),
    *(
        f"cobra4/runtime/{name}.py"
        for name in ("deploy", "fleet", "infra", "infra_aws")
    ),
    *(f"cobra4/runtime/{name}.py" for name in ("graphql", "llm", "prom", "stream")),
    "google-cloud-secret-manager",
    "c4 doctor --online",
    "deploy ... to ...",
    "| `serve`, `deploy` | statements |",
    "resource NAME = ...",
    "sandbox [ssh] {",
    "parse_with_plugins(source)",
    "cobra4_lang_sql",
    "pip install cobra4-lang-sql",
    "examples/06_fleet.c4",
    "examples/11_code_reviewer.c4",
    "rows.parquet",
    "SQSQueue and RedisQueue",
    "the `agent` template",
    "[groups]",
    "[hosts]",
    "`[deps]` in the project file",
    "the `Host` class",
    "fn check(h: Host) = h",
    "fn first(names) -> Host { }",
    "the [lang] table of the project file",
    "from cobra4.runtime import Host",
    "the `deploy` statement",
    "`deploy` is a dry run by default",
    "`log`, `deploy`",
    'run(\n    "df -h",\n    host=h,\n)',
    'run(shlex.join(["df", "-h"]), host=h)',
    'pip install -e ".[data]"',
    'pip install -e ".[dev,data]"',
    "pip install .[dev,data]",
    "from cobra4.runtime import infra",
    "from cobra4.runtime import log, deploy",
    "from cobra4.runtime import (\n    log,\n    stream,\n)",
    "from cobra4.plugins.builtin import sql, prom",
    "plugins: `sql`, `yaml`",
    "redis-server",
    # A table of the project file: in a string of a program, indented, commented
    # out, and without quotes in a sentence.
    *(
        form.format(table)
        for table in ("[deps]", "[groups]", "[hosts]", "[lang]")
        for form in (
            "write_text('{}\\nsix = \"1.17.0\"\\n')",
            "    {}",
            "# {}",
            "Manage runtime dependencies (cobra4.toml {})",
        )
    ),
    "the `sql`, `yaml` plugins",
    "RedisBackend(redis_url)",
    "secrets\ndeploy",
)

# Text about kept things, or ordinary code, that shares words with the removed
# features: no pattern may match it.
KEPT_FORMS = (
    "c4 studio --host HOST --port PORT",
    'headers["Host"] = "127.0.0.1"',
    "Host: 127.0.0.1:8080",
    "The `Host` header of the request must name this computer.",
    "Return the `Host` values that name the address.",
    r"name = /[a-z]+(\.[a-z]+)?/",
    "host = url.hostname\nprint(host)",
    'serve(host="127.0.0.1", port=0)',
    'app.run(debug=True, host="127.0.0.1")',
    'run("uptime")\nserve(host="127.0.0.1")',
    "from cobra4.runtime import log, read, run\n# and then deploy it",
    "We deploy it to production, and a team can deploy to a server.",
    "deploy = 3\nto = deploy",
    "serve\ndeploy = 3",
    '[secrets]\nbackend = "env"',
    "x = [lang]\nall_of_them = [hosts]",
    'pip install -e ".[dev,yaml]"',
    'pip install -e ".[dev, sql]"',
    "The extras are `sql`, `yaml` and `dev`.",
    "Redisplay the page and redistribute the work.",
)

# ---------- The files ----------

# Folders that a test run or a build creates, and the data of git itself. They
# are left out only when the files are not taken from git.
_GENERATED = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "site",
}


def _tracked_files(root: Path) -> list[str] | None:
    """List the files git tracks below ``root``, or None when git cannot tell.

    A copy of the project that is not a checkout has no ``.git``. It may lie
    inside another checkout, so git is asked about the ``.git`` of ``root`` only.
    """
    own_git = root / ".git"
    if not own_git.exists():
        return None
    try:
        done = subprocess.run(
            ["git", f"--git-dir={own_git}", f"--work-tree={root}", "ls-files", "-z"],
            cwd=root,
            capture_output=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    names = done.stdout.decode("utf-8").split("\0")
    # A tracked file may be deleted in the working tree but not yet in git.
    return sorted(name for name in names if name and (root / name).is_file())


def _walked_files(root: Path) -> list[str]:
    """List every file below ``root``, without the generated folders."""
    found = []
    for folder, subfolders, names in os.walk(root):
        subfolders[:] = [
            name
            for name in subfolders
            if name not in _GENERATED and not name.endswith(".egg-info")
        ]
        found += [(Path(folder) / name).relative_to(root).as_posix() for name in names]
    return sorted(found)


def project_files(root: Path) -> list[str]:
    """List the files to search, relative to ``root`` and with ``/``."""
    tracked = _tracked_files(root)
    return _walked_files(root) if tracked is None else tracked


def _allowance(name: str) -> str | None:
    """Return the entry of ``ALLOWED`` that covers the file, if there is one."""
    for entry in ALLOWED:
        if name == entry or (entry.endswith("/") and name.startswith(entry)):
            return entry
    return None


def _refusal(source: str) -> ParseError | None:
    """Return the error of the parser for a program, or None when it accepts it."""
    try:
        # What a language plugin embeds, such as a query, is not cobra4 yet.
        source = preprocess(source).source
    except ValueError:
        # An unknown plugin. The parser names it when it is a removed one.
        pass
    try:
        parse(source)
    except ParseError as error:
        return error
    return None


def references(root: Path, name: str) -> list[str]:
    """Describe every removed word in one file, its own name included."""
    try:
        data = (root / name).read_bytes()
    except FileNotFoundError:
        # A short-lived file of another process, gone since the files were listed.
        return []
    # A picture or another binary file has no words.
    text = "" if b"\0" in data else data.decode("utf-8", errors="replace")
    found = [
        f"{name}: {what}: in the name of the file"
        for what, pattern in PATTERNS.items()
        if pattern.search(name)
    ]
    lines = text.split("\n")
    in_text = PATTERNS
    if name.startswith(PRODUCT):
        in_text = in_text | PRODUCT_PATTERNS
    refusal = _refusal(text.replace("\r\n", "\n")) if name.endswith(".c4") else None
    if refusal is not None:
        in_text = in_text | PROGRAM_PATTERNS
        if refusal.message in REMOVAL_SENTENCES:
            found.append(f"{name}:{refusal.line}: refused: {refusal.message}")
    for what, pattern in in_text.items():
        for match in pattern.finditer(text):
            # A match may begin with the end of the lines before: white space, or
            # the string and the comma in front of an item of a list.
            start = match.end() - len(match[0].lstrip(" \t\r\n\f\v\"',"))
            number = text.count("\n", 0, start) + 1
            found.append(f"{name}:{number}: {what}: {lines[number - 1].strip()[:120]}")
    return found


# ---------- The tests ----------


def test_no_file_refers_to_a_removed_feature() -> None:
    """Every removed word outside the allowed files is a failure."""
    names = project_files(ROOT)
    assert "pyproject.toml" in names and "cobra4/cli.py" in names
    found = [
        line
        for name in names
        if _allowance(name) is None
        for line in references(ROOT, name)
    ]
    counts = Counter(line.partition(":")[0] for line in found)
    summary = [f"{count:4} {name}" for name, count in sorted(counts.items())]
    assert not found, "\n".join(
        [f"{len(found)} references to removed features:", *summary, "", *found]
    )


@pytest.mark.parametrize("entry", ALLOWED)
def test_an_allowed_file_exists(entry: str) -> None:
    """An entry whose files are gone would let a new file name removed things."""
    path = ROOT / entry
    assert path.is_dir() if entry.endswith("/") else path.is_file()


@pytest.mark.parametrize("name", VOCABULARY)
def test_pattern_finds_the_removed_form_and_nothing_else(name: str) -> None:
    """Each pattern still matches its example and spares the ordinary text."""
    word = VOCABULARY[name]
    assert PATTERNS[name].search(word.found)
    assert not PATTERNS[name].search(word.left_alone)


@pytest.mark.parametrize("name", PROGRAM_FORMS)
def test_program_pattern_finds_the_statement_and_nothing_else(name: str) -> None:
    """The patterns for programs have the same two sides."""
    word = PROGRAM_FORMS[name]
    assert PROGRAM_PATTERNS[name].search(word.found)
    assert not PROGRAM_PATTERNS[name].search(word.left_alone)


@pytest.mark.parametrize("name", PRODUCT_FORMS)
def test_product_pattern_finds_the_word_and_nothing_else(name: str) -> None:
    """The patterns for lists of words have the same two sides."""
    word = PRODUCT_FORMS[name]
    assert PRODUCT_PATTERNS[name].search(word.found)
    found = [
        other for other, p in PRODUCT_PATTERNS.items() if p.search(word.left_alone)
    ]
    assert found == []


@pytest.mark.parametrize(
    ("text", "names"),
    [
        # A completion list, its last item without a comma, and a set of one.
        ('["to", "deploy"]', ["`deploy`", "`to`"]),
        ("x = {'resource'}", ["`resource`"]),
        ('w = ("agent", "resource")', ["`resource`", "`agent`"]),
        ('"prefix": ["deploy"],', ["`deploy`"]),
        # The alternation of a grammar, as JSON and as a script write it.
        (
            '"match": "\\\\b(on|to|deploy|resource|agent)\\\\b"',
            ["`deploy`", "`resource`", "`agent`", "`to`"],
        ),
        ("/^(inventory|on|agent)$/", ["`agent`", "`inventory`"]),
        ("(from|to|parallel|serve|deploy)", ["`deploy`", "`to`"]),
        ('["deploy ", "in ", "to "]', ["`deploy`", "`to`"]),
        ("'resource|on'", ["`resource`"]),
        ('"resource ${1:name} = ${2:kind} {"', ["snippet"]),
        ('"deploy $1 to $2"', ["snippet"]),
    ],
)
def test_removed_words_are_found_in_a_file_of_the_product(
    text: str, names: list[str], tmp_path: Path
) -> None:
    """Each word is named, at its line; other files may have such lists."""
    for folder in ("cobra4", "editor", "docs"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "a.json").write_text(f"\n{text}\n", encoding="utf-8")
    for name in ("cobra4/a.json", "editor/a.json"):
        found = references(tmp_path, name)
        assert [line.split(": ")[1].split(" ")[0] for line in found] == names
        assert all(line.startswith(f"{name}:2: ") for line in found)
    assert references(tmp_path, "docs/a.json") == []


@pytest.mark.parametrize("form", MORE_FORMS)
def test_each_removed_form_is_found(form: str) -> None:
    """A word that drops out of a longer pattern is noticed here."""
    assert any(pattern.search(form) for pattern in PATTERNS.values())


@pytest.mark.parametrize("name", VOCABULARY)
def test_ordinary_text_matches_no_pattern_at_all(name: str) -> None:
    """The spared text of one pattern is not caught by another one either."""
    text = VOCABULARY[name].left_alone
    assert [other for other, p in PATTERNS.items() if p.search(text)] == []


@pytest.mark.parametrize("text", KEPT_FORMS)
def test_text_about_kept_things_is_left_alone(text: str) -> None:
    """A pattern that is too wide would forbid a harmless change."""
    assert [name for name, p in PATTERNS.items() if p.search(text)] == []


@pytest.mark.parametrize(
    "statement",
    [
        "deploy api to production",
        "x = 1\n    deploy api to production\n",
        "deploy make(1) to servers.main",
        "if ready { deploy api to production }",
        'resource bucket = "demo"',
        "resource bucket = make { }",
        "if ready { resource bucket = 1 }",
        # Whatever stands on either side of ``to``.
        "deploy api to 'prod'",
        "if ready { deploy api to 'prod' }",
        "deploy api to {region: 1}",
        "deploy api to [a]",
        "deploy api to (x)",
        "deploy api to /x/",
        "deploy api to -x",
        "deploy api to\n prod",
        "deploy a[0] to x",
        "deploy f(g(1)) to x",
        "deploy f(\n  1\n) to x",
        "deploy a.b(1)(2) to x",
        # After an embedded query, which the plugin must translate first.
        "lang use sql\nr = sql { SELECT 1 }\ndeploy f(\n 1\n) to x",
        # Behind a syntax error, where the parser does not get.
        "x = = 1\ndeploy api to 'prod'",
        "x = = 1\ndeploy a.b(1)[2] to {region: 1}",
        "x = = 1\nif ready { resource bucket = 1 }",
    ],
)
def test_removed_statement_is_found_in_a_program(
    statement: str, tmp_path: Path
) -> None:
    """In a program the form counts whatever it names; prose may say the same."""
    (tmp_path / "a.c4").write_text(statement, encoding="utf-8")
    assert references(tmp_path, "a.c4")


@pytest.mark.parametrize(
    "source",
    [
        "deploy = 3\nresource = 2\nto = 1\n",
        "deploy\napi\nto\nresource\nx = 3\n",
        "r = deploy if to else 1\ndeploy in to\n{ deploy or to }\n",
        "resource == x\nresource.name = 1\nfor resource in deploy { to = 1 }\n",
        "# deploy it to production; the resource x = y is text\n",
        "fn deploy(resource) { return resource }\ndeploy(resource=1)\n",
        # Text, not code: a string, a docstring and comments.
        "x = \"deploy api to production\"\ny = 'resource bucket = 1'\n",
        'x = """\ndeploy api to production\nresource bucket = 1\n"""\n',
        'fn f() {\n"""Text.\ndeploy api to production\n"""\nreturn 1 }\n',
        "# deploy api to production\n# resource bucket = 1\nx = 1\n",
        'lang use sql\nr = sql { SELECT 1 }\nx = """\ndeploy api to x\n"""\n',
    ],
)
def test_ordinary_names_in_a_program_are_left_alone(
    source: str, tmp_path: Path
) -> None:
    """The words are free: only the form of the statement is removed."""
    (tmp_path / "a.c4").write_text(source, encoding="utf-8")
    assert references(tmp_path, "a.c4") == []


@pytest.mark.parametrize("target", ["'prod'", "{region: 1}", "\n prod"])
def test_the_parser_names_a_removed_statement(target: str, tmp_path: Path) -> None:
    """The parser's own verdict is reported, not only what a pattern finds."""
    source = f"x = 1\r\ndeploy f(\r\n1\r\n) to {target}\r\n"
    (tmp_path / "a.c4").write_bytes(source.encode("utf-8"))
    assert references(tmp_path, "a.c4") == [
        "a.c4:2: refused: the `deploy` statement was removed in cobra4 1.0"
    ]


def test_a_file_that_has_gone_is_skipped(tmp_path: Path) -> None:
    """Another test may delete a short-lived file after the files were listed."""
    assert references(tmp_path, "gone.txt") == []


def test_words_are_found_in_a_copy_without_git(tmp_path: Path) -> None:
    """Without git the tree is walked, and only generated folders are skipped."""
    for name in ("docs/page.md", "src/a.c4", "src/__pycache__/a.txt", "site/page.md"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("one\n\nlang\n  use prom\n", encoding="utf-8")
    (tmp_path / "picture.bin").write_bytes(b"\0lang use prom")
    assert project_files(tmp_path) == ["docs/page.md", "picture.bin", "src/a.c4"]
    # The number is that of the line where the form begins.
    assert references(tmp_path, "docs/page.md") == [
        "docs/page.md:4: Prometheus: use prom"
    ]
    assert references(tmp_path, "picture.bin") == []


def test_an_unusable_git_folder_does_not_hide_the_files(tmp_path: Path) -> None:
    """When git cannot answer, the tree is walked instead."""
    (tmp_path / ".git").mkdir()
    (tmp_path / "notes.md").write_text("text\n", encoding="utf-8")
    assert project_files(tmp_path) == ["notes.md"]

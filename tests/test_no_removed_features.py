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
        r"\b(?:secrets|serve|time)`?,? `?deploy\b(?! \w+ to)",
        "runtime/  # smart, io, concurrency, secrets, deploy, http, queues",
        "uses: actions/deploy-pages@v4",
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
        r"\bHost\(|\b[Rr]emote hosts?\b|\badd_host\b|\bcopy_to_host\b",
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
        r"\brun\([^()\n]*(?:\([^()\n]*\)[^()\n]*)*\bhost\s*=",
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
        r"(?m)\blang use (?:regex|yaml)\b|\bsql`?(?:,| /) `?(?:regex|yaml)\b"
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
        r"(?i)\bsqs\w*|\bredis\w*|\bcobra4_redis_url\b",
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
        r"(?<!\w)\[(?:deps|groups|lang)\]|\[hosts\.",
        '[deps]\nrequests = "2.31.0"',
        '[secrets]\nbackend = "file"\n# and in a program: names[lang]',
    ),
    "removed extra": Word(
        r"\bcobra4\[(?!(?:yaml|sql|dev)(?:,(?:yaml|sql|dev))*\])",
        "pip install cobra4[data,yaml]",
        'pip install "cobra4[yaml,sql]"',
    ),
    "removed module of the package": Word(
        r"\bruntime[./](?:deploy|llm|prom)\b"
        r"|\bbuiltin[./](?:llm|prom|regex|yaml)\b"
        r"|\b(?:docs/)?(?:plugins/authoring|cloud/deploy)\b|code_reviewer\b",
        "use cobra4.runtime.deploy as d",
        "from cobra4.plugins.builtin import sql",
    ),
}


PATTERNS = {
    name: re.compile(word.pattern.replace(" ", r"\s+"))
    for name, word in VOCABULARY.items()
}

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


def references(root: Path, name: str) -> list[str]:
    """Describe every removed word in one file, its own name included."""
    data = (root / name).read_bytes()
    # A picture or another binary file has no words.
    text = "" if b"\0" in data else data.decode("utf-8", errors="replace")
    found = [
        f"{name}: {what}: in the name of the file"
        for what, pattern in PATTERNS.items()
        if pattern.search(name)
    ]
    lines = text.split("\n")
    for what, pattern in PATTERNS.items():
        for match in pattern.finditer(text):
            # A match may begin with the white space of the lines before.
            start = match.end() - len(match[0].lstrip())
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


@pytest.mark.parametrize("form", MORE_FORMS)
def test_each_removed_form_is_found(form: str) -> None:
    """A word that drops out of a longer pattern is noticed here."""
    assert any(pattern.search(form) for pattern in PATTERNS.values())


@pytest.mark.parametrize("name", VOCABULARY)
def test_ordinary_text_matches_no_pattern_at_all(name: str) -> None:
    """The spared text of one pattern is not caught by another one either."""
    text = VOCABULARY[name].left_alone
    assert [other for other, p in PATTERNS.items() if p.search(text)] == []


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

"""Tests for the runtime backends that cobra4 no longer ships.

Two things are proven for every area of the runtime that lost a backend:

- asking for the removed backend fails with an error that says what is
  available, and never tries to import the package it used to need;
- the backends that stay keep working.

Nothing here can reach the network: imports of the packages the removed
backends used are blocked, even on a machine that has them installed.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import cobra4
from cobra4.runtime import observe, run, schedule, secrets
from cobra4.runtime.concurrency import async_parallel_for, parallel_for
from cobra4.runtime.io import read, save

# Top-level packages the removed backends imported. ``google`` stands for the
# Google Cloud client, which lives in that namespace package.
REMOVED_PACKAGES = frozenset(
    {"boto3", "google", "hvac", "opentelemetry", "pandas", "pyarrow", "redis"}
)


class _ImportBlocker:
    """Import hook that refuses the removed packages and records each attempt."""

    def __init__(self) -> None:
        """Start with no recorded attempt."""
        self.attempts: list[str] = []

    def find_spec(self, fullname: str, path=None, target=None) -> None:
        """Refuse a removed package; leave every other module to Python."""
        if fullname.partition(".")[0] in REMOVED_PACKAGES:
            self.attempts.append(fullname)
            raise ModuleNotFoundError(f"blocked by the test: {fullname}")
        return None


@pytest.fixture
def blocked(monkeypatch: pytest.MonkeyPatch) -> _ImportBlocker:
    """Block the removed packages for one test and return the record."""
    # A module that is already loaded would be served without asking the hook.
    for name in list(sys.modules):
        if name.partition(".")[0] in REMOVED_PACKAGES:
            monkeypatch.delitem(sys.modules, name)
    blocker = _ImportBlocker()
    monkeypatch.setattr(sys, "meta_path", [blocker, *sys.meta_path])
    return blocker


# ---------- read and save ----------


def test_read_of_an_s3_uri_is_an_unknown_target(blocked: _ImportBlocker) -> None:
    """An S3 URI gets the default error of ``read``."""
    with pytest.raises(ValueError, match="don't know how to read"):
        read("s3://bucket/key.json")
    assert blocked.attempts == []
    assert "boto3" not in sys.modules


def test_save_to_an_s3_uri_is_an_unknown_target(blocked: _ImportBlocker) -> None:
    """An S3 URI gets the default error of ``save``."""
    with pytest.raises(ValueError, match="don't know how to save"):
        save({}, "s3://bucket/key.json")
    assert blocked.attempts == []
    assert "boto3" not in sys.modules


@pytest.mark.parametrize("as_type", [str, Path])
def test_save_to_parquet_lists_the_known_extensions(
    blocked: _ImportBlocker, tmp_path: Path, as_type: type
) -> None:
    """Parquet is an unknown extension: the error lists the known ones."""
    target = tmp_path / "x.parquet"
    with pytest.raises(ValueError, match="don't know how to save") as caught:
        save([{"a": 1}], as_type(target))
    for ext in ("csv", "json", "jsonl", "md", "txt", "yaml", "yml"):
        assert f".{ext}" in str(caught.value).replace(",", " ").split()
    assert blocked.attempts == []
    assert not target.exists()


def test_read_of_a_parquet_file_is_a_plain_text_read(
    blocked: _ImportBlocker, tmp_path: Path
) -> None:
    """The extension has no meaning any more, so the file is read as text."""
    target = tmp_path / "x.parquet"
    target.write_text("plain text", encoding="utf-8")
    assert read(str(target)) == "plain text"
    assert blocked.attempts == []
    assert not {"pandas", "pyarrow"} & set(sys.modules)


# Values YAML can hold: the types of JSON, and texts that a reader would take for a
# number, a boolean, nothing or a date if they were saved without quotes.
_YAML_VALUES = {
    "name": "caffè",
    "items": [1, 2.5, True, None],
    "texts": ["1", "yes", "null", "2026-01-31", "a: b", "two\nlines\n"],
    "nested": {"empty": [], "none": {}},
}


@pytest.mark.parametrize(
    ("ext", "value"),
    [
        ("json", {"name": "caffè", "items": [1, 2]}),
        ("jsonl", [{"a": 1}, {"a": 2}]),
        ("csv", [{"a": "1", "b": "x"}, {"a": "2", "b": "y"}]),
        ("txt", "first line\nsecond line: caffè"),
        # A Markdown file is text: only a string comes back as it was.
        ("md", "# Title\n\n- first\n- second: caffè\n"),
        # Both spellings of the extension have their own handlers.
        ("yaml", _YAML_VALUES),
        ("yml", _YAML_VALUES),
        ("yaml", [{"a": 1}, {"a": 2}]),
        ("yml", "first line\nsecond line: caffè"),
    ],
)
def test_local_formats_round_trip(tmp_path: Path, ext: str, value: object) -> None:
    """The local formats give back the value that was saved."""
    target = str(tmp_path / f"data.{ext}")
    assert save(value, target) == target
    assert read(target) == value


# ---------- queue ----------


@pytest.fixture
def fresh_queues(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give the test its own queue cache and no backend from the environment."""
    monkeypatch.setattr(schedule, "_queues", {})
    monkeypatch.delenv("COBRA4_QUEUE_BACKEND", raising=False)


def _assert_unknown_queue_backend(error: ValueError, kind: str) -> None:
    """Check that the error names the refused kind and the known ones."""
    text = str(error)
    assert f"unknown queue backend '{kind}'" in text
    assert "memory" in text and "file" in text


@pytest.mark.parametrize("kind", ["sqs", "redis"])
def test_removed_queue_kinds_are_unknown(
    blocked: _ImportBlocker, fresh_queues: None, kind: str
) -> None:
    """``kind=`` refuses a removed backend and names the known ones."""
    with pytest.raises(ValueError) as caught:
        schedule.queue("q", kind=kind)
    _assert_unknown_queue_backend(caught.value, kind)
    assert blocked.attempts == []


@pytest.mark.parametrize("kind", ["sqs", "redis"])
def test_removed_queue_kinds_are_unknown_in_the_environment(
    blocked: _ImportBlocker,
    fresh_queues: None,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
) -> None:
    """``COBRA4_QUEUE_BACKEND`` follows the same rule as ``kind=``."""
    monkeypatch.setenv("COBRA4_QUEUE_BACKEND", kind)
    with pytest.raises(ValueError) as caught:
        schedule.queue("q")
    _assert_unknown_queue_backend(caught.value, kind)
    assert blocked.attempts == []


def test_removed_queue_kind_is_refused_for_a_name_in_use(fresh_queues: None) -> None:
    """An existing queue of that name does not hide the wrong kind."""
    schedule.queue("q")
    with pytest.raises(ValueError) as caught:
        schedule.queue("q", kind="sqs")
    _assert_unknown_queue_backend(caught.value, "sqs")


def test_memory_queue_round_trip(fresh_queues: None) -> None:
    """The default queue lives in memory and is shared by name."""
    schedule.queue("q").put({"n": 1})
    q = schedule.queue("q")
    assert isinstance(q, schedule.InMemoryQueue)
    assert list(q.poll(timeout=1)) == [{"n": 1}]


@pytest.mark.parametrize("from_environment", [False, True])
def test_file_queue_round_trip(
    fresh_queues: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    from_environment: bool,
) -> None:
    """A file queue keeps its events on disk, in order, until they are read."""
    monkeypatch.setenv("COBRA4_FILE_QUEUE_DIR", str(tmp_path))
    if from_environment:
        monkeypatch.setenv("COBRA4_QUEUE_BACKEND", "file")
        q = schedule.queue("jobs")
    else:
        q = schedule.queue("jobs", kind="file")
    q.put({"n": 1})
    q.put({"n": 2})
    assert len(list((tmp_path / "jobs").glob("*.json"))) == 2
    assert list(q.poll(timeout=1)) == [{"n": 1}]
    assert list(q.poll(timeout=1)) == [{"n": 2}]
    assert list((tmp_path / "jobs").iterdir()) == []


# ---------- secret ----------


@pytest.fixture
def default_secrets(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Select no backend: neither in the process, the environment nor a file."""
    monkeypatch.setattr(secrets, "_active_backend", None)
    monkeypatch.delenv("COBRA4_SECRETS_BACKEND", raising=False)
    # The project file is searched from the current directory upwards.
    monkeypatch.chdir(tmp_path)


@pytest.mark.parametrize("backend", ["vault", "aws", "gcp", "aws-sm", "gcp-sm"])
def test_removed_secret_backends_are_unknown(
    blocked: _ImportBlocker,
    default_secrets: None,
    monkeypatch: pytest.MonkeyPatch,
    backend: str,
) -> None:
    """Selecting a removed backend fails and names the known ones."""
    monkeypatch.setenv("COBRA4_SECRETS_BACKEND", backend)
    with pytest.raises(ValueError) as caught:
        secrets.secret("X")
    text = str(caught.value)
    assert f"unknown secrets backend '{backend}'" in text
    assert "env" in text and "file" in text
    assert blocked.attempts == []


def test_use_backend_refuses_a_removed_backend(default_secrets: None) -> None:
    """Selecting a backend from code follows the same rule."""
    with pytest.raises(ValueError, match="unknown secrets backend 'vault'"):
        secrets.use_backend("vault")


def test_secret_from_the_environment(
    default_secrets: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without any selection a secret comes from the environment."""
    monkeypatch.setenv("COBRA4_SECRET_DB_PASSWORD", "from-env")
    assert secrets.secret("db/password") == "from-env"


def test_secret_from_a_directory(
    default_secrets: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The file backend reads one file per secret from its directory."""
    (tmp_path / "db").mkdir()
    (tmp_path / "db" / "password").write_text("from-file\n", encoding="utf-8")
    monkeypatch.setenv("COBRA4_SECRETS_DIR", str(tmp_path))
    monkeypatch.setenv("COBRA4_SECRETS_BACKEND", "file")
    assert secrets.secret("db/password") == "from-file"
    with pytest.raises(secrets.SecretNotFound):
        secrets.secret("db/missing")


# ---------- log ----------

# Runs in its own interpreter, because ``log`` binds the real standard error
# when it is imported. Prints the attempted OpenTelemetry imports as JSON.
_LOG_PROGRAM = """
import json, sys

attempts = []

class Recorder:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.partition(".")[0] == "opentelemetry":
            attempts.append(fullname)
            raise ModuleNotFoundError(fullname)

sys.meta_path.insert(0, Recorder())

from cobra4.runtime import log

log("x")
print(json.dumps(attempts))
"""


def test_log_ignores_the_opentelemetry_switch() -> None:
    """``COBRA4_OTEL_EXPORT=1`` changes nothing: one line on standard error."""
    env = {k: v for k, v in os.environ.items() if k != "COBRA4_LOG_FORMAT"}
    env["COBRA4_OTEL_EXPORT"] = "1"
    # The child must import the same cobra4 as this process.
    root = str(Path(cobra4.__file__).resolve().parent.parent)
    env["PYTHONPATH"] = os.pathsep.join(
        p for p in (root, env.get("PYTHONPATH", "")) if p
    )
    done = subprocess.run(
        [sys.executable, "-c", _LOG_PROGRAM],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    [line] = done.stderr.splitlines()
    assert line.endswith("level=info msg=x")
    assert json.loads(done.stdout) == []
    assert not hasattr(observe, "enable_otel")


# ---------- run ----------


def test_run_takes_no_host() -> None:
    """Commands run on this machine only: there is no `host` to give."""
    # The call is refused before the program is looked up, so any name will do.
    with pytest.raises(TypeError, match="host"):
        run("program", host="web1")


# ---------- parallel loops ----------


@pytest.mark.parametrize("mode", ["process", "thread"])
def test_parallel_for_takes_no_mode(mode: str) -> None:
    """``mode`` is not an option any more, whatever its value."""
    # One worker, so that no version of the function would start a process.
    with pytest.raises(TypeError, match="mode"):
        parallel_for([1], lambda x: x, workers=1, mode=mode)


def test_async_parallel_for_takes_no_mode() -> None:
    """The variant for async functions refuses ``mode`` too."""
    with pytest.raises(TypeError, match="mode"):
        asyncio.run(async_parallel_for([1], lambda x: x, mode="process"))


def test_parallel_loops_keep_the_input_order() -> None:
    """Both variants still run every item and keep the results in order."""
    expected = [n * n for n in range(20)]
    assert parallel_for(range(20), lambda x: x * x, workers=4) == expected
    result = asyncio.run(async_parallel_for(range(20), lambda x: x * x, workers=4))
    assert result == expected

"""M3 tests: local commands and secrets."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

from cobra4.runtime import process, secrets

# ---------- Commands ----------


def test_run_local(monkeypatch):
    """`run` starts a program of this machine and returns its output and status."""
    # The one program that is surely here is the running interpreter. It is
    # found through PATH by its file name, because its folder may have a space.
    folder, name = os.path.split(sys.executable)
    search_path = os.environ.get("PATH", os.defpath)
    monkeypatch.setenv("PATH", folder + os.pathsep + search_path)
    result = process.run(f"{name} -c print(6*7)")
    assert result.ok, result.stderr
    assert result.returncode == 0
    assert result.stdout.strip() == "42"


@pytest.mark.parametrize(
    "argument",
    [
        "a b",
        "it's",
        "x' --flag",
        "a & b",
        'a"b',
        "C:\\temp dir\\new\\",
        "\\\\server\\share",
        "",
        "$HOME %PATH% *",
    ],
)
def test_run_hands_each_element_of_a_list_to_the_program(tmp_path, argument):
    """An element is one argument, exactly as written, whatever it contains."""
    script = tmp_path / "show args.py"
    script.write_text(
        "import json, sys\nprint(json.dumps(sys.argv[1:]))\n", encoding="utf-8"
    )
    # The interpreter is named by its full path, which has backslashes on Windows.
    result = process.run([sys.executable, str(script), "first", argument, "last"])
    assert result.ok, result.stderr
    assert json.loads(result.stdout) == ["first", argument, "last"]


def test_run_with_a_list_takes_values_that_are_not_strings(tmp_path):
    """A number or a path is given to the program as its text."""
    script = tmp_path / "show.py"
    script.write_text("import sys\nprint(sys.argv[1:])\n", encoding="utf-8")
    result = process.run([sys.executable, script, 3])
    assert result.ok, result.stderr
    assert result.stdout.strip() == "['3']"


def test_result_of_a_list_holds_the_command_as_text():
    """The text is for people, so it shows where an argument starts and ends."""
    result = process.run([sys.executable, "-c", "print(1)"])
    assert result.stdout.strip() == "1"
    assert isinstance(result.cmd, str)
    assert result.cmd.endswith("-c 'print(1)'")


# ---------- Secrets ----------


def test_secrets_env_backend():
    secrets.reset_for_tests()
    os.environ["COBRA4_SECRETS_BACKEND"] = "env"
    os.environ["COBRA4_SECRET_DB_PASSWORD"] = "supersecret"
    try:
        assert secrets.secret("db/password") == "supersecret"
    finally:
        del os.environ["COBRA4_SECRETS_BACKEND"]
        del os.environ["COBRA4_SECRET_DB_PASSWORD"]


def test_secrets_env_missing_raises():
    secrets.reset_for_tests()
    os.environ["COBRA4_SECRETS_BACKEND"] = "env"
    try:
        with pytest.raises(secrets.SecretNotFound):
            secrets.secret("nope/missing")
    finally:
        del os.environ["COBRA4_SECRETS_BACKEND"]


def test_secrets_file_backend():
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "db"))
        Path(d, "db", "password").write_text("from-file\n", encoding="utf-8")
        secrets.reset_for_tests()
        os.environ["COBRA4_SECRETS_BACKEND"] = "file"
        os.environ["COBRA4_SECRETS_DIR"] = d
        try:
            assert secrets.secret("db/password") == "from-file"
        finally:
            del os.environ["COBRA4_SECRETS_BACKEND"]
            del os.environ["COBRA4_SECRETS_DIR"]


def test_secrets_custom_backend():
    secrets.register_backend("test", lambda p: f"test:{p}")
    secrets.use_backend("test")
    try:
        assert secrets.secret("anything") == "test:anything"
    finally:
        secrets.reset_for_tests()

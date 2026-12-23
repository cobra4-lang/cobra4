"""What is left of the language plugins: SQL blocks, and nothing else.

``lang use sql`` still turns on ``sql { }`` blocks. Every other name is an
error, no package outside cobra4 is looked up, and neither the ``cobra4.plugins``
module nor the command line offers a way to add or list plugins.
"""

from __future__ import annotations

import ast
import sys

import pytest

import cobra4.plugins
from cobra4 import cli
from cobra4.plugins import preprocess


def test_sql_block_becomes_one_call_and_keeps_its_placeholder(tmp_path):
    """The block is one ``sql_run`` call; ``:name`` stays in the text as written."""
    source = tmp_path / "report.c4"
    source.write_text(
        "lang use sql\n\n"
        "rows = sql { SELECT name FROM users WHERE age >= :min_age }\n",
        encoding="utf-8",
    )
    code, _source_map = cli._compile_file(source)

    calls = [
        node
        for node in ast.walk(ast.parse(code))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "sql_run"
    ]
    assert len(calls) == 1
    # One constant string, the same text as in the block.
    (query,) = calls[0].args
    assert isinstance(query, ast.Constant)
    assert query.value == "SELECT name FROM users WHERE age >= :min_age"


@pytest.mark.parametrize("name", ["graphql", "llm", "prom", "regex", "yaml"])
def test_removed_plugin_is_unknown(name):
    """A directive for a removed plugin stops the compiler."""
    with pytest.raises(ValueError, match=f"unknown language plugin '{name}'"):
        preprocess(f"lang use {name}\nx = 1\n")


def test_installed_package_is_not_taken_for_a_plugin(tmp_path, monkeypatch):
    """A source file cannot make the compiler import a package by its name."""
    package = tmp_path / "cobra4_lang_outsider.py"
    package.write_text('"""Must never be imported."""\n', encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    with pytest.raises(ValueError, match="unknown language plugin 'outsider'"):
        preprocess("lang use outsider\nx = 1\n")
    assert "cobra4_lang_outsider" not in sys.modules


@pytest.mark.parametrize(
    "name", ["register_plugin", "list_plugins", "parse_with_plugins"]
)
def test_public_plugin_api_is_gone(name):
    """Neither the package nor its list of public names has the old API."""
    assert not hasattr(cobra4.plugins, name)
    assert cobra4.plugins.__all__ == ["preprocess", "preserve_plugin_constructs"]


def test_plugin_command_is_gone(capsys):
    """``c4 plugin list`` is a usage error, like any unknown command."""
    with pytest.raises(SystemExit) as info:
        cli.main(["plugin", "list"])
    assert info.value.code == 2
    assert "invalid choice: 'plugin'" in capsys.readouterr().err


def test_doctor_does_not_go_online(capsys):
    """``c4 doctor`` has no switch that contacts a server."""
    with pytest.raises(SystemExit) as info:
        cli.main(["doctor", "--online"])
    assert info.value.code == 2
    assert "--online" in capsys.readouterr().err

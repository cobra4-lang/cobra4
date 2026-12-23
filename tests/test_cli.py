"""CLI smoke tests."""

from __future__ import annotations

import os
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from cobra4 import cli

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _run_cli(*args: str, cwd: str | None = None) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-m", "cobra4.cli", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_cli_version():
    p = _run_cli("--version")
    assert p.returncode == 0
    assert "cobra4" in p.stdout


def test_cli_build_to_stdout():
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "x.c4"
        src.write_text("x = 1\n", encoding="utf-8")
        p = _run_cli("build", str(src), cwd=d)
        assert p.returncode == 0
        assert "x = 1" in p.stdout


def test_cli_check_ok():
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "x.c4"
        src.write_text("x = 1\nfn f() { return x }\n", encoding="utf-8")
        p = _run_cli("check", str(src), cwd=d)
        assert p.returncode == 0


def test_cli_check_parse_error():
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "x.c4"
        src.write_text("fn f(\n", encoding="utf-8")  # truncated
        p = _run_cli("check", str(src), cwd=d)
        assert p.returncode != 0
        assert "error" in p.stderr.lower()


def test_cli_check_unknown_plugin_reports_clean_error():
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "x.c4"
        src.write_text("lang use nope\nx = 1\n", encoding="utf-8")
        p = _run_cli("check", str(src), cwd=d)
        assert p.returncode == 2
        assert "unknown language plugin 'nope'" in p.stderr
        assert "Traceback" not in p.stderr


def test_cli_run_unknown_plugin_reports_clean_error():
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "x.c4"
        src.write_text("lang use nope\nx = 1\n", encoding="utf-8")
        p = _run_cli("run", str(src), cwd=d)
        assert p.returncode == 2
        assert "unknown language plugin 'nope'" in p.stderr
        assert "Traceback" not in p.stderr


def test_cli_doc_unknown_plugin_reports_clean_error():
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "x.c4"
        src.write_text("lang use nope\nfn f() = 1\n", encoding="utf-8")
        p = _run_cli("doc", str(src), cwd=d)
        assert p.returncode == 2
        assert "unknown language plugin 'nope'" in p.stderr
        assert "Traceback" not in p.stderr


def test_cli_run_simple():
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "x.c4"
        src.write_text('print("hello cobra4")\n', encoding="utf-8")
        p = _run_cli("run", str(src), cwd=d)
        assert p.returncode == 0
        assert "hello cobra4" in p.stdout


def test_cli_run_resets_and_forwards_argv():
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "x.c4"
        src.write_text(
            "use sys\n"
            'print(sys.argv[0].endswith("x.c4"))\n'
            'print("|".join(sys.argv[1:]))\n',
            encoding="utf-8",
        )
        p = _run_cli("run", str(src), "--", "--name", "ada", "pos", cwd=d)
        assert p.returncode == 0
        assert p.stdout.splitlines() == ["True", "--name|ada|pos"]


def test_cli_fmt_validates():
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "x.c4"
        src.write_text("x = 1   \n", encoding="utf-8")  # trailing spaces
        p = _run_cli("fmt", str(src), cwd=d)
        assert p.returncode == 0
        assert "x = 1\n" in p.stdout


def test_cli_doctor_human_output():
    p = _run_cli("doctor")
    assert p.returncode == 0
    assert "cobra4 doctor" in p.stdout
    assert "[ok] python:" in p.stdout
    assert "[ok] compiler:" in p.stdout
    assert "[ok] stdlib:" in p.stdout


def test_cli_doctor_json_output():
    p = _run_cli("doctor", "--json")
    assert p.returncode == 0
    payload = json.loads(p.stdout)
    assert payload["ok"] is True
    names = {check["name"] for check in payload["checks"]}
    assert {"python", "cobra4", "compiler", "stdlib"}.issubset(names)


@pytest.mark.parametrize(
    "argv",
    [
        ["infra"],
        ["plugin", "list"],
        ["deps", "list"],
        ["bench"],
        ["idle"],
        ["build", "x.c4", "--source-map"],
        ["check", "x.c4", "--no-types"],
        ["doctor", "--online"],
    ],
    ids=" ".join,
)
def test_removed_commands_and_switches_exit_with_status_2(
    argv, tmp_path, monkeypatch, capsys
):
    """A removed command or switch is refused by name and nothing runs."""
    # In this process, so that Studio cannot start if `idle` ever comes back.
    monkeypatch.setattr("cobra4.idle.serve", lambda **_options: 0)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "x.c4").write_text("x = 1\n", encoding="utf-8")
    try:
        status = cli.main(argv)
    except SystemExit as stopped:
        status = stopped.code
    assert status == 2
    # The removed word is the switch when there is one, else the command.
    removed = argv[-1] if argv[-1].startswith("--") else argv[0]
    assert removed in capsys.readouterr().err

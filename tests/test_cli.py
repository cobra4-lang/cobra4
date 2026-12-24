"""CLI smoke tests."""

from __future__ import annotations

import os
import json
import subprocess
import sys
import tempfile
from pathlib import Path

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


# ---------- c4 doctor and cobra4.toml ----------


def _doctor_on_project(config: str, folder: Path, monkeypatch, capsys):
    """Run ``c4 doctor`` next to a ``cobra4.toml`` with the given text.

    Returns the exit status and what the report says about the file, as pairs of
    a status and a text.
    """
    (folder / "cobra4.toml").write_text(config, encoding="utf-8")
    monkeypatch.chdir(folder)
    status = cli.main(["doctor", "--json"])
    checks = json.loads(capsys.readouterr().out)["checks"]
    return status, [
        (check["status"], check["detail"])
        for check in checks
        if check["name"] == "cobra4.toml"
    ]


def test_doctor_accepts_a_project_file_it_knows(tmp_path, monkeypatch, capsys):
    """The two tables that have a meaning are not mentioned."""
    config = '[project]\nname = "demo"\n\n[secrets]\nbackend = "env"\n'
    result = _doctor_on_project(config, tmp_path, monkeypatch, capsys)
    assert result == (0, [("ok", "valid TOML")])


def test_doctor_names_what_it_ignores_in_a_project_file(tmp_path, monkeypatch, capsys):
    """Ignored parts are named once each, and they are no failure."""
    config = (
        'title = "demo"\n[project]\nname = "demo"\n'
        "[tool.one]\na = 1\n[tool.two]\n[[rule]]\n[[rule]]\n"
    )
    status, lines = _doctor_on_project(config, tmp_path, monkeypatch, capsys)
    assert status == 0
    assert lines == [
        ("ok", "valid TOML"),
        (
            "warn",
            "ignored: title, [tool], [rule]; "
            "only [project] and [secrets] have a meaning",
        ),
    ]


def test_doctor_fails_on_a_broken_project_file(tmp_path, monkeypatch, capsys):
    """A file that is not TOML is the one finding about it, with the reason."""
    status, lines = _doctor_on_project("[project\n", tmp_path, monkeypatch, capsys)
    assert status == 1
    [(outcome, detail)] = lines
    assert outcome == "fail"
    assert detail.startswith("TOMLDecodeError: ")

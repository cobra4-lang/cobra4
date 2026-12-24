"""Tests of the size of a solution."""

import shutil

import pytest

from evals.harness.measure import Size, measure


def test_measure_python_ignores_comments_and_blank_lines(tmp_path):
    f = tmp_path / "solution.py"
    f.write_text("# c\n\nx = 1  # t\nprint(x)\n", encoding="utf-8")
    assert measure(f, "python") == Size(tokens=7, lines=2)
    # An interpolated string is one token, whatever the interpreter version.
    f.write_text("x = f'a{b}c{f\"{d}\"}'\n", encoding="utf-8")
    assert measure(f, "python") == Size(tokens=3, lines=1)
    f.write_text("x = (\n", encoding="utf-8")
    assert measure(f, "python") == Size(tokens=None, lines=1)
    assert measure(tmp_path / "missing.py", "python") == Size(tokens=None, lines=0)


def test_measure_cobra4_uses_the_lexer_of_the_checkout(
    tmp_path, monkeypatch, cobra4_export
):
    f = tmp_path / "solution.c4"
    f.write_text("# c\n\nx = 1  # t\nprint(x)\n", encoding="utf-8")
    monkeypatch.delenv("EXAM_C4_HOME", raising=False)
    assert measure(f, "cobra4") == Size(tokens=None, lines=2)
    monkeypatch.setenv("EXAM_C4_HOME", str(cobra4_export))
    assert measure(f, "cobra4") == Size(tokens=7, lines=2)
    f.write_text("x = `\n", encoding="utf-8")
    assert measure(f, "cobra4") == Size(tokens=None, lines=1)
    # A checkout without a lexer is a set-up mistake, not a bad solution. The
    # checkout holds a package all the same: Python would otherwise go on to a
    # cobra4 that is installed on this machine, and use the lexer of that one.
    checkout = tmp_path / "checkout"
    (checkout / "cobra4").mkdir(parents=True)
    (checkout / "cobra4" / "__init__.py").write_text("", encoding="utf-8")
    monkeypatch.setenv("EXAM_C4_HOME", str(checkout))
    with pytest.raises(RuntimeError, match="EXAM_C4_HOME"):
        measure(f, "cobra4")


def test_broken_lexer_is_not_a_bad_solution(tmp_path, monkeypatch, cobra4_export):
    home = tmp_path / "home"
    shutil.copytree(cobra4_export, home)
    (home / "cobra4" / "grammar.lark").write_text("start: missing", encoding="utf-8")
    monkeypatch.setenv("EXAM_C4_HOME", str(home))
    f = tmp_path / "solution.c4"
    f.write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="EXAM_C4_HOME"):
        measure(f, "cobra4")

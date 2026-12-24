"""Tests for the on-disk caches of compiled ``.c4`` modules.

Two loaders keep compiled code next to the source: the one for the standard
library and the import hook for user modules. A cached file is only valid for
the compiler that wrote it, so both store a fingerprint of the compiler. The
tests check the fingerprint itself, then that each loader rebuilds a cache it
cannot use and never lets a bad cache stop a program.
"""

from __future__ import annotations

import ast
import importlib
import importlib.util
import marshal
import os
import random
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import cobra4
import cobra4.stdlib
from cobra4 import cache_key, import_hook

_REPO_ROOT = Path(__file__).resolve().parent.parent

# Length of the header both caches share: magic, fingerprint, mtime, size.
_HEADER_SIZE = 8 + 32 + 8 + 8


class _Probe:
    """One small ``.c4`` module that a chosen loader can load repeatedly."""

    def __init__(self, fullname: str, source: Path) -> None:
        self.fullname = fullname
        self.source = source
        self.cache = source.parent / "__pycache__" / f"{source.stem}.cobra4.pyc"

    def forget(self) -> None:
        """Drop the module from the process, as if it was never imported."""
        sys.modules.pop(self.fullname, None)
        parent, _, child = self.fullname.rpartition(".")
        if parent:
            vars(sys.modules[parent]).pop(child, None)

    def load(self) -> int:
        """Import the module from scratch and return its ``answer()``."""
        self.forget()
        importlib.invalidate_caches()
        return importlib.import_module(self.fullname).answer()


@pytest.fixture(params=["stdlib", "import_hook"])
def probe(request, tmp_path, monkeypatch):
    """A probe module for each of the two loaders, in a private directory."""
    yield from _make_probe(request.param, tmp_path, monkeypatch)


@pytest.fixture
def stdlib_probe(tmp_path, monkeypatch):
    """A probe module loaded by the standard library loader."""
    yield from _make_probe("stdlib", tmp_path, monkeypatch)


@pytest.fixture
def hook_probe(tmp_path, monkeypatch):
    """A probe module loaded by the import hook for user modules."""
    yield from _make_probe("import_hook", tmp_path, monkeypatch)


def _make_probe(kind: str, tmp_path: Path, monkeypatch):
    """Write the probe source where the loader ``kind`` looks for modules."""
    # Without this a caller's PYTHONDONTWRITEBYTECODE would turn the caches off.
    monkeypatch.setattr(sys, "dont_write_bytecode", False)
    name = "cache_key_probe"
    source = tmp_path / f"{name}.c4"
    source.write_text("fn answer() {\n    return 42\n}\n", encoding="utf-8")
    if kind == "stdlib":
        # The real standard library directory is shared with other tests.
        monkeypatch.setattr(cobra4.stdlib, "_STDLIB_DIR", tmp_path)
        made = _Probe(f"cobra4.stdlib.{name}", source)
    else:
        import_hook.install()
        monkeypatch.syspath_prepend(str(tmp_path))
        made = _Probe(name, source)
    yield made
    made.forget()


# ---------- the fingerprint ----------


def test_fingerprint_is_stable_across_processes():
    """Two processes on the same tree agree, whatever their hash seed is."""
    values = []
    for seed in ("1", "2"):
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "from cobra4 import cache_key;"
                "print(cache_key.compiler_fingerprint().hex())",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=_REPO_ROOT,
            env={**os.environ, "PYTHONHASHSEED": seed},
            timeout=50,
        )
        assert proc.returncode == 0, proc.stderr
        values.append(proc.stdout.strip())
    assert values[0] == values[1]
    assert len(bytes.fromhex(values[0])) == 32


def test_fingerprint_is_computed_once(monkeypatch):
    """Later calls return the first value without reading the files again."""
    first = cache_key.compiler_fingerprint()

    def fail(files):
        """Stand in for the builder and prove that nobody calls it."""
        raise AssertionError("the fingerprint was computed twice")

    monkeypatch.setattr(cache_key, "build_fingerprint", fail)
    assert cache_key.compiler_fingerprint() == first


def test_fingerprint_changes_with_compiler_files(tmp_path):
    """Contents and names count; the order in which files are given does not."""
    one, two = tmp_path / "one.py", tmp_path / "two.lark"
    one.write_bytes(b"a = 1\n")
    two.write_bytes(b"start: x\n")
    files = [("one.py", one), ("two.lark", two)]
    before = cache_key.build_fingerprint(files)
    assert len(before) == 32
    assert cache_key.build_fingerprint(files) == before
    assert cache_key.build_fingerprint(files[::-1]) == before
    assert cache_key.build_fingerprint([("uno.py", one), files[1]]) != before

    one.write_bytes(b"a = 2\n")
    assert cache_key.build_fingerprint(files) != before


def test_fingerprint_changes_with_bytecode_magic(monkeypatch):
    """Bytecode of another Python version cannot be loaded."""
    files = cache_key.compiler_files()
    before = cache_key.build_fingerprint(files)
    monkeypatch.setattr(importlib.util, "MAGIC_NUMBER", b"\x00\x00\r\n")
    assert cache_key.build_fingerprint(files) != before


def test_fingerprint_changes_with_version(monkeypatch):
    """A release counts as another compiler even with the same files."""
    files = cache_key.compiler_files()
    before = cache_key.build_fingerprint(files)
    monkeypatch.setattr(cobra4, "__version__", "0.0.0-other")
    assert cache_key.build_fingerprint(files) != before


def test_fingerprint_changes_with_the_optimisation_level():
    """`-O` leaves out assertions and `-OO` docstrings, so each has its own code."""
    values = set()
    for options in ([], ["-O"], ["-OO"]):
        proc = subprocess.run(
            [
                sys.executable,
                *options,
                "-c",
                "from cobra4 import cache_key;"
                "print(cache_key.compiler_fingerprint().hex())",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=_REPO_ROOT,
            # The variable would give all three processes the same level.
            env={k: v for k, v in os.environ.items() if k != "PYTHONOPTIMIZE"},
            timeout=50,
        )
        assert proc.returncode == 0, proc.stderr
        values.add(proc.stdout.strip())
    assert len(values) == 3


def test_fingerprint_covers_the_compiler_and_nothing_else():
    """The list has the whole compiler and runtime, not library or templates."""
    names = [name for name, _ in cache_key.compiler_files()]
    assert names == sorted(names)
    assert {
        "__init__.py",
        "codegen.py",
        "grammar.lark",
        "plugins/builtin/sql.py",
        "runtime/__init__.py",
    } <= set(names)
    assert not [n for n in names if n.startswith(("stdlib/", "templates/"))]
    assert all(n.endswith((".py", ".lark")) for n in names)


def test_unreadable_compiler_file_does_not_stop_the_import(monkeypatch):
    """Without a real fingerprint, no two processes may share a cache."""

    def refuse(files):
        """Fail the way an unreadable source file does."""
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(cache_key, "build_fingerprint", refuse)
    # The undecorated function computes anew, like another process would.
    compute = cache_key.compiler_fingerprint.__wrapped__
    first, second = compute(), compute()
    assert len(first) == len(second) == 32
    assert first != second


# Run by a process that holds one compiler in memory while the files on disk
# become another one. Arguments: the installed package, the files to put there.
_UPGRADE_WHILE_RUNNING = """
import shutil, sys
import cobra4.codegen, cobra4.lowering, cobra4.parser, cobra4.plugins
import cobra4.runtime
shutil.copytree(sys.argv[2], sys.argv[1], dirs_exist_ok=True)
import upgrade_probe
print(upgrade_probe.answer())
"""


def test_compiler_replaced_while_a_process_runs(tmp_path):
    """Code of the compiler in memory is not stored as code of the new files."""
    new_files = tmp_path / "new" / "cobra4"
    installed = tmp_path / "site" / "cobra4"
    app = tmp_path / "app"
    app.mkdir()
    source = app / "upgrade_probe.c4"
    source.write_text("fn answer() {\n    return 42\n}\n", encoding="utf-8")
    for target in (new_files, installed):
        shutil.copytree(
            Path(cobra4.__file__).parent,
            target,
            ignore=shutil.ignore_patterns("__pycache__"),
        )

    # The installed compiler is an older one: its programs import a runtime
    # name that the new files no longer have.
    codegen = installed / "codegen.py"
    text = codegen.read_text(encoding="utf-8")
    old_text = text.replace("import (\\n", "import (_c4_old_name,\\n", 1)
    assert old_text != text
    codegen.write_text(old_text, encoding="utf-8")
    with open(installed / "runtime" / "__init__.py", "a", encoding="utf-8") as out:
        out.write("\n_c4_old_name = None\n")

    def run(code: str, *args: str) -> str:
        """Run ``code`` with the installed copy and return what it prints."""
        proc = subprocess.run(
            [sys.executable, "-c", code, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=app,
            env={
                **os.environ,
                "PYTHONPATH": os.pathsep.join([str(installed.parent), str(app)]),
                # Empty is the same as not set: the process must write a cache.
                "PYTHONDONTWRITEBYTECODE": "",
            },
            timeout=50,
        )
        assert proc.returncode == 0, proc.stderr
        return proc.stdout.strip()

    assert run(_UPGRADE_WHILE_RUNNING, str(installed), str(new_files)) == "42"
    # The running process did cache its code, and a new one must not take it.
    cached = (app / "__pycache__" / "upgrade_probe.cobra4.pyc").read_bytes()
    assert b"_c4_old_name" in cached
    fresh = (
        "import cobra4, upgrade_probe;print(cobra4.__file__);"
        "print(upgrade_probe.answer())"
    )
    where, answer = run(fresh).splitlines()
    assert Path(where).samefile(installed / "__init__.py")
    assert answer == "42"


# ---------- both caches follow the fingerprint ----------


def _check_rebuilt_for_other_fingerprint(probe: _Probe, monkeypatch) -> None:
    """Load, change the compiler, load again: the cache must be rewritten."""
    old = cache_key.compiler_fingerprint()
    assert probe.load() == 42
    data = probe.cache.read_bytes()
    assert data[8:40] == old

    # Make the cached code behave like code of a compiler whose runtime names
    # are gone: running it at all is an error.
    stale = compile("from cobra4.runtime import _c4_removed_name", "stale", "exec")
    probe.cache.write_bytes(data[:_HEADER_SIZE] + marshal.dumps(stale))
    with pytest.raises(ImportError):
        probe.load()

    new = bytes(reversed(old))
    monkeypatch.setattr(cache_key, "compiler_fingerprint", lambda: new)
    assert probe.load() == 42
    assert probe.cache.read_bytes()[8:40] == new


def test_stdlib_cache_with_other_fingerprint_is_rebuilt(stdlib_probe, monkeypatch):
    """The standard library loader ignores code of another compiler."""
    _check_rebuilt_for_other_fingerprint(stdlib_probe, monkeypatch)


def test_import_hook_cache_with_other_fingerprint_is_rebuilt(hook_probe, monkeypatch):
    """The user module loader ignores code of another compiler."""
    _check_rebuilt_for_other_fingerprint(hook_probe, monkeypatch)


def test_valid_cache_is_used(probe, monkeypatch):
    """With nothing changed, the second load does not parse the source."""
    assert probe.load() == 42

    def fail(*args, **kwargs):
        """Stand in for the parser and prove that nobody calls it."""
        raise AssertionError("parsed again despite a valid cache")

    monkeypatch.setattr("cobra4.parser.parse", fail)
    assert probe.load() == 42


def test_changed_source_is_recompiled(probe):
    """An edit of the source still invalidates the cache."""
    assert probe.load() == 42
    probe.source.write_text("fn answer() {\n    return 1234\n}\n", encoding="utf-8")
    assert probe.load() == 1234


def test_no_cache_is_written_when_python_writes_no_bytecode(probe, monkeypatch):
    """`python -B` and PYTHONDONTWRITEBYTECODE hold for `.c4` modules too."""
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    assert probe.load() == 42
    assert not probe.cache.parent.exists()

    # An outdated cache is neither used nor replaced.
    monkeypatch.setattr(sys, "dont_write_bytecode", False)
    assert probe.load() == 42
    old = probe.cache.read_bytes()
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    probe.source.write_text("fn answer() {\n    return 1234\n}\n", encoding="utf-8")
    assert probe.load() == 1234
    assert probe.cache.read_bytes() == old


def test_existing_cache_is_read_when_python_writes_no_bytecode(probe, monkeypatch):
    """The setting is about writing: as in Python, a valid cache is still used."""
    assert probe.load() == 42

    def fail(*args, **kwargs):
        """Stand in for the parser and prove that nobody calls it."""
        raise AssertionError("parsed again despite a valid cache")

    monkeypatch.setattr("cobra4.parser.parse", fail)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    assert probe.load() == 42


# ---------- a bad cache never stops a program ----------


@pytest.mark.parametrize(
    "damage",
    [
        pytest.param(lambda good: b"", id="empty-file"),
        pytest.param(lambda good: good[:_HEADER_SIZE], id="header-only"),
        pytest.param(
            lambda good: random.Random(4).randbytes(len(good)), id="random-bytes"
        ),
        pytest.param(
            lambda good: good[: _HEADER_SIZE + (len(good) - _HEADER_SIZE) // 2],
            id="truncated-body",
        ),
        pytest.param(
            lambda good: good[:_HEADER_SIZE] + marshal.dumps("text"),
            id="body-is-not-code",
        ),
    ],
)
def test_truncated_or_garbage_cache_is_ignored(probe, damage):
    """The module loads from source and a good cache replaces the bad one."""
    assert probe.load() == 42
    good = probe.cache.read_bytes()
    probe.cache.write_bytes(damage(good))
    assert probe.load() == 42
    assert probe.cache.read_bytes()[:_HEADER_SIZE] == good[:_HEADER_SIZE]
    assert len(probe.cache.read_bytes()) == len(good)


@pytest.mark.parametrize("step", ["mkdir", "open", "replace"])
def test_unwritable_cache_directory_does_not_stop_the_program(probe, monkeypatch, step):
    """No step of writing the cache may fail the import or leave files."""

    def refuse(*args, **kwargs):
        """Fail the way a read-only directory does."""
        raise PermissionError(13, "Permission denied")

    if step == "mkdir":
        monkeypatch.setattr(Path, "mkdir", refuse)
    elif step == "open":
        # Only the cache module sees this name; imports keep the real one.
        monkeypatch.setattr(cache_key, "open", refuse, raising=False)
    else:
        monkeypatch.setattr(os, "replace", refuse)

    assert probe.load() == 42
    assert not probe.cache.exists()
    if probe.cache.parent.exists():
        assert list(probe.cache.parent.iterdir()) == []


# ---------- names the generated code imports ----------


def test_runtime_import_lists_agree():
    """Generated programs and the REPL only import names the runtime exports."""
    from cobra4 import codegen, runtime
    from cobra4.tools import repl

    for text in (codegen._RUNTIME_IMPORT, repl._RUNTIME_BOOT):
        imports = [n for n in ast.parse(text).body if isinstance(n, ast.ImportFrom)]
        assert "cobra4.runtime" in [node.module for node in imports]
        for node in imports:
            module = importlib.import_module(node.module)
            names = [alias.name for alias in node.names]
            assert [n for n in names if not hasattr(module, n)] == []
            if module is runtime:
                assert [n for n in names if n not in runtime.__all__] == []

"""Tests for the runtime effect sandbox.

Static effect declarations (`with [...]`) catch most issues at check
time. The runtime sandbox catches the rest — when call chains cross
untrusted code or dynamic dispatch.
"""

from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from cobra4.runtime.effects import (
    EffectViolation,
    current_allowed,
    check,
    with_effects,
)
from cobra4.runtime import log, save, secret, queue, run

# ---------- runtime API ----------


def test_no_sandbox_means_no_check() -> None:
    """Outside any sandbox, every effect is allowed."""
    assert current_allowed() is None
    check("http")
    check("anything-here")  # passes silently


def test_sandbox_blocks_disallowed_effect() -> None:
    with with_effects("log"):
        check("log")  # OK
        with pytest.raises(EffectViolation, match="'fs'"):
            check("fs")


def test_sandbox_intersects_when_nested() -> None:
    """Nesting cannot elevate — child mask is intersected with parent's."""
    with with_effects("log", "fs"):
        with with_effects("log", "http"):
            assert current_allowed() == frozenset({"log"})
            check("log")
            with pytest.raises(EffectViolation):
                check("http")  # outer didn't allow http
            with pytest.raises(EffectViolation):
                check("fs")  # inner didn't list fs


def test_sandbox_pops_on_exit() -> None:
    assert current_allowed() is None
    with with_effects("log"):
        assert current_allowed() == frozenset({"log"})
    assert current_allowed() is None


def test_sandbox_pops_on_exception() -> None:
    try:
        with with_effects("log"):
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert current_allowed() is None


def test_sandbox_is_thread_local() -> None:
    """Each thread has its own stack — `each ... in parallel` won't
    bleed effects between workers."""
    seen: dict[str, frozenset | None] = {}
    barrier = threading.Barrier(2)

    def worker(name: str, eff: str) -> None:
        with with_effects(eff):
            barrier.wait()
            seen[name] = current_allowed()

    t1 = threading.Thread(target=worker, args=("a", "log"))
    t2 = threading.Thread(target=worker, args=("b", "fs"))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert seen["a"] == frozenset({"log"})
    assert seen["b"] == frozenset({"fs"})


# ---------- builtin enforcement ----------


def test_log_is_blocked_outside_allowed_set() -> None:
    with with_effects("fs"):  # log NOT included
        with pytest.raises(EffectViolation, match="'log'"):
            log("nope")


def test_save_is_blocked_outside_fs(tmp_path: Path) -> None:
    target = tmp_path / "x.json"
    with with_effects("log"):
        with pytest.raises(EffectViolation, match="'fs'"):
            save({"k": 1}, str(target))


def test_queue_is_blocked_outside_time() -> None:
    with with_effects("log"):
        with pytest.raises(EffectViolation, match="'time'"):
            queue("test_blocked")


def test_secret_is_blocked_outside_secret() -> None:
    """`secret()` requires the `secret` effect."""
    with with_effects("log"):
        with pytest.raises(EffectViolation, match="'secret'"):
            secret("does-not-exist")


@pytest.fixture
def python_name(monkeypatch) -> str:
    """The file name of the running interpreter, made reachable through PATH.

    It is the one program every machine that runs the tests has. Its full path
    may contain spaces, which a command given as one string would be split at.
    Child processes inherit the changed PATH.
    """
    folder, name = os.path.split(sys.executable)
    search_path = os.environ.get("PATH", os.defpath)
    monkeypatch.setenv("PATH", folder + os.pathsep + search_path)
    return name


@pytest.fixture
def print_one(python_name: str) -> str:
    """The command line of a program that prints 1, as one string for `run`."""
    return f"{python_name} -c print(1)"


def test_run_is_blocked_outside_proc(print_one: str) -> None:
    """`run` starts a process, so a sandbox without `proc` stops it."""
    with with_effects("fs"):
        with pytest.raises(EffectViolation, match="'proc'"):
            run(print_one)


def test_run_works_inside_proc_sandbox(print_one: str) -> None:
    """The `proc` effect alone is enough to run a local program."""
    with with_effects("proc"):
        result = run(print_one)
    assert result.ok, result.stderr
    assert result.stdout.strip() == "1"


def test_run_takes_no_host(print_one: str) -> None:
    """Commands run on this machine only: there is no `host` to give."""
    with pytest.raises(TypeError, match="host"):
        run(print_one, host="web1")


def test_command_result_has_no_host(print_one: str) -> None:
    """The result describes the command and its outcome, not a machine."""
    result = run(print_one)
    assert not hasattr(result, "host")
    assert {f.name for f in dataclasses.fields(result)} == {
        "cmd",
        "stdout",
        "stderr",
        "returncode",
    }


def test_log_works_inside_log_sandbox() -> None:
    with with_effects("log"):
        log("hi")  # no exception


# ---------- end-to-end via cobra4 source ----------


def _run_c4(tmp_path: Path, src: str) -> tuple[int, str, str]:
    f = tmp_path / "prog.c4"
    f.write_text(src)
    proc = subprocess.run(
        [sys.executable, "-m", "cobra4.cli", "run", str(f)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    return proc.returncode, proc.stdout, proc.stderr


def test_e2e_sandbox_block_compiles_and_runs(tmp_path: Path) -> None:
    src = "sandbox [log] {\n" '    log("inside")\n' "}\n"
    code, _, stderr = _run_c4(tmp_path, src)
    assert code == 0, stderr
    assert "inside" in stderr


def test_e2e_sandbox_violation_can_be_caught(tmp_path: Path) -> None:
    src = (
        "sandbox [log] {\n"
        "    try {\n"
        '        save({"k": 1}, "./x.json")\n'
        "    } catch EffectViolation as e {\n"
        '        log("blocked", err=str(e))\n'
        "    }\n"
        "}\n"
    )
    code, _, stderr = _run_c4(tmp_path, src)
    assert code == 0, stderr
    assert "blocked" in stderr
    # The save MUST NOT have run
    assert not (tmp_path / "x.json").exists()


def test_e2e_run_needs_the_proc_effect(tmp_path: Path, print_one: str) -> None:
    """In a program, `sandbox [fs]` stops `run` and `sandbox [proc]` lets it go."""
    command = json.dumps(print_one)
    src = (
        "sandbox [fs] {\n"
        "    try {\n"
        f"        run({command})\n"
        "    } catch EffectViolation as e {\n"
        '        print("blocked: {e}")\n'
        "    }\n"
        "}\n"
        "sandbox [proc] {\n"
        f"    result = run({command})\n"
        "}\n"
        'print("printed: {result.stdout.strip()}")\n'
    )
    code, stdout, stderr = _run_c4(tmp_path, src)
    assert code == 0, stderr
    assert "blocked: effect 'proc'" in stdout
    assert "printed: 1" in stdout


def test_e2e_outside_sandbox_unrestricted(tmp_path: Path) -> None:
    """Programs that don't use `sandbox` see no behavior change — every
    existing example must still work, no false positives."""
    src = (
        'rows = [{"a": 1}, {"a": 2}]\n'
        'save(rows, "./out.json")\n'
        'log("done", n=len(rows))\n'
    )
    code, _, stderr = _run_c4(tmp_path, src)
    assert code == 0, stderr
    assert (tmp_path / "out.json").exists()

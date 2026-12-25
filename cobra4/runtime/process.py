"""Running programs: the ``run`` smart function and its ``CommandResult``.

``run`` executes a command on this machine. No shell is involved unless the
caller asks for one with ``shell=True``. Inside a sandbox it needs the ``proc``
effect.
"""

from __future__ import annotations

import os
import shlex
import subprocess
from dataclasses import dataclass
from typing import Any

from cobra4.runtime.smart import SmartFn, make_smart


@dataclass
class CommandResult:
    """What a finished command left behind: its output and its exit code."""

    cmd: str
    stdout: str
    stderr: str
    returncode: int

    @property
    def ok(self) -> bool:
        """Whether the command ended with exit code 0."""
        return self.returncode == 0


def _run_local(
    cmd,
    *,
    timeout: float = 60.0,
    shell: bool = False,
) -> CommandResult:
    """Execute a command locally.

    Default semantics (``shell=False``), where no shell reads the command:
        - ``cmd`` is a list → its first element names the program and every
          other element is one argument, handed over exactly as it is. This is
          the form for values that come from outside of the program.
        - ``cmd`` is a string → split into words with ``shlex`` first, so a
          value pasted into it can become several arguments.

    Shell semantics (``shell=True``):
        - ``cmd`` (string) is interpreted by ``/bin/sh`` (or ``cmd.exe`` on
          Windows). Pipes, redirects, glob expansion, env-var substitution
          all work — but the caller is responsible for quoting.
        - ``cmd`` (list) is first joined into one string with the quotes of a
          POSIX shell, which ``cmd.exe`` does not understand.

    Choose ``shell=True`` deliberately when you need shell features.
    Don't pass user-supplied content through it.

    ``CommandResult.cmd`` is always one string. For a list it is made for people
    to read and is not what was executed.
    """
    argv: str | list[str]
    if isinstance(cmd, str):
        cmd_str = cmd
        argv = cmd if shell else shlex.split(cmd, posix=(os.name != "nt"))
    else:
        words = [str(word) for word in cmd]
        cmd_str = shlex.join(words)
        argv = cmd_str if shell else words
    proc = subprocess.run(
        argv,
        shell=shell,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return CommandResult(
        cmd=cmd_str,
        stdout=proc.stdout,
        stderr=proc.stderr,
        returncode=proc.returncode,
    )


def _run_default(
    cmd: Any, *, timeout: float = 60.0, shell: bool = False
) -> CommandResult:
    """Default ``run``: takes a string or a list, whose elements stay as they are."""
    if not isinstance(cmd, list):
        cmd = str(cmd)
    return _run_local(cmd, timeout=timeout, shell=shell)


run: SmartFn = make_smart("run", default=_run_default)
run.required_effect = "proc"

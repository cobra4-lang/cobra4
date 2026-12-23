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

    Default semantics (``shell=False``):
        - ``cmd`` is a list → exec'd directly with no shell.
        - ``cmd`` is a string → split with ``shlex`` and exec'd directly.
        Safe against injection from untrusted ``cmd`` content.

    Shell semantics (``shell=True``):
        - ``cmd`` (string) is interpreted by ``/bin/sh`` (or ``cmd.exe`` on
          Windows). Pipes, redirects, glob expansion, env-var substitution
          all work — but the caller is responsible for quoting.

    Choose ``shell=True`` deliberately when you need shell features.
    Don't pass user-supplied content through it.
    """
    cmd_str = (
        cmd if isinstance(cmd, str) else " ".join(shlex.quote(str(c)) for c in cmd)
    )
    if shell:
        argv = cmd_str
    else:
        argv = (
            cmd
            if isinstance(cmd, list)
            else shlex.split(cmd_str, posix=(os.name != "nt"))
        )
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
    """Default ``run``: takes a string or a list, which is quoted into a string."""
    if isinstance(cmd, list):
        cmd = " ".join(shlex.quote(str(c)) for c in cmd)
    return _run_local(str(cmd), timeout=timeout, shell=shell)


run: SmartFn = make_smart("run", default=_run_default)
run.required_effect = "proc"

"""Running programs: the ``run`` smart function and its ``CommandResult``.

``run`` executes a command on this machine. No shell is involved unless the
caller asks for one with ``shell=True``. A command given with a remote ``Host``
is handed to :mod:`cobra4.runtime.fleet`, which knows how to reach it.
"""

from __future__ import annotations

import os
import shlex
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional

from cobra4.runtime.smart import SmartFn, make_smart

if TYPE_CHECKING:
    from cobra4.runtime.fleet import Host


@dataclass
class CommandResult:
    cmd: str
    host: Host
    stdout: str
    stderr: str
    returncode: int

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def _run_local(
    cmd,
    *,
    host: Optional[Host] = None,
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
    # Imported here because fleet imports this module.
    from cobra4.runtime.fleet import Host

    h = host or Host(name="local", addr="localhost")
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
        host=h,
        stdout=proc.stdout,
        stderr=proc.stderr,
        returncode=proc.returncode,
    )


def _run_default(
    cmd: Any, *, host: Optional[Host] = None, **kwargs: Any
) -> CommandResult:
    """Default ``run``: takes a string command, runs locally."""
    if isinstance(cmd, list):
        cmd = " ".join(shlex.quote(str(c)) for c in cmd)
    if host is None or host.is_local:
        return _run_local(str(cmd), host=host, **kwargs)
    # Imported here because fleet imports this module.
    from cobra4.runtime.fleet import _run_ssh

    return _run_ssh(str(cmd), host=host, **kwargs)


run: SmartFn = make_smart("run", default=_run_default)
run.required_effect = "ssh"

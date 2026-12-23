"""The program under test: run to its end, or left running as a daemon.

Only the command line that starts it depends on its language.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from evals.harness.config import SOLUTION_ENV, python_exe, tested_home
from evals.harness.process_tree import ProcessTree, RunOutcome
from evals.harness.tasks import SOLUTION_FILE

_PROXIES = {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"}

# The packages that the rules of the exam allow besides the standard library.
_IMPORT_PACKAGES = "import requests, sqlalchemy, yaml"
_LOCATE_COBRA4 = "import cobra4.cli; print(cobra4.cli.__file__)"


def _listening(port: int) -> bool:
    """Tell whether something accepts connections on a loopback port."""
    try:
        socket.create_connection(("127.0.0.1", port), timeout=0.25).close()
    except OSError:
        return False
    return True


class Daemon:
    """A solution left running. Use it in a ``with``, or call ``stop``."""

    def __init__(self, tree: ProcessTree | None, reason: str = "") -> None:
        """Wrap a started program; without one, ``reason`` says why."""
        self._tree = tree
        self._outcome = RunOutcome(None, "", reason, 0.0) if tree is None else None

    def __enter__(self) -> Daemon:
        """Return the daemon itself."""
        return self

    def __exit__(self, *_exc: object) -> None:
        """Stop the daemon."""
        self.stop()

    def wait_for_port(self, port: int, timeout: float = 15.0) -> bool:
        """Wait until the daemon listens; give up at once when it has ended."""
        deadline = time.monotonic() + timeout
        while self.alive() and time.monotonic() < deadline:
            if _listening(port):
                return True
            time.sleep(0.05)
        return False

    def alive(self) -> bool:
        """Tell whether the program is still running."""
        return self._outcome is None and self._tree.process.poll() is None

    def stop(self) -> RunOutcome:
        """End the program and all its descendants.

        Stopping twice is harmless. The return code is ``None`` when the
        daemon was running until now, else the code it ended with.
        """
        if self._outcome is None:
            self._outcome = self._tree.finish()
        return self._outcome


@dataclass
class Solution:
    """The program under test, in a directory with the inputs of the task."""

    lang: str
    workdir: Path
    port: int | None
    temporary: bool = False  # whether close() also removes ``workdir``
    _daemons: list[Daemon] = field(default_factory=list, init=False, repr=False)

    def missing(self) -> str | None:
        """Return a message when the solution file does not exist."""
        name = SOLUTION_FILE[self.lang]
        if (self.workdir / name).is_file():
            return None
        return f"{name} was not handed in"

    def run(
        self,
        *args: str,
        env: Mapping[str, str] | None = None,
        timeout: float = 30.0,
    ) -> RunOutcome:
        """Run the program to its end, or end it after ``timeout`` seconds."""
        reason = self.missing()
        if reason:
            return RunOutcome(None, "", reason, 0.0)
        tree = self._launch("run", args, env)
        try:
            tree.wait(timeout)
        finally:
            outcome = tree.finish()
        return outcome

    def start(self, *, env: Mapping[str, str] | None = None) -> Daemon:
        """Start the program and leave it running."""
        reason = self.missing()
        if reason:
            return Daemon(None, reason)
        # A server left by someone else would answer in place of this one.
        if self.port is not None and _listening(self.port):
            raise RuntimeError(f"port {self.port} is already in use")
        daemon = Daemon(self._launch("serve", (), env))
        self._daemons.append(daemon)
        return daemon

    def close(self) -> None:
        """Stop every daemon still running and remove a temporary directory."""
        for daemon in self._daemons:
            daemon.stop()
        if self.temporary:
            # Windows may hold a file for a moment after its owner has ended.
            for _attempt in range(20):
                shutil.rmtree(self.workdir, ignore_errors=True)
                if not self.workdir.exists():
                    break
                time.sleep(0.05)

    def confirm_setup(self) -> None:
        """Make sure that a solution would run on what the exam promises it.

        The settings can look right and still lead elsewhere, or to something
        that cannot be imported. So everything is imported the way ``run``
        does it: the packages a solution may use and, for a cobra4 solution,
        the cobra4 under test, which has to come from the home.
        ``RuntimeError`` otherwise.
        """
        done = self._probe(_IMPORT_PACKAGES, "the packages of the exam")
        if done.returncode != 0:
            raise RuntimeError(
                f"{python_exe()} cannot import the packages that solutions may "
                f"use: {done.stderr}"
            )
        if self.lang != "cobra4":
            return
        home = tested_home()
        done = self._probe(_LOCATE_COBRA4, f"the cobra4 in {home}")
        found = done.stdout.strip()
        if done.returncode == 0 and Path(found).resolve().is_relative_to(home):
            return
        reason = found if done.returncode == 0 else done.stderr
        raise RuntimeError(f"solutions would not run on the cobra4 in {home}: {reason}")

    def _probe(self, code: str, what: str) -> subprocess.CompletedProcess[str]:
        """Run Python ``code`` that imports ``what`` where a solution would run."""
        try:
            return subprocess.run(
                # Like -m, -c searches the current directory first.
                [python_exe(), "-c", code],
                cwd=self.workdir,
                env=self._environment(),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"importing {what} hangs") from exc

    def _environment(self) -> dict[str, str]:
        """Return the environment of the program, without a caller's additions."""
        # Proxy variables exist in both cases, so they are matched in one. The
        # COBRA4_ settings change what a cobra4 program does.
        env = {
            key: value
            for key, value in os.environ.items()
            if key.upper() not in _PROXIES and not key.upper().startswith("COBRA4_")
        }
        env.update(SOLUTION_ENV)
        # The servers of an exam are for this machine only.
        env["COBRA4_HTTP_BIND"] = "127.0.0.1"
        # Only what this solution is given may reach it.
        env.pop("PYTHONPATH", None)
        env.pop("PORT", None)
        if self.lang == "cobra4":
            env["PYTHONPATH"] = str(tested_home())
        if self.port is not None:
            env["PORT"] = str(self.port)
        return env

    def _launch(
        self, verb: str, args: tuple[str, ...], extra: Mapping[str, str] | None
    ) -> ProcessTree:
        """Start the program; ``verb`` is the cobra4 command that runs it."""
        name = SOLUTION_FILE[self.lang]
        if self.lang == "cobra4":
            command = [python_exe(), "-m", "cobra4.cli", verb, name]
            if args:
                # What follows the separator belongs to the program, not to c4.
                command += ["--", *args]
        else:
            command = [python_exe(), name, *args]
        env = {**self._environment(), **(extra or {})}
        return ProcessTree(command, self.workdir, env)

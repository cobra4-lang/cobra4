"""The program under test: run to its end, or left running as a daemon.

Only the command line that starts it depends on its language.
"""

from __future__ import annotations

import os
import shutil
import socket
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from evals.harness.config import SOLUTION_ENV, python_exe, tested_home
from evals.harness.process_tree import ProcessTree, RunOutcome
from evals.harness.tasks import SOLUTION_FILE

_PROXIES = {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"}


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

    def _launch(
        self, verb: str, args: tuple[str, ...], extra: Mapping[str, str] | None
    ) -> ProcessTree:
        """Start the program; ``verb`` is the cobra4 command that runs it."""
        name = SOLUTION_FILE[self.lang]
        # Proxy variables exist in both cases, so they are matched in one.
        env = {k: v for k, v in os.environ.items() if k.upper() not in _PROXIES}
        env.update(SOLUTION_ENV)
        # Only what this solution is given may reach it.
        env.pop("PYTHONPATH", None)
        env.pop("PORT", None)
        if self.lang == "cobra4":
            command = [python_exe(), "-m", "cobra4.cli", verb, name]
            if args:
                # What follows the separator belongs to the program, not to c4.
                command += ["--", *args]
            env["PYTHONPATH"] = str(tested_home())
        else:
            command = [python_exe(), name, *args]
        if self.port is not None:
            env["PORT"] = str(self.port)
        env.update(extra or {})
        return ProcessTree(command, self.workdir, env)

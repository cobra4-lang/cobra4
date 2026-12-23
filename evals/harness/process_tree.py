"""A child process that is ended together with all its descendants."""

from __future__ import annotations

import ctypes
import os
import signal
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_OUTPUT_LIMIT = 10_000_000  # bytes kept of each output stream
_GRACE = 2.0  # seconds a POSIX program has to end after SIGTERM


class _JobLimits(ctypes.Structure):
    """JOBOBJECT_EXTENDED_LIMIT_INFORMATION; only ``flags`` is ever set."""

    _fields_ = [
        ("times", ctypes.c_int64 * 2),
        ("flags", ctypes.c_uint32),
        ("working_set", ctypes.c_size_t * 2),
        ("active_processes", ctypes.c_uint32),
        ("affinity", ctypes.c_size_t),
        ("classes", ctypes.c_uint32 * 2),
        ("io_counters", ctypes.c_uint64 * 6),
        ("memory", ctypes.c_size_t * 4),
    ]


class _JobAccounting(ctypes.Structure):
    """JOBOBJECT_BASIC_ACCOUNTING_INFORMATION; only ``active`` is read."""

    _fields_ = [
        ("times", ctypes.c_int64 * 4),
        ("page_faults", ctypes.c_uint32),
        ("total", ctypes.c_uint32),
        ("active", ctypes.c_uint32),
        ("terminated", ctypes.c_uint32),
    ]


class _JobMembers(ctypes.Structure):
    """JOBOBJECT_BASIC_PROCESS_ID_LIST, with room for many processes."""

    _fields_ = [
        ("assigned", ctypes.c_uint32),
        ("listed", ctypes.c_uint32),
        ("ids", ctypes.c_size_t * 1024),
    ]


class _WindowsJob:
    """A Windows job object: a process and every descendant it ever has.

    Walking the tree by parent id misses a child whose parent has already
    ended. A job does not, and Windows also ends its processes when the
    harness itself dies and its handle is closed.
    """

    _ACCOUNTING, _MEMBERS, _EXTENDED_LIMITS, _KILL_ON_CLOSE = 1, 3, 9, 0x2000
    _SYNCHRONIZE = 0x100000  # the right to wait for a process

    def __init__(self, process: subprocess.Popen) -> None:
        """Take a process created suspended into a new job and let it run."""
        self._api = ctypes.WinDLL("kernel32", use_last_error=True)
        self._api.CreateJobObjectW.restype = ctypes.c_void_p
        self._api.OpenProcess.restype = ctypes.c_void_p
        self._ending: list[ctypes.c_void_p] = []
        self._handle = ctypes.c_void_p(self._api.CreateJobObjectW(None, None))
        limits = _JobLimits(flags=self._KILL_ON_CLOSE)
        handle = ctypes.c_void_p(int(process._handle))
        ready = (
            self._handle
            and self._api.SetInformationJobObject(
                self._handle,
                self._EXTENDED_LIMITS,
                ctypes.byref(limits),
                ctypes.sizeof(limits),
            )
            and self._api.AssignProcessToJobObject(self._handle, handle)
        )
        if not ready:
            error = ctypes.get_last_error()
            self.close()
            raise ctypes.WinError(error)
        if ctypes.WinDLL("ntdll").NtResumeProcess(handle) != 0:
            self.close()
            raise OSError("cannot resume the program under test")

    def active(self) -> bool:
        """Tell whether a process of the job still runs or holds resources.

        The job stops counting a process before its files and ports are
        released. Only then is the process itself signalled, so the ones that
        ``kill`` has ended are asked as well.
        """
        info = _JobAccounting()
        if self._query(self._ACCOUNTING, info) and info.active > 0:
            return True
        return any(self._api.WaitForSingleObject(one, 0) != 0 for one in self._ending)

    def kill(self) -> None:
        """End every process of the job."""
        members = _JobMembers()
        # The answer is usable even when there are more than fit.
        self._query(self._MEMBERS, members)
        for number in members.ids[: members.listed]:
            handle = self._api.OpenProcess(self._SYNCHRONIZE, False, number)
            if handle:  # else it has ended in the meantime
                self._ending.append(ctypes.c_void_p(handle))
        self._api.TerminateJobObject(self._handle, 1)

    def _query(self, kind: int, answer: ctypes.Structure) -> bool:
        """Ask the job for one kind of information."""
        size = ctypes.sizeof(answer)
        done = self._api.QueryInformationJobObject(
            self._handle, kind, ctypes.byref(answer), size, None
        )
        return bool(done)

    def close(self) -> None:
        """Release the handles, which also ends whatever is left."""
        for handle in (*self._ending, self._handle):
            self._api.CloseHandle(handle)
        self._ending.clear()


class _PosixGroup:
    """A POSIX process group, led by a process started in its own session."""

    def __init__(self, process: subprocess.Popen) -> None:
        """Remember the group of ``process``."""
        self._group = process.pid

    def signal(self, number: int) -> bool:
        """Send a signal to the group; tell whether it still has a member."""
        try:
            os.killpg(self._group, number)
        except ProcessLookupError:
            return False
        except PermissionError:  # macOS: only ended members are left
            return False
        return True

    def active(self) -> bool:
        """Tell whether the group still has a member."""
        return self.signal(0)

    def kill(self) -> None:
        """End every process of the group."""
        self.signal(signal.SIGKILL)

    def close(self) -> None:
        """Nothing to release."""


@dataclass(frozen=True)
class RunOutcome:
    """How a program ended.

    ``returncode`` is ``None`` when the harness had to end the program, or
    when there was no program to run.
    """

    returncode: int | None
    stdout: str
    stderr: str
    seconds: float


class ProcessTree:
    """A started program, its descendants and its captured output."""

    def __init__(self, command: list[str], cwd: Path, env: dict[str, str]) -> None:
        """Start ``command``."""
        # Files, not pipes: a forgotten child that holds a pipe open would
        # block the reader after the program itself has ended.
        self._streams = (tempfile.TemporaryFile(), tempfile.TemporaryFile())
        self._started = time.perf_counter()
        options: dict[str, Any] = {"start_new_session": True}
        if os.name == "nt":
            # Suspended, so that it cannot have children outside the job.
            suspended = 0x4
            flags = subprocess.CREATE_NEW_PROCESS_GROUP | suspended
            options = {"creationflags": flags}
        self.process = subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=self._streams[0],
            stderr=self._streams[1],
            **options,
        )
        try:
            tree = _WindowsJob if os.name == "nt" else _PosixGroup
            self._tree: _WindowsJob | _PosixGroup = tree(self.process)
        except BaseException:
            self.process.kill()
            self.process.wait()
            raise

    def wait(self, timeout: float) -> bool:
        """Wait for the program; tell whether it ended by itself."""
        try:
            self.process.wait(timeout)
        except subprocess.TimeoutExpired:
            return False
        return True

    def finish(self) -> RunOutcome:
        """End the whole tree and return the outcome. Call it once."""
        returncode = self.process.poll()
        seconds = time.perf_counter() - self._started
        if returncode is None and isinstance(self._tree, _PosixGroup):
            # Windows has no counterpart that programs commonly handle.
            self._tree.signal(signal.SIGTERM)
            self.wait(_GRACE)
        self._tree.kill()
        self.process.wait()
        # Ending is asynchronous: wait until files and ports are released.
        deadline = time.monotonic() + 5
        while self._tree.active() and time.monotonic() < deadline:
            time.sleep(0.01)
        self._tree.close()
        stdout, stderr = (self._read(stream) for stream in self._streams)
        return RunOutcome(returncode, stdout, stderr, seconds)

    @staticmethod
    def _read(stream: Any) -> str:
        """Return the captured text of a stream and close it."""
        with stream:
            stream.seek(0)
            data = stream.read(_OUTPUT_LIMIT + 1)
        text = data[:_OUTPUT_LIMIT].decode("utf-8", errors="replace")
        if len(data) > _OUTPUT_LIMIT:
            text += f"\n[output cut after {_OUTPUT_LIMIT} bytes]\n"
        return text.replace("\r\n", "\n")

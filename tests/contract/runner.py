"""Read contract files, run them and say in words what did not hold.

A contract is one cobra4 program whose comments state its expected outcome;
README.md in this directory describes the format. The program always runs in a
separate process, as a user would start it, and this module never imports
cobra4: the subprocess finds the package its environment gives it, which is the
source tree on a developer's machine and an installed wheel on the project's
servers.
"""

from __future__ import annotations

import math
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from tests.programs import clean_environment

DEFAULT_TIMEOUT = 20.0

# A directive is "#:", one space, its name and, after one more space, its value.
_DIRECTIVE = re.compile(r"#: ([a-z][a-z-]*)(?: (.*))?")
# The value of "error" and "warning": LINE [CODE] TEXT, the code optional.
_FINDING = re.compile(r"([1-9][0-9]*) +(?:\[([A-Z]+[0-9]+)\](?: +|$))?(.*)")
_ENV = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=(.*)")
_ROW = re.compile(r"[A-Z]+(?::[a-z0-9-]+|[0-9]+)")

# Directives whose value is the block of "#|" lines below them.
_WITH_BLOCK = {"stdin", "file", "stdout"}
# Directives that may appear more than once.
_REPEATABLE = {"env", "file", "stderr-has", "error", "warning"}
_DIRECTIVES = {"row", "check", "args", "exit", "timeout"} | _WITH_BLOCK | _REPEATABLE
# A check contract runs no program, so these would silently mean nothing.
_ONLY_WHEN_RUN = ("args", "stdin", "stdout")

# Where a contract is, relative to the suite: "<area>/<name>.c4".
_PLACE = re.compile(r"([a-z][a-z0-9_-]*)/[a-z][a-z0-9_-]*\.c4")
# Directories that pytest never enters by itself, among the names _PLACE allows.
_SKIPPED_AREAS = {"build", "dist", "node_modules", "venv"}

# Names Windows gives to devices, with or without an extension.
_DEVICES = {"con", "prn", "aux", "nul"}
_DEVICES |= {f"{port}{n}" for port in ("com", "lpt") for n in range(1, 10)}

# How `c4 check` prints a syntax error: the message, then the position.
_SYNTAX_MESSAGE = re.compile(r"error: (.*)")
_SYNTAX_POSITION = re.compile(r"  --> .*:(-?\d+):(-?\d+)")
# How it prints a finding; the identifier and the position may be missing.
_CHECK_FINDING = re.compile(
    r"(ERROR|WARNING) (?:\[([^\]]+)\] )?at (?:(\d+):(\d+)|\?:\?): (.*)"
)

# The last line it prints when it got as far as counting its findings.
_ACCEPTED = re.compile(r".*: OK \((\d+) warning\(s\)\)")
_REFUSED = re.compile(r".*: (\d+) error\(s\), (\d+) warning\(s\)")


class ContractError(ValueError):
    """A contract file that does not follow the format."""


class Cobra4NotUsable(Exception):
    """There is no cobra4 a contract could run; the text says why."""


@dataclass(frozen=True)
class ExpectedDiagnostic:
    """One ``#: error`` or ``#: warning`` line of a contract."""

    severity: str
    line: int
    code: str | None
    text: str

    def __str__(self) -> str:
        """Describe the expectation, for the sentences shown to people."""
        code = f" [{self.code}]" if self.code else ""
        return f"{self.severity} at line {self.line}{code} containing {self.text!r}"


@dataclass(frozen=True)
class Diagnostic:
    """One finding printed by ``c4 check``; unknown parts are ``None``."""

    severity: str
    line: int | None
    column: int | None
    code: str | None
    message: str

    def __str__(self) -> str:
        """Describe the finding, for the sentences shown to people."""
        code = f" [{self.code}]" if self.code else ""
        line = "an unknown line" if self.line is None else f"line {self.line}"
        return f"{self.severity} at {line}{code}: {self.message}"


@dataclass(frozen=True)
class Contract:
    """A parsed contract file: the program and its expected outcome."""

    path: Path
    source: str
    rows: tuple[str, ...]
    check: bool = False
    args: tuple[str, ...] = ()
    env: dict[str, str] = field(default_factory=dict)
    stdin: str | None = None
    files: dict[str, str] = field(default_factory=dict)
    exit_status: int = 0
    stdout: str | None = None
    stderr_has: tuple[str, ...] = ()
    expected: tuple[ExpectedDiagnostic, ...] = ()
    timeout: float = DEFAULT_TIMEOUT


@dataclass(frozen=True)
class Outcome:
    """What happened when a contract was executed.

    ``exit_status`` is ``None`` when the program was stopped because its time
    was over. ``diagnostics`` is filled for check contracts only.
    """

    exit_status: int | None
    stdout: str
    stderr: str
    diagnostics: tuple[Diagnostic, ...] = ()


# ---------- Finding the contracts ----------


def is_contract(relative: Path) -> bool:
    """Tell whether ``relative``, a path below the suite, is where contracts are."""
    match = _PLACE.fullmatch(relative.as_posix())
    return match is not None and match[1] not in _SKIPPED_AREAS


def contract_files(root: Path) -> list[Path]:
    """Return every contract file below ``root``, sorted.

    Collection and the list of covered rows both use this definition. A file
    that looks like a contract but is out of place would never run, so it is a
    ``ContractError`` and not a file to leave out.
    """
    found = [
        path.relative_to(root)
        for path in root.rglob("*")
        if path.name.casefold().endswith(".c4") and path.is_file()
    ]
    misplaced = sorted(path.as_posix() for path in found if not is_contract(path))
    if misplaced:
        raise ContractError(
            f"not a place for a contract: {', '.join(misplaced)}; a contract is "
            "<area>/<name>.c4, both in lower-case letters, digits, '-' and '_' and "
            "starting with a letter, and the area is not one of "
            f"{', '.join(sorted(_SKIPPED_AREAS))}"
        )
    return sorted(root / path for path in found)


# ---------- Reading a contract ----------


@dataclass
class _Directive:
    """A directive as written: its line, name, value and block of lines."""

    line: int
    name: str
    value: str
    block: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        """The block as text; every line of it ends with a line end."""
        return "".join(f"{line}\n" for line in self.block)


def parse_contract(path: Path) -> Contract:
    """Read the contract file ``path``; raise ``ContractError`` on any mistake."""
    path = Path(path)
    try:
        # Bytes, so that a stray carriage return is not hidden; a checkout with
        # Windows line ends is brought back to the text that was committed.
        source = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError as error:
        raise ContractError(f"{path}: not UTF-8 text ({error})") from None

    directives = _read_directives(path, source.removeprefix("\ufeff"))
    by_name: dict[str, list[_Directive]] = {}
    for directive in directives:
        same = by_name.setdefault(directive.name, [])
        if same and directive.name not in _REPEATABLE:
            raise _mistake(path, directive, f"'{directive.name}' is given twice")
        same.append(directive)
    if "row" not in by_name:
        raise ContractError(f"{path}: no '#: row' directive")

    values: dict[str, object] = {}
    for name, given in by_name.items():
        values.update(_interpret(path, name, given))

    # The findings of both severities, in the order they are written.
    expected = tuple(
        _parse_finding(path, d) for d in directives if d.name in ("error", "warning")
    )
    check = "check" in by_name or bool(expected)
    if check:
        for name in _ONLY_WHEN_RUN:
            if name in by_name:
                reason = f"a check contract runs no program, so '{name}' has no meaning"
                raise _mistake(path, by_name[name][0], reason)
    if "error" in by_name and "exit" not in by_name:
        reason = "a contract that expects an error must state its '#: exit'"
        raise _mistake(path, by_name["error"][0], reason)
    if (
        not check
        and values.get("exit_status")
        and not values.get("stdout")
        and not values.get("stderr_has")
    ):
        # Many unrelated failures share a status, and most of them print nothing
        # on standard output, so neither says what failed.
        reason = (
            "a program that fails must state a '#: stdout' that is not empty or a "
            "'#: stderr-has'"
        )
        raise _mistake(path, by_name["exit"][0], reason)
    return Contract(path=path, source=source, check=check, expected=expected, **values)


def _mistake(path: Path, directive: _Directive, reason: str) -> ContractError:
    """Build the error for a mistake in ``directive``."""
    return ContractError(f"{path}:{directive.line}: {reason}")


def _read_directives(path: Path, source: str) -> list[_Directive]:
    """Collect the ``#:`` lines of ``source`` with the ``#|`` lines below them."""
    found: list[_Directive] = []
    # The directive the next "#|" line continues; None after any other line.
    current: _Directive | None = None
    for number, line in enumerate(source.split("\n"), start=1):
        where = f"{path}:{number}"
        if line.startswith("#:"):
            match = _DIRECTIVE.fullmatch(line)
            if match is None:
                raise ContractError(f"{where}: malformed directive {line!r}")
            name, value = match[1], (match[2] or "")
            if name not in _DIRECTIVES:
                raise ContractError(f"{where}: unknown directive '{name}'")
            # A file name is kept as written, so that a stray space is refused.
            value = value if name == "file" else value.strip()
            current = _Directive(number, name, value)
            found.append(current)
        elif line.startswith("#|"):
            if current is None or current.name not in _WITH_BLOCK:
                reason = "this '#|' line does not follow a directive that takes lines"
                raise ContractError(f"{where}: {reason}")
            if line != "#|" and not line.startswith("#| "):
                raise ContractError(f"{where}: '#|' needs one space before its text")
            current.block.append(line[3:])
        elif line.lstrip().startswith(("#:", "#|")):
            # Read as a comment, it would take back an expectation in silence.
            reason = "a '#:' or '#|' line must start in column one"
            raise ContractError(f"{where}: {reason}")
        else:
            current = None
    return found


def _interpret(path: Path, name: str, given: list[_Directive]) -> dict[str, object]:
    """Turn the directives called ``name`` into fields of ``Contract``."""
    first = given[0]
    value = first.value
    if name == "row":
        rows = tuple(part.strip() for part in value.split(","))
        for row in rows:
            if not _ROW.fullmatch(row):
                raise _mistake(path, first, f"{row!r} is not a row identifier")
        return {"rows": rows}
    if name == "check":
        if value:
            raise _mistake(path, first, "'check' takes no value")
        return {}
    if name == "args":
        try:
            return {"args": tuple(shlex.split(value))}
        except ValueError as error:
            raise _mistake(path, first, f"'args' cannot be split: {error}") from None
    if name == "exit":
        # Above 255 a status does not survive on every platform.
        if not re.fullmatch(r"[0-9]{1,3}", value) or int(value) > 255:
            raise _mistake(path, first, "'exit' takes a number from 0 to 255")
        return {"exit_status": int(value)}
    if name == "timeout":
        return {"timeout": _parse_timeout(path, first)}
    if name in ("stdin", "stdout"):
        if value:
            reason = f"the text of '{name}' goes on '#| ' lines below it"
            raise _mistake(path, first, reason)
        return {name: first.text}
    if name == "env":
        return {"env": _parse_env(path, given)}
    if name == "file":
        return {"files": _parse_files(path, given)}
    if name == "stderr-has":
        for directive in given:
            if not directive.value:
                raise _mistake(path, directive, "'stderr-has' needs a text")
        return {"stderr_has": tuple(directive.value for directive in given)}
    # "error" and "warning" are read together, to keep their order.
    return {}


def _parse_timeout(path: Path, directive: _Directive) -> float:
    """Read a number of seconds that is finite and above zero."""
    try:
        seconds = float(directive.value)
    except ValueError:
        seconds = math.nan
    if not math.isfinite(seconds) or seconds <= 0:
        raise _mistake(path, directive, "'timeout' takes a number of seconds above 0")
    return seconds


def _parse_env(path: Path, given: list[_Directive]) -> dict[str, str]:
    """Read ``NAME=VALUE`` lines; the value is everything after the first ``=``."""
    env: dict[str, str] = {}
    for directive in given:
        match = _ENV.fullmatch(directive.value)
        if match is None or "\0" in directive.value:
            raise _mistake(path, directive, "'env' takes NAME=VALUE")
        if match[1] in env:
            raise _mistake(path, directive, f"'env {match[1]}' is given twice")
        env[match[1]] = match[2]
    return env


def _parse_files(path: Path, given: list[_Directive]) -> dict[str, str]:
    """Read the ``file`` blocks and refuse names that are unsafe or collide."""
    files: dict[str, str] = {}
    # Compared without case, because two platforms of three ignore it. The
    # program itself is written to the same directory under its own name.
    taken = {path.name.casefold()}
    for directive in given:
        name = directive.value
        reason = _unsafe_name(name)
        if reason:
            raise _mistake(path, directive, f"file name {name!r} {reason}")
        folded = name.casefold()
        for other in taken:
            if (
                folded == other
                or folded.startswith(f"{other}/")
                or other.startswith(f"{folded}/")
            ):
                reason = f"file name {name!r} collides with {other!r}"
                raise _mistake(path, directive, reason)
        taken.add(folded)
        files[name] = directive.text
    return files


def _unsafe_name(name: str) -> str | None:
    """Say why ``name`` may not be written, or ``None`` when it may.

    The rules are those of every platform at once: a contract refused on Windows
    is refused on Linux too, before anything is written.
    """
    if not name:
        return "is empty"
    if any(character in '\\:*?"<>|' or character < " " for character in name):
        return "holds a character that is not portable (use '/' between directories)"
    for part in name.split("/"):
        # An empty part is an absolute name, a double slash or a final one.
        if part in ("", ".", "..") or part.startswith("~"):
            return "must be relative and stay in the program's directory"
        if part != part.strip() or part.endswith("."):
            return "has a part that starts or ends with a space, or ends with a dot"
        if part.split(".")[0].rstrip().casefold() in _DEVICES:
            return "is the name of a device on Windows"
    return None


def _parse_finding(path: Path, directive: _Directive) -> ExpectedDiagnostic:
    """Read ``LINE [CODE] TEXT``."""
    match = _FINDING.fullmatch(directive.value)
    if match is None or not match[3]:
        raise _mistake(path, directive, f"'{directive.name}' takes LINE [CODE] TEXT")
    return ExpectedDiagnostic(directive.name, int(match[1]), match[2], match[3])


# ---------- Running a contract ----------


def execute_contract(contract: Contract, workdir: Path) -> Outcome:
    """Run ``contract`` in ``workdir``, a fresh directory, and record the outcome."""
    workdir = Path(workdir)
    # Bytes, so that every platform gives the program the same files.
    (workdir / contract.path.name).write_bytes(contract.source.encode("utf-8"))
    for name, text in contract.files.items():
        target = workdir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))

    status, stdout, stderr = _run_program(
        _command(contract),
        workdir,
        _environment(contract.env),
        contract.stdin or "",
        contract.timeout,
    )
    diagnostics = parse_diagnostics(stdout, stderr) if contract.check else []
    return Outcome(status, stdout, stderr, tuple(diagnostics))


def _command(contract: Contract) -> list[str]:
    """Build the command line; the only place that knows how `c4` takes arguments."""
    name = contract.path.name
    command = [sys.executable, "-m", "cobra4.cli"]
    if contract.check:
        return [*command, "check", name]
    command += ["run", name]
    # `c4 run` hands to the program what follows a "--".
    return [*command, "--", *contract.args] if contract.args else command


def _environment(extra: dict[str, str]) -> dict[str, str]:
    """Return a clean environment with fixed output settings and ``extra``.

    PYTHONPATH is the caller's: it decides which cobra4 the contracts test.
    """
    env = {**clean_environment(), "PYTHONIOENCODING": "utf-8", "NO_COLOR": "1"}
    for name, value in extra.items():
        # Windows ignores the case of these names and os.environ holds them in
        # capitals; a second spelling would leave it open which one wins.
        env[name.upper() if os.name == "nt" else name] = value
    return env


def _run_program(
    command: list[str], cwd: Path, env: dict[str, str], stdin: str, timeout: float
) -> tuple[int | None, str, str]:
    """Run ``command``; return its status (``None`` if stopped) and its output.

    The streams are files and not pipes: a process the program left behind can
    keep a pipe open, and waiting for its end would outlast any time limit.
    """
    with (
        tempfile.TemporaryFile() as given,
        tempfile.TemporaryFile() as out,
        tempfile.TemporaryFile() as err,
    ):
        given.write(stdin.encode("utf-8"))
        given.seek(0)
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdin=given,
            stdout=out,
            stderr=err,
            # On POSIX a group of its own lets the whole tree be stopped.
            start_new_session=os.name != "nt",
        )
        status: int | None = None
        try:
            status = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            _stop_tree(process)
        except BaseException:
            # An interrupted test session must not leave the program running.
            _stop_tree(process)
            raise
        return status, _read_stream(out), _read_stream(err)


def _stop_tree(process: subprocess.Popen) -> None:
    """Stop ``process`` and the processes it started."""
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass  # It ended by itself in the meantime.
    # Also covers a tree that could not be stopped as a whole.
    process.kill()
    process.wait()


def _read_stream(stream) -> str:
    """Return what was written to ``stream``, with every line end as ``\\n``."""
    stream.seek(0)
    # Bytes that are not UTF-8 stay visible instead of hiding the real failure.
    text = stream.read().decode("utf-8", errors="backslashreplace")
    return text.replace("\r\n", "\n")


def parse_diagnostics(stdout: str, stderr: str) -> list[Diagnostic]:
    """Read the findings ``c4 check`` printed, in the order it printed them.

    This is the one place that knows the two layouts of the command: a syntax
    error is a message followed by an arrow with its position, any other finding
    is one line that starts with its severity.
    """
    found: list[Diagnostic] = []
    # The message of a syntax error whose position has not been read yet.
    message: str | None = None
    for line in [*stdout.split("\n"), *stderr.split("\n")]:
        if match := _CHECK_FINDING.fullmatch(line):
            severity, code, row, column, text = match.groups()
            position = (int(row), int(column)) if row else (None, None)
            found.append(Diagnostic(severity.lower(), *position, code, text))
        elif match := _SYNTAX_MESSAGE.fullmatch(line):
            message = match[1]
        elif message is not None and (match := _SYNTAX_POSITION.fullmatch(line)):
            found.append(
                Diagnostic("error", int(match[1]), int(match[2]), None, message)
            )
            message = None
    return found


def parse_counts(stdout: str, stderr: str) -> dict[str, int] | None:
    """Read how many findings ``c4 check`` says it printed, by severity.

    A syntax error ends the command before it counts; the answer is ``None``.
    """
    for line in reversed(stdout.split("\n")):
        if match := _ACCEPTED.fullmatch(line):
            return {"error": 0, "warning": int(match[1])}
    for line in reversed(stderr.split("\n")):
        if match := _REFUSED.fullmatch(line):
            return {"error": int(match[1]), "warning": int(match[2])}
    return None


# ---------- Comparing ----------


def run_contract(contract: Contract, workdir: Path) -> list[str]:
    """Execute ``contract`` in ``workdir`` and return what did not hold."""
    return failed_expectations(contract, execute_contract(contract, workdir))


def failed_expectations(contract: Contract, outcome: Outcome) -> list[str]:
    """Return one sentence per expectation that failed; empty means it holds."""
    if outcome.exit_status is None:
        # Everything else would only repeat that the program was cut short.
        return [
            f"expected the program to end within {contract.timeout:g} seconds, "
            f"but it was still running and was stopped{_shown_stderr(outcome)}"
        ]
    failed: list[str] = []
    if outcome.exit_status != contract.exit_status:
        failed.append(
            f"expected exit status {contract.exit_status}, "
            f"got {outcome.exit_status}{_shown_stderr(outcome)}"
        )
    if contract.stdout is not None and outcome.stdout != contract.stdout:
        failed.append(_describe_stdout(contract.stdout, outcome.stdout))
    for text in contract.stderr_has:
        if text not in outcome.stderr:
            failed.append(
                f"expected standard error to contain {text!r}{_shown_stderr(outcome)}"
            )
    if contract.check:
        failed += _compare_findings(contract.expected, outcome.diagnostics)
        failed += _unread_findings(contract, outcome)
    return failed


def _unread_findings(contract: Contract, outcome: Outcome) -> list[str]:
    """Say where ``c4 check`` found something that could not be read.

    Without this, a contract would hold when the command fails for a reason
    nobody stated, or prints findings or its summary in a layout this module does
    not know.
    """
    failed: list[str] = []
    read = {
        severity: sum(got.severity == severity for got in outcome.diagnostics)
        for severity in ("error", "warning")
    }
    counts = parse_counts(outcome.stdout, outcome.stderr)
    if counts is None:
        counts = {}
        # Only a refused program may lack the summary: a syntax error comes before
        # it. An accepted one without it may have findings nobody can count.
        if outcome.exit_status == 0:
            printed = outcome.stdout + outcome.stderr
            shown = (
                f"; it was:\n{_indented(printed)}" if printed else ", which was empty"
            )
            failed.append(
                "the checker ended with status 0, but the summary of `c4 check` could "
                f"not be read from its output{shown}"
            )
    for severity, count in counts.items():
        if count != read[severity]:
            failed.append(
                f"the checker counted {count} {severity}(s), but {read[severity]} "
                f"could be read from its output{_shown_stderr(outcome)}"
            )
    if (
        outcome.exit_status == contract.exit_status != 0
        and not read["error"]
        and not counts.get("error")  # Already reported by the comparison above.
        and not contract.stderr_has
    ):
        failed.append(
            f"the checker ended with status {outcome.exit_status}, but no error could "
            "be read from its output; state the reason with '#: stderr-has'"
            f"{_shown_stderr(outcome)}"
        )
    return failed


def _shown_stderr(outcome: Outcome) -> str:
    """Return standard error as the end of a sentence."""
    if not outcome.stderr:
        return "; standard error was empty"
    return f"; standard error was:\n{_indented(outcome.stderr)}"


def _indented(text: str) -> str:
    """Set ``text`` off from the sentence around it."""
    return "\n".join(f"    {line}" for line in text.removesuffix("\n").split("\n"))


def _describe_stdout(expected: str, actual: str) -> str:
    """Show both outputs and the first place where they differ."""
    # Lines keep their line end, so that a missing last one is a difference.
    # str.splitlines would also cut at characters that are not line ends here.
    wanted = re.findall(r"[^\n]*\n|[^\n]+", expected)
    printed = re.findall(r"[^\n]*\n|[^\n]+", actual)
    number = 0
    while wanted[number : number + 1] == printed[number : number + 1]:
        number += 1

    def shown(lines: list[str]) -> str:
        """Return the differing line in quotes, or say that there is none."""
        if number >= len(lines):
            return "nothing"
        line = lines[number]
        end = "" if line.endswith("\n") else " without a line end"
        return repr(line.removesuffix("\n")) + end

    return (
        f"expected this standard output:\n{_indented(expected)}\n"
        f"but the program printed:\n{_indented(actual)}\n"
        f"(line {number + 1}: expected {shown(wanted)}, got {shown(printed)})"
    )


def _compare_findings(
    expected: tuple[ExpectedDiagnostic, ...], reported: tuple[Diagnostic, ...]
) -> list[str]:
    """Compare the findings: each one listed is there, and no other line has one."""
    failed: list[str] = []
    for want in expected:
        if any(_matches(want, got) for got in reported):
            continue
        same = [str(got) for got in reported if got.severity == want.severity]
        seen = "reported " + "; ".join(same) if same else f"reported no {want.severity}"
        failed.append(f"expected {want}, but the checker {seen}")
    listed = {(want.severity, want.line) for want in expected}
    for got in reported:
        if (got.severity, got.line) not in listed:
            failed.append(f"the checker reported an unexpected {got}")
    return failed


def _matches(want: ExpectedDiagnostic, got: Diagnostic) -> bool:
    """Tell whether the finding ``got`` is the one ``want`` describes."""
    return (
        got.severity == want.severity
        and got.line == want.line
        and (want.code is None or got.code == want.code)
        and want.text in got.message
    )


# ---------- Which cobra4 is tested ----------


# Loads the command line, as every contract does: `import cobra4` alone works also
# where a package that cobra4 needs is missing. Prints where cobra4 is, or the
# error on standard error.
_PROBE = """
import sys
try:
    import cobra4.cli
except BaseException as error:
    sys.exit(f"{type(error).__name__}: {error}")
print(cobra4.__file__ or "")
"""


def find_cobra4() -> Path:
    """Return the directory of the cobra4 a contract would run.

    A subprocess is asked, started like a contract: with the same interpreter
    and environment, in an empty directory. ``Cobra4NotUsable`` is raised when
    the command line cannot be loaded there.
    """
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as empty:
        status, stdout, stderr = _run_program(
            [sys.executable, "-c", _PROBE],
            Path(empty),
            _environment({}),
            "",
            DEFAULT_TIMEOUT,
        )
    if status is None:
        raise Cobra4NotUsable(f"no answer within {DEFAULT_TIMEOUT:g} seconds")
    if status != 0:
        raise Cobra4NotUsable(stderr.strip() or f"it ended with status {status}")
    found = stdout.strip()
    if not found:
        raise Cobra4NotUsable("the package found has no __init__.py")
    return Path(found).resolve().parent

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
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path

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


class ContractError(ValueError):
    """A contract file that does not follow the format."""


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

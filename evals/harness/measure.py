"""The size of a solution, in tokens and in lines."""

from __future__ import annotations

import io
import os
import subprocess
import tokenize
from dataclasses import dataclass
from pathlib import Path

from evals.harness.config import c4_home, python_exe

# Token types that carry layout or comments, not code.
_LAYOUT = {
    tokenize.COMMENT,
    tokenize.NL,
    tokenize.NEWLINE,
    tokenize.INDENT,
    tokenize.DEDENT,
    tokenize.ENDMARKER,
}

# Counts the tokens of the file named by its argument with the lexer of the
# checkout. Exit status 3 means that the file does not lex; any other failure,
# such as a grammar that cannot be loaded, is a problem of the checkout.
_COUNT_COBRA4 = """\
import sys
from cobra4.lexer import tokenize
from lark.exceptions import UnexpectedCharacters
source = open(sys.argv[1], encoding="utf-8").read()
try:
    tokens = tokenize(source)
except UnexpectedCharacters:
    sys.exit(3)
print(sum(token.type not in ("_NL", "NEWLINE") for token in tokens))
"""


@dataclass(frozen=True)
class Size:
    """The size of a program; ``tokens`` is ``None`` when it does not lex."""

    tokens: int | None
    lines: int


def _python_tokens(source: str) -> int | None:
    """Count the tokens of Python source."""
    count = depth = 0
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            name = tokenize.tok_name[token.type]
            if name == "ERRORTOKEN":  # Python 3.11 reports, later ones raise
                return None
            # Python 3.12 and later split an interpolated string into parts.
            # It counts as one token, as in Python 3.11 and in cobra4.
            if name.endswith("STRING_END"):
                depth -= 1
            elif name.endswith("STRING_START"):
                count += depth == 0
                depth += 1
            elif depth == 0 and token.type not in _LAYOUT:
                count += 1
    except (tokenize.TokenError, SyntaxError):
        return None
    return count


def _cobra4_tokens(path: Path) -> int | None:
    """Count the tokens of cobra4 source with the checkout under test."""
    home = c4_home()
    if home is None:
        return None
    done = subprocess.run(
        [python_exe(), "-c", _COUNT_COBRA4, str(path.resolve())],
        # With -c the current directory is searched first for modules.
        cwd=home,
        env={**os.environ, "PYTHONPATH": str(home)},
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if done.returncode == 3:
        return None
    if done.returncode != 0:
        raise RuntimeError(f"cannot use the lexer of EXAM_C4_HOME: {done.stderr}")
    return int(done.stdout)


def measure(path: Path, lang: str) -> Size:
    """Measure a solution file; a missing one has no tokens and no lines.

    A line counts unless it is blank or starts with ``#``, the comment sign
    of both languages.
    """
    if not path.is_file():
        return Size(None, 0)
    data = path.read_bytes()
    text = data.decode("utf-8", errors="replace")
    stripped = (line.strip() for line in text.split("\n"))
    lines = sum(bool(line) and not line.startswith("#") for line in stripped)
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return Size(None, lines)
    tokens = _cobra4_tokens(path) if lang == "cobra4" else _python_tokens(text)
    return Size(tokens, lines)

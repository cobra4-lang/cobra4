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

# Counts the tokens of the file named by its first argument with the lexer of the
# checkout named by its second one. Exit status 3 means that the file does not
# lex; any other failure, such as a grammar that cannot be loaded, is a problem
# of the checkout. Status 4 is one of these: a module of cobra4 came from outside
# the checkout. The order of the module search does not rule that out, because
# the search goes on to an installed cobra4 for a module the checkout lacks. So
# the files are compared, and before either answer, since both are the lexer's.
_COUNT_COBRA4 = """\
import sys
from pathlib import Path
from cobra4.lexer import tokenize
from lark.exceptions import UnexpectedCharacters
source = open(sys.argv[1], encoding="utf-8").read()
try:
    tokens = list(tokenize(source))
except UnexpectedCharacters:
    tokens = None
home = Path(sys.argv[2]).resolve()
for name, module in sorted(sys.modules.items()):
    file = getattr(module, "__file__", None)
    if file is None or name.partition(".")[0] != "cobra4":
        continue
    file = Path(file).resolve()
    if not file.is_relative_to(home):
        print(f"{name} comes from {file}, outside the checkout {home}", file=sys.stderr)
        sys.exit(4)
if tokens is None:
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
    """Count the tokens of cobra4 source with the checkout under test.

    ``None`` means that the lexer of the checkout refuses the source. Raise
    ``RuntimeError`` when that lexer cannot be used, or another one answered.
    """
    home = c4_home()
    if home is None:
        return None
    done = subprocess.run(
        [python_exe(), "-c", _COUNT_COBRA4, str(path.resolve()), str(home)],
        # With -c the current directory is searched first for modules.
        cwd=home,
        # The paths in an error message are read back as UTF-8 below.
        env={**os.environ, "PYTHONPATH": str(home), "PYTHONIOENCODING": "utf-8"},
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

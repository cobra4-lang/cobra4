"""Find the cobra4 code blocks of the documentation.

README.md in this directory describes the rules for blocks. This module only
reads Markdown: it knows which files are documentation and which text a reader
would copy from them. checking.py decides whether that text works.

Nothing is left out in silence. What cannot be read for certain, such as a fence
that never closes, is a ``DocumentationError`` that names the file and the line.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

REPO = Path(__file__).resolve().parents[2]

# The manual is a source under the name it has today.
MANUAL = "AI_HELPER.md"
_SINGLE_SOURCES = ("README.md", MANUAL)
_PAGES = "docs"
# Design records describe what may come, not what works.
_DESIGN_RECORDS = "docs/rfc"

_LANGUAGES = {"cobra4", "c4"}

# What may stand before a fence: quote marks and list markers, in any order.
_CONTAINERS = r"(?:[ \t]*(?:>|(?:[-*+]|[0-9]{1,9}[.)])(?=[ \t])))*[ \t]*"
# The information after backticks holds none, or the line is code in a sentence.
_OPENING = re.compile(rf"({_CONTAINERS})(?:(`{{3,}})([^`]*)|(~{{3,}})(.*))")
_QUOTE_MARK = re.compile(r"[ \t]*> ?")

_MARKER_FORM = "<!-- c4-doc: fragment: REASON -->"
_MARKER = re.compile(r"<!--\s*c4-doc: fragment: *(\S.*?)\s*-->")
# Anything that was meant as a marker, however misspelt.
_MARKER_START = re.compile(r"<!--\s*c4-doc\b")
_CODE_SPAN = re.compile(r"`[^`]*`")

# The site replaces such a line with the file it names (pymdownx.snippets).
_INCLUDE = re.compile(r"""\s*-+8<-+ +(["'])(.+)\1\s*""")
_INCLUDE_START = re.compile(r"\s*;*-+8<-+")


class DocumentationError(ValueError):
    """A place in the documentation that cannot be read with certainty."""


@dataclass(frozen=True)
class Block:
    """One cobra4 block as a reader sees it.

    ``path`` is relative to the repository and uses ``/``. ``index`` counts the
    cobra4 blocks of the file from one, fragments included. ``line`` is the line
    of the file on which the first line of the code stands. ``fragment`` is the
    reason why the block cannot stand alone, and ``output`` its expected standard
    output; both are ``None`` when the page does not state them.
    """

    path: str
    index: int
    line: int
    text: str
    fragment: str | None = None
    output: str | None = None

    @property
    def key(self) -> str:
        """The name of the block in the lists and in the tests."""
        return f"{self.path}#{self.index}"

    @property
    def sha1(self) -> str:
        """The hash that ties a line of the list to this text and its output."""
        # A null character, which no page has, keeps the two apart.
        text = self.text if self.output is None else f"{self.text}\0{self.output}"
        # An identity, not a protection: sha1 is the format of the list.
        data = text.encode("utf-8")
        return hashlib.sha1(data, usedforsecurity=False).hexdigest()


# ---------- Which files are documentation ----------


def is_source(relative: str) -> bool:
    """Tell whether ``relative``, a path with ``/``, is user documentation."""
    path = PurePosixPath(relative)
    if relative in _SINGLE_SOURCES:
        return True
    return (
        path.suffix.casefold() == ".md"
        and path.is_relative_to(_PAGES)
        and not path.is_relative_to(_DESIGN_RECORDS)
    )


def source_files(root: Path = REPO) -> list[Path]:
    """Return the documentation of the project at ``root``, in a fixed order."""
    for name in _SINGLE_SOURCES:
        if not (root / name).is_file():
            raise DocumentationError(
                f"{name}:1: this source of documentation is gone; when it was "
                "replaced, name its successor in tests/docs/blocks.py"
            )
    pages = [
        name
        for path in (root / _PAGES).rglob("*")
        if path.is_file() and is_source(name := path.relative_to(root).as_posix())
    ]
    if not pages:
        raise DocumentationError(f"{_PAGES}:1: there is no page in this directory")
    # Sorted as text: paths sort differently on Windows.
    return [root / name for name in sorted([*_SINGLE_SOURCES, *pages])]


# ---------- Reading a page ----------


@dataclass(frozen=True)
class _Piece:
    """A part of a page that matters here; ``line`` is where it starts.

    ``kind`` is "fence" (``info`` and ``lines`` are set), "marker" (``info`` is
    the reason) or "text", any other line that is not blank.
    """

    kind: str
    line: int
    info: str = ""
    lines: tuple[str, ...] = ()

    @property
    def language(self) -> str:
        """The language of a fence: ``cobra4 title="x"`` and ``{ .cobra4 }`` too."""
        if self.kind != "fence":
            return ""
        words = self.info.strip().removeprefix("{").removesuffix("}").split()
        return words[0].removeprefix(".").casefold() if words else ""


def extract_blocks(path: Path, root: Path | None = None) -> list[Block]:
    """Return the cobra4 blocks of the Markdown file ``path``, in order.

    ``root`` is the project the file belongs to: names in the result and in
    includes are relative to it. By default it is this repository, or the
    directory of the file when the file lies elsewhere.
    """
    path = Path(path).resolve()
    if root is None:
        root = REPO if path.is_relative_to(REPO) else path.parent
    root = Path(root).resolve()
    name = path.relative_to(root).as_posix()

    blocks: list[Block] = []
    # The marker right before, and whether an output here belongs to the last block.
    marker: _Piece | None = None
    output_fits = False
    for piece in _pieces(name, _read(path, name), root):
        is_block = piece.language in _LANGUAGES
        if marker and not (is_block and piece.line == marker.line + 1):
            break
        if is_block:
            blocks.append(
                Block(
                    path=name,
                    index=len(blocks) + 1,
                    line=piece.line + 1,
                    text=_code(name, piece, root),
                    fragment=marker.info if marker else None,
                )
            )
        elif piece.language == "output" and output_fits:
            if blocks[-1].fragment is not None:
                raise _mistake(
                    name, piece.line, "a fragment is not executed, so it has no output"
                )
            blocks[-1] = replace(blocks[-1], output=_code(name, piece, root))
        marker = piece if piece.kind == "marker" else None
        output_fits = is_block
    # Reached with a marker when the loop stopped early or the page ended.
    if marker:
        reason = "this marker is not followed by a cobra4 block on the next line"
        raise _mistake(name, marker.line, reason)
    return blocks


def _mistake(name: str, line: int, reason: str) -> DocumentationError:
    """Build the error for a mistake at ``line`` of the file ``name``."""
    return DocumentationError(f"{name}:{line}: {reason}")


def _read(path: Path, name: str) -> str:
    """Return the text of ``path`` as it was committed, with ``\\n`` line ends."""
    try:
        data = path.read_bytes()
    except OSError as error:
        reason = f"the file cannot be read ({error.strerror})"
        raise _mistake(name, 1, reason) from None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        line = data.count(b"\n", 0, error.start) + 1
        raise _mistake(name, line, "the text is not UTF-8") from None
    return text.removeprefix("\ufeff").replace("\r\n", "\n")


def _pieces(name: str, text: str, root: Path) -> list[_Piece]:
    """Cut a page into the pieces that matter; blank lines are left out."""
    pieces: list[_Piece] = []
    lines = text.split("\n")
    at = 0
    while at < len(lines):
        line, number = lines[at], at + 1
        if opening := _opening(line):
            before, fence, info = opening
            code, at = _fenced_lines(name, lines, at, before, fence)
            pieces.append(_Piece("fence", number, info, code))
            continue
        at += 1
        # Quote marks alone are a blank line of the quotation.
        if not line.strip(" \t>"):
            continue
        reason = _marker_reason(name, number, line)
        pieces.append(
            _Piece("text", number)
            if reason is None
            else _Piece("marker", number, reason)
        )
        if _INCLUDE_START.match(line):
            _refuse_hidden_blocks(name, number, line, root)
    return pieces


def _opening(line: str) -> tuple[str, str, str] | None:
    """Split a line that opens a fence: what stands before it, fence, information."""
    match = _OPENING.fullmatch(line)
    if match is None:
        return None
    return match[1], match[2] or match[4], (match[3] or match[5] or "").strip()


def _fenced_lines(
    name: str, lines: list[str], start: int, before: str, fence: str
) -> tuple[tuple[str, ...], int]:
    """Return the lines inside the fence at ``start`` and the index after it.

    ``before`` is what stands before the fence. Its quote marks and its width are
    taken away from every line, because they belong to the page.

    A line inside that opens a fence with a language, and could close this one if
    it had none, is a mistake. Markdown takes it as text; here it almost always
    means that this fence was left open, and the end of the next block would pass
    for its end and hide that block.
    """
    depth = before.count(">")
    # After the last quote mark and its optional space only indentation counts.
    # A list marker is as wide as the indentation of the lines below it.
    inner = before.rsplit(">", 1)[1].removeprefix(" ") if depth else before
    width = len(re.sub(r"[^ \t]", " ", inner).expandtabs(4))
    closing = re.compile(rf" {{0,3}}{re.escape(fence[0])}{{{len(fence)},}}[ \t]*")
    code: list[str] = []
    for index in range(start + 1, len(lines)):
        line = _unquoted(lines[index], depth)
        if line is None:
            break  # The quotation ended, and the fence with it.
        # The line as it is in the page: the next block may stand in a list or a
        # quotation that this fence is not in.
        inside = _opening(lines[index])
        if inside and inside[2] and inside[1].startswith(fence):
            reason = (
                f"this fence is still open at line {index + 1}, where another one "
                "opens; close it, or make it longer than the fences it shows"
            )
            raise _mistake(name, start + 1, reason)
        content = line.lstrip(" \t")
        columns = len(line[: len(line) - len(content)].expandtabs(4))
        if width and content and columns < width:
            reason = f"this line stands left of the fence it is in (line {start + 1})"
            raise _mistake(name, index + 1, reason)
        if width:
            line = " " * (columns - width) + content
        if closing.fullmatch(line):
            return tuple(code), index + 1
        code.append(line)
    raise _mistake(name, start + 1, "this fence never closes")


def _unquoted(line: str, depth: int) -> str | None:
    """Take ``depth`` quote marks off ``line``; ``None`` when it has fewer."""
    for _ in range(depth):
        mark = _QUOTE_MARK.match(line)
        if mark is None:
            return None
        line = line[mark.end() :]
    return line


def _marker_reason(name: str, number: int, line: str) -> str | None:
    """Return the reason a marker gives, or ``None`` when the line has no marker."""
    # A page may explain the marker in a sentence, as code.
    if not _MARKER_START.search(_CODE_SPAN.sub("", line)):
        return None
    marker = _MARKER.fullmatch(line.lstrip(" \t>").rstrip())
    # A comment ends at its first "-->"; what follows is text on the page.
    if marker is None or "-->" in marker[1]:
        reason = f"a marker stands alone on its line, in this form: {_MARKER_FORM}"
        raise _mistake(name, number, reason)
    return marker[1]


# ---------- Included files ----------


def _code(name: str, piece: _Piece, root: Path) -> str:
    """Return the text of a fence, with included files in place of their lines."""
    code: list[str] = []
    for number, line in enumerate(piece.lines, start=piece.line + 1):
        if not _INCLUDE_START.match(line):
            code.append(line)
            continue
        target = _included(name, number, line, root)
        text = _read(target, target.relative_to(root).as_posix())
        included = text.removesuffix("\n").split("\n")
        if any(_INCLUDE_START.match(line) for line in included):
            reason = "the included file includes another one; that is not supported"
            raise _mistake(name, number, reason)
        indent = line[: len(line) - len(line.lstrip())]
        code += [indent + line if line else line for line in included]
    return "".join(f"{line}\n" for line in code)


def _included(name: str, number: int, line: str, root: Path) -> Path:
    """Return the file that the include ``line`` names, inside ``root``."""
    include = _INCLUDE.fullmatch(line)
    if include is None:
        raise _mistake(name, number, 'an include has this form: --8<-- "PATH"')
    target = (root / include[2]).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        reason = f"{include[2]!r} is not a file of the project"
        raise _mistake(name, number, reason)
    return target


def _refuse_hidden_blocks(name: str, number: int, line: str, root: Path) -> None:
    """Fail when a whole file is included whose blocks nobody would check."""
    target = _included(name, number, line, root)
    relative = target.relative_to(root).as_posix()
    if is_source(relative) or not extract_blocks(target, root):
        return
    reason = f"{relative} has cobra4 blocks but is not a source of documentation"
    raise _mistake(name, number, f"{reason}; add it in tests/docs/blocks.py")

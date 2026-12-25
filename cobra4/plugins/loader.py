"""Plugin loader: scans `lang use NAME` directives and applies plugins.

The flow:

1. Scan the source for ``lang use NAME`` lines (only at the top of file,
   before any non-blank/non-comment statement). Strip them from the source.
2. For each name, look up the plugin in the registry, importing
   ``cobra4.plugins.builtin.<name>`` the first time. Nothing outside the
   cobra4 package is searched; any other name is an error.
3. Apply each plugin's ``transform_source`` in declaration order.
4. Return the transformed source, the active plugins, and the source map
   (line offsets so error reporting remains accurate).

The result feeds into the regular ``cobra4.parser.parse``.
"""

from __future__ import annotations

import importlib
import re
from collections.abc import Collection
from dataclasses import dataclass

from cobra4 import removed
from cobra4.parser import ParseError, uses_removed_plugin
from cobra4.plugins.api import LanguagePlugin, _get_plugin

_LANG_USE_RE = re.compile(r"^\s*lang\s+use\s+([A-Za-z_][A-Za-z0-9_]*)\s*$")


@dataclass
class PreprocessResult:
    source: str
    plugins: list[LanguagePlugin]
    line_offset: int  # how many leading lines were stripped
    extra_builtins: tuple[str, ...] = ()  # collected from plugin.builtins


def _autoload(name: str) -> LanguagePlugin | None:
    """Return the built-in plugin ``name``, or ``None`` if there is none."""
    plugin = _get_plugin(name)
    if plugin is not None:
        return plugin
    # The module of a built-in plugin registers it when it is imported.
    try:
        importlib.import_module(f"cobra4.plugins.builtin.{name}")
    except ModuleNotFoundError:
        pass
    return _get_plugin(name)


class UnknownPluginError(ParseError, ValueError):
    """A ``lang use`` above the first statement names no plugin there is.

    It is a syntax error like the one for a directive below a statement, and a
    ``ValueError`` for callers that only ask about the name. Its text shows the
    place when the caller of the loader has named the file.
    """

    def __str__(self) -> str:
        """Return the full report, or the message and the help without a file."""
        if self.source_path is not None:
            return super().__str__()
        return f"{self.message}\nhelp: {self.hint}" if self.hint else self.message


def _unknown_plugin(
    name: str, line: str, number: int, source_path: str | None
) -> UnknownPluginError:
    """Return the error for ``lang use name``, written as ``line``."""
    removal = removed.PLUGINS.get(name)
    return UnknownPluginError(
        message=removal.sentence if removal else f"unknown language plugin '{name}'",
        line=number,
        column=len(line) - len(line.lstrip()) + 1,
        source_path=source_path,
        snippet=line.rstrip(),
        hint=removal.help if removal else None,
    )


def load_plugins(
    lines: list[str], source_path: str | None = None
) -> tuple[list[LanguagePlugin], int]:
    """Load the plugins named above the first statement of a program.

    Returns them with the index of the line where the first statement begins, and
    raises ``UnknownPluginError`` for a name without a plugin.
    """
    plugins: list[LanguagePlugin] = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            continue
        directive = _LANG_USE_RE.match(line.rstrip("\n"))
        if directive is None:
            return plugins, index
        name = directive.group(1)
        plugin = _autoload(name)
        if plugin is None:
            raise _unknown_plugin(name, line, index + 1, source_path)
        plugins.append(plugin)
    return plugins, len(lines)


def _expand(
    lines: list[str], plugins: list[LanguagePlugin], keep: Collection[str] = ()
) -> str:
    """Blank the ``lang use`` lines and let each plugin rewrite the source.

    A blank line takes the place of a directive, to preserve line numbers. The
    directives of the plugins named in ``keep`` stay, with plain spaces: this
    module accepts more kinds of blanks than the language does.
    """
    cleaned = []
    for line in lines:
        directive = _LANG_USE_RE.match(line.rstrip("\n"))
        if directive is None:
            cleaned.append(line)
        elif directive.group(1) in keep:
            # A lone carriage return ends a line here, but not for the lexer.
            if cleaned and cleaned[-1].endswith("\r"):
                cleaned[-1] = cleaned[-1][:-1] + "\n"
            cleaned.append(re.sub(r"\s", " ", directive.group()) + "\n")
        else:
            cleaned.append("\n")
    text = "".join(cleaned)
    for plugin in plugins:
        text = plugin.transform_source(text)
    return text


def preprocess(source: str, source_path: str | None = None) -> PreprocessResult:
    """Apply the language plugins of ``source``, which the parser then can read.

    ``source_path`` is the name of the program in the error about a plugin that
    does not exist.
    """
    lines = source.splitlines(keepends=True)
    plugins, _body_start = load_plugins(lines, source_path)

    transformed = _expand(lines, plugins)
    # Below the first statement a directive is blanked without a look at its name.
    # One for a removed plugin stays, and the parser reports it at its line. It is
    # still blanked where the line is only a part of a string, and where the parser
    # stops at a mistake above it, which is then the error.
    if any(name in source for name in removed.PLUGINS):
        kept = _expand(lines, plugins, keep=removed.PLUGINS)
        if kept != transformed and uses_removed_plugin(kept):
            transformed = kept

    extra_builtins: list[str] = []
    for p in plugins:
        extra_builtins.extend(p.builtins or ())

    return PreprocessResult(
        source=transformed,
        plugins=plugins,
        line_offset=0,
        extra_builtins=tuple(extra_builtins),
    )


def preserve_plugin_constructs(
    source: str, source_path: str | None = None
) -> tuple[str, list, list[LanguagePlugin]]:
    """Strip plugin directives + extract preservable plugin constructs.

    Used by ``c4 fmt``: lets the formatter parse the bare cobra4 body
    (without ``lang use`` lines or plugin-specific syntax like
    ``sql { ... }``), then re-stitches the output afterwards.

    Returns ``(body_with_sentinels, restorers, plugins)`` where:

    - ``body_with_sentinels`` is parseable cobra4 source.
    - ``restorers`` is a list of ``(sentinel, original)`` to substitute
      back into the formatted output.
    - ``plugins`` is the active plugin list (for ``lang use`` re-prepend).

    ``source_path`` serves the same purpose as for :func:`preprocess`.
    """
    lines = source.splitlines(keepends=True)
    plugins, body_idx = load_plugins(lines, source_path)

    body_lines = lines[body_idx:]
    body = "".join(body_lines)
    restorers: list[tuple[str, str]] = []
    sentinel_idx = 0
    for plugin in plugins:
        if plugin.preserve_for_format is None:
            # No preserver: fall back to running transform_source so the body
            # at least parses. The plugin-specific syntax won't survive
            # formatting in this case.
            body = plugin.transform_source(body)
            continue
        body, more_restorers = plugin.preserve_for_format(body)
        for s, o in more_restorers:
            restorers.append((s, o))
            sentinel_idx += 1
    return body, restorers, plugins

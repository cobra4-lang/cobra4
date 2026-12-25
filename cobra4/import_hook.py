"""Generic ``.c4`` module import hook.

Lets ``import some_module`` (or ``use some_module`` in cobra4) resolve
``./some_module.c4`` from the current sys.path entries — not just files
under ``cobra4/stdlib``.

The hook:

1. Walks ``sys.path`` looking for ``<entry>/<NAME>.c4`` (or, for dotted
   names, the corresponding directory chain ``<entry>/A/B.c4`` for
   ``A.B``).
2. If found, transpiles and caches the bytecode under
   ``<dir>/__pycache__/<NAME>.cobra4.pyc``, keyed on the source file and on
   the compiler (see :mod:`cobra4.cache_key`).
3. Honors plugin directives (``lang use sql``, etc.) at the top of the
   file via the standard preprocess pipeline.

Activation: install once at process start by importing :mod:`cobra4` —
the package's ``__init__`` does this automatically.
"""

from __future__ import annotations

import importlib.abc
import importlib.machinery
import importlib.util
import os
import sys
import types
from pathlib import Path

from cobra4 import cache_key

# Marks the cache files of this loader; the last byte is the layout version.
_MAGIC = b"C4MOD\x00\x01\x03"


def _compile_c4(path: Path) -> object:
    """Parse + lower + codegen, returning a Python code object."""
    cached = cache_key.load_code(path, _MAGIC)
    if cached is not None:
        return cached
    # Lazy imports to avoid circular dependencies.
    from cobra4.parser import parse
    from cobra4.lowering import lower
    from cobra4.codegen import generate
    from cobra4.plugins import preprocess

    info = path.stat()
    src = path.read_text(encoding="utf-8")
    pre = preprocess(src, str(path))
    module = parse(pre.source, source_path=str(path))
    py_src = generate(lower(module), cobra4_path=str(path)).code
    if pre.plugins:
        plugin_imports = "\n".join(
            f"from {p.runtime_module} import *  # plugin: {p.name}"
            for p in pre.plugins
            if p.runtime_module
        )
        if plugin_imports:
            py_src = plugin_imports + "\n" + py_src
    code = compile(py_src, str(path), "exec")
    cache_key.store_code(path, _MAGIC, info, code)
    return code


class _C4Loader(importlib.abc.Loader):
    def __init__(self, fullname: str, path: Path) -> None:
        self.fullname = fullname
        self.path = path

    def create_module(self, spec):
        return None

    def exec_module(self, module: types.ModuleType) -> None:
        code = _compile_c4(self.path)
        module.__file__ = str(self.path)
        module.__loader__ = self
        exec(code, module.__dict__)


class _C4Finder(importlib.abc.MetaPathFinder):
    """Locate ``foo`` or ``a.b`` modules as ``.c4`` files on ``sys.path``."""

    # Module names we explicitly DO NOT take over — these are owned by Python or
    # other finders. Without this, importing top-level ``json``/``os``/etc.
    # could be intercepted if the user accidentally has ``json.c4`` lying around.
    _BLOCKED = {"json", "os", "sys", "io", "re", "csv", "time", "math", "random"}

    def find_spec(self, fullname: str, path, target=None):
        if fullname in self._BLOCKED:
            return None
        # Resolve dotted name as a path under each sys.path entry.
        rel = fullname.replace(".", os.sep) + ".c4"
        search_dirs = list(path) if path else list(sys.path)
        for d in search_dirs:
            if not d:
                continue
            try:
                candidate = Path(d) / rel
                if candidate.is_file():
                    return importlib.machinery.ModuleSpec(
                        fullname,
                        _C4Loader(fullname, candidate),
                        origin=str(candidate),
                    )
            except (OSError, TypeError):
                continue
        return None


_installed = False


def install() -> None:
    """Install the .c4 finder. Idempotent."""
    global _installed
    if _installed:
        return
    if not any(isinstance(f, _C4Finder) for f in sys.meta_path):
        # Insert AFTER the stdlib loader so `cobra4.stdlib.X` (which has its
        # own dedicated finder) wins. Generic .c4 lookup is last-resort.
        sys.meta_path.append(_C4Finder())
    _installed = True


def uninstall() -> None:
    """Remove the finder (used by tests)."""
    global _installed
    sys.meta_path[:] = [f for f in sys.meta_path if not isinstance(f, _C4Finder)]
    _installed = False

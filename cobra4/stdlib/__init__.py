"""cobra4 stdlib — modules written in cobra4 itself.

A custom import hook lets ``import cobra4.stdlib.http`` (and similar)
load the corresponding ``.c4`` file directly, transpile it, and execute
the result.

Caching:
    The compiled bytecode is cached on disk under
    ``__pycache__/<name>.cobra4.pyc`` next to the ``.c4`` source.
    The cache key is the source file's mtime+size and a fingerprint of the
    compiler (see :mod:`cobra4.cache_key`). Edit the ``.c4`` or change the
    compiler, next import re-compiles. Otherwise the import skips parsing
    entirely.

This is the canonical "dogfood" path: anything in the stdlib is itself
written in cobra4. If a feature isn't expressive enough to write a
stdlib module without falling back to Python, that's a hint to fix the
language.
"""

from __future__ import annotations

import importlib.abc
import importlib.machinery
import importlib.util
import sys
import types
from pathlib import Path

from cobra4 import cache_key

_STDLIB_DIR = Path(__file__).parent
_PREFIX = "cobra4.stdlib."

# Marks the cache files of this loader; the last byte is the layout version.
_MAGIC = b"C4PYC\x00\x01\x03"


class _C4Loader(importlib.abc.Loader):
    def __init__(self, fullname: str, path: Path) -> None:
        self.fullname = fullname
        self.path = path

    def create_module(self, spec):
        return None  # default module construction

    def exec_module(self, module: types.ModuleType) -> None:
        # Lazy imports to avoid circular import with parser at package load.
        compiled = cache_key.load_code(self.path, _MAGIC)
        if compiled is None:
            from cobra4.parser import parse
            from cobra4.lowering import lower
            from cobra4.codegen import generate

            info = self.path.stat()
            src = self.path.read_text(encoding="utf-8")
            tree = parse(src, source_path=str(self.path))
            code = generate(lower(tree), cobra4_path=str(self.path)).code
            compiled = compile(code, str(self.path), "exec")
            cache_key.store_code(self.path, _MAGIC, info, compiled)
        module.__file__ = str(self.path)
        module.__loader__ = self
        exec(compiled, module.__dict__)


class _C4Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname: str, path, target=None):
        if not fullname.startswith(_PREFIX):
            return None
        rel = fullname[len(_PREFIX) :]
        c4_path = _STDLIB_DIR / (rel + ".c4")
        if not c4_path.exists():
            return None
        loader = _C4Loader(fullname, c4_path)
        return importlib.machinery.ModuleSpec(fullname, loader, origin=str(c4_path))


# Install the finder once.
if not any(isinstance(f, _C4Finder) for f in sys.meta_path):
    sys.meta_path.insert(0, _C4Finder())


# Convenience: list available stdlib modules.
def list_modules() -> list[str]:
    return sorted(p.stem for p in _STDLIB_DIR.glob("*.c4"))


def clear_cache() -> int:
    """Remove all stdlib .cobra4.pyc cache files. Returns count removed."""
    n = 0
    for c in _STDLIB_DIR.glob("__pycache__/*.cobra4.pyc"):
        try:
            c.unlink()
            n += 1
        except OSError:
            pass
    return n

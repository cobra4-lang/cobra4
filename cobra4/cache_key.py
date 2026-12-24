"""On-disk cache of compiled ``.c4`` modules, keyed on the compiler itself.

The standard library loader (:mod:`cobra4.stdlib`) and the import hook for user
modules (:mod:`cobra4.import_hook`) keep compiled code in ``__pycache__`` next
to the source. Generated code imports names from ``cobra4.runtime``, so it is
only valid together with the compiler and runtime that produced it. Every
cached file therefore carries a fingerprint of them, and a file written by any
other cobra4 or Python, or at another optimisation level, is ignored and
rebuilt.

Cache file layout, the same for both loaders (little endian):

    8 bytes   magic, one value per loader
    32 bytes  compiler fingerprint
    8 bytes   source modification time, in nanoseconds
    8 bytes   source size, in bytes
    rest      marshalled code object

The cache only saves time: a file that cannot be read or written never stops a
program.
"""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import marshal
import os
import secrets
import struct
import sys
import types
from collections.abc import Iterable
from pathlib import Path

import cobra4

_PACKAGE_DIR = Path(__file__).resolve().parent

# Top-level directories that cannot influence generated code: library modules
# have caches of their own, and templates are only copied into new projects.
_IGNORED_DIRS = {"stdlib", "templates"}

_HEADER = struct.Struct("<8s32sQQ")


def compiler_files() -> list[tuple[str, Path]]:
    """List the files that can influence generated code.

    Returns ``(name, path)`` pairs, where ``name`` is relative to the package
    and uses forward slashes, sorted by name so that the order is the same in
    every process and on every system.
    """
    found = []
    for pattern in ("*.py", "*.lark"):
        for path in _PACKAGE_DIR.rglob(pattern):
            relative = path.relative_to(_PACKAGE_DIR)
            if relative.parts[0] not in _IGNORED_DIRS:
                found.append((relative.as_posix(), path))
    return sorted(found)


def build_fingerprint(files: Iterable[tuple[str, Path]]) -> bytes:
    """Hash what decides the bytecode of a module.

    These are the bytecode version and optimisation level of Python, the version
    of cobra4 and the contents of ``files``.

    ``files`` has the shape :func:`compiler_files` returns. The result has 32
    bytes and does not depend on the order of the files.
    """
    digest = hashlib.sha256()

    def add(part: bytes) -> None:
        """Hash one part after its length, so that parts cannot run together."""
        digest.update(len(part).to_bytes(8, "little"))
        digest.update(part)

    add(importlib.util.MAGIC_NUMBER)
    # Under -O the same source compiles to code without its assertions.
    add(str(sys.flags.optimize).encode("ascii"))
    add(cobra4.__version__.encode("utf-8"))
    for name, path in sorted(files):
        add(name.encode("utf-8"))
        add(path.read_bytes())
    return digest.digest()


@functools.cache
def compiler_fingerprint() -> bytes:
    """Return the fingerprint of the running compiler, computed on first use.

    The first use is in ``cobra4/__init__.py``, before the compiler is imported,
    so that the value describes the code in memory even if the files change
    later.
    """
    try:
        return build_fingerprint(compiler_files())
    except OSError:
        # A file cannot be read. A value no other process has keeps cobra4
        # usable, and code of an unknown compiler is never reused.
        return secrets.token_bytes(32)


def cache_path(source: Path) -> Path:
    """Return where the compiled code of ``source`` is kept."""
    return source.parent / "__pycache__" / f"{source.stem}.cobra4.pyc"


def load_code(source: Path, magic: bytes) -> types.CodeType | None:
    """Return the cached code of ``source``, or ``None`` if it must be compiled.

    ``magic`` identifies the loader that owns the cache.
    """
    try:
        data = cache_path(source).read_bytes()
        info = source.stat()
        expected = _HEADER.pack(
            magic, compiler_fingerprint(), info.st_mtime_ns, info.st_size
        )
        if data[: _HEADER.size] != expected:
            return None
        code = marshal.loads(data[_HEADER.size :])
    except Exception:
        # Damaged data can make marshal raise almost anything. Whatever is
        # wrong with the cache, compiling the source again is the answer.
        return None
    return code if isinstance(code, types.CodeType) else None


def store_code(
    source: Path, magic: bytes, info: os.stat_result, code: types.CodeType
) -> None:
    """Cache ``code``, compiled from ``source``; do nothing if that fails.

    ``info`` is the status of ``source`` from before it was read. An edit made
    during the compilation then invalidates the cache instead of being missed.
    Nothing is written when Python is told not to write bytecode, as by ``-B``.
    """
    if sys.dont_write_bytecode:
        return
    target = cache_path(source)
    # The unpredictable name keeps processes that compile the same module at
    # the same time out of each other's way.
    temporary = target.with_name(f"{target.name}.{secrets.token_hex(8)}.tmp")
    try:
        header = _HEADER.pack(
            magic, compiler_fingerprint(), info.st_mtime_ns, info.st_size
        )
        target.parent.mkdir(exist_ok=True)
        try:
            with open(temporary, "xb") as handle:
                handle.write(header + marshal.dumps(code))
            # Readers see the old file or the complete new one, never a part.
            os.replace(temporary, target)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    except (OSError, ValueError, struct.error):
        # A read-only directory, a full disk, a file another process holds
        # open, or a time stamp the header cannot hold: run without a cache.
        pass

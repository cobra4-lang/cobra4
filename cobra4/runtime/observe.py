"""Structured logging.

Each record is one line on stderr, in key=value format by default. Set
``COBRA4_LOG_FORMAT=json`` for JSON-line output.

``log`` is callable and also exposes ``log.warn(...)`` /
``log.error(...)`` / ``log.info(...)``.
"""

from __future__ import annotations

import json
import os
import sys
import time
from typing import Any, TextIO

_stream: TextIO = sys.stderr
_format = os.environ.get("COBRA4_LOG_FORMAT", "kv")  # "kv" | "json"


def set_stream(stream: TextIO) -> None:
    """Override the destination stream (used by tests)."""
    global _stream
    _stream = stream


def set_format(fmt: str) -> None:
    """Switch between ``"kv"`` (default) and ``"json"``."""
    global _format
    if fmt not in ("kv", "json"):
        raise ValueError(f"unknown format '{fmt}'")
    _format = fmt


def _emit(level: str, message: str, fields: dict) -> None:
    """Write one record to the current stream in the current format."""
    ts_iso = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())
    if _format == "json":
        record = {"ts": ts_iso, "level": level, "msg": message, **fields}
        print(json.dumps(record, default=str), file=_stream)
    else:
        parts = [ts_iso, f"level={level}", f"msg={_quote(message)}"]
        for k, v in fields.items():
            parts.append(f"{k}={_quote(v)}")
        print(" ".join(parts), file=_stream)


def _quote(v: Any) -> str:
    if isinstance(v, (int, float, bool)):
        return str(v)
    s = str(v)
    if any(c in s for c in (" ", "\t", "=", '"')):
        s = s.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{s}"'
    return s


class _LogProxy:
    """Callable + ``.warn`` / ``.error`` accessors."""

    def __call__(self, message: str = "", **fields: Any) -> None:
        from cobra4.runtime.effects import check as _check_effect

        _check_effect("log")
        _emit("info", message, fields)

    def info(self, message: str = "", **fields: Any) -> None:
        from cobra4.runtime.effects import check as _check_effect

        _check_effect("log")
        _emit("info", message, fields)

    def warn(self, message: str = "", **fields: Any) -> None:
        from cobra4.runtime.effects import check as _check_effect

        _check_effect("log")
        _emit("warn", message, fields)

    def error(self, message: str = "", **fields: Any) -> None:
        from cobra4.runtime.effects import check as _check_effect

        _check_effect("log")
        _emit("error", message, fields)


log = _LogProxy()


def silence() -> None:
    """Redirect log output to ``os.devnull``."""
    set_stream(open(os.devnull, "w", encoding="utf-8"))

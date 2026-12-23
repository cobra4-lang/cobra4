"""IO runtime: ``read`` and ``save`` as smart-dispatch functions.

Format and source are inferred from URI scheme + extension. Handlers are
registered at import time; libraries (or user cobra4 code) can register
more by calling ``read.register(...)`` / ``save.register(...)``.

Supported targets:

- local files, by path
- ``http://`` / ``https://`` — ``read`` sends a GET, ``save`` sends a PUT

Supported local formats, by extension: csv, json, jsonl, txt, md and
yaml/yml (requires ``cobra4[yaml]``). ``read`` returns any other local file
as text; ``save`` rejects an extension it does not know.
"""

from __future__ import annotations

import csv
import io
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from cobra4.runtime.smart import SmartFn, make_smart


def _atomic_write_bytes(target: str, data: bytes) -> str:
    """Write ``data`` to ``target`` atomically.

    Writes to a temp file in the same directory (so ``os.replace`` stays
    on the same filesystem), fsyncs, then renames. The rename is atomic
    on POSIX and on NTFS via ``MoveFileExW``. On crash the user is left
    with either the old file or the new one — never a half-written file.
    """
    dir_ = os.path.dirname(os.path.abspath(target)) or "."
    fd, tmp = tempfile.mkstemp(prefix=".c4tmp_", dir=dir_)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:  # fsync isn't available on every fs
                pass
        os.replace(tmp, target)
        return target
    except BaseException:
        # Best-effort: clean up the temp file if we crashed before rename.
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _atomic_write_text(target: str, text: str) -> str:
    return _atomic_write_bytes(target, text.encode("utf-8"))


# ---------- read ----------


def _read_default(target: Any, **_) -> Any:
    raise ValueError(
        f"read: don't know how to read {type(target).__name__} ({target!r}). "
        f"Register a handler with read.register(scheme=..., ext=..., fn=...)."
    )


read: SmartFn = make_smart("read", default=_read_default)
read.required_effect = "fs"


def _open_local_text(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def _open_local_bytes(path: str) -> bytes:
    return Path(path).read_bytes()


def _read_local_csv(target: str, **_) -> list[dict]:
    text = _open_local_text(target)
    reader = csv.DictReader(io.StringIO(text))
    return list(reader)


def _read_local_jsonl(target: str, **_) -> list[Any]:
    text = _open_local_text(target)
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _read_local_json(target: str, **_) -> Any:
    return json.loads(_open_local_text(target))


def _read_local_yaml(target: str, **_) -> Any:
    try:
        import yaml  # type: ignore
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("yaml support requires `cobra4[yaml]`") from e
    return yaml.safe_load(_open_local_text(target))


def _read_local_text(target: str, **_) -> str:
    return _open_local_text(target)


def _read_http(target: str, **kwargs: Any) -> Any:
    import requests  # local import — keeps top-level fast

    resp = requests.get(target, timeout=kwargs.get("timeout", 30))
    resp.raise_for_status()
    ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
    if "json" in ctype:
        return resp.json()
    if ctype == "text/csv" or target.lower().endswith(".csv"):
        reader = csv.DictReader(io.StringIO(resp.text))
        return list(reader)
    return resp.text


# ---------- save ----------


def _save_default(value: Any, target: Any, **_) -> Any:
    """Reject a target no handler accepts, listing the extensions that work."""
    # Taken from the registered handlers, so the list cannot go out of date.
    known = sorted(
        {
            f".{h.pred.ext}"
            for h in _save_inner.handlers
            if h.pred.scheme == "file" and h.pred.ext is not None
        }
    )
    raise ValueError(
        f"save: don't know how to save to {type(target).__name__} ({target!r}). "
        f"The target must be a string: an http(s) URL or a local path with a "
        f"known extension: {', '.join(known)}"
    )


save: SmartFn = make_smart("save", default=_save_default)
save.required_effect = "fs"


def _save_local_csv(value: Any, target: str, **_) -> str:
    if not value:
        return _atomic_write_text(target, "")
    rows = list(value)
    if isinstance(rows[0], dict):
        keys = list(rows[0].keys())
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)
    else:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerows(rows)
    return _atomic_write_text(target, buf.getvalue())


def _save_local_json(value: Any, target: str, **_) -> str:
    return _atomic_write_text(target, json.dumps(value, indent=2))


def _save_local_yaml(value: Any, target: str, **_) -> str:
    try:
        import yaml  # type: ignore
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("yaml support requires `cobra4[yaml]`") from e
    return _atomic_write_text(target, yaml.safe_dump(value, sort_keys=False))


def _save_local_jsonl(value: Any, target: str, **_) -> str:
    return _atomic_write_text(target, "\n".join(json.dumps(x) for x in value))


def _save_local_text(value: Any, target: str, **_) -> str:
    return _atomic_write_text(target, str(value))


def _encode_for_ext(value: Any, ext: str) -> tuple[bytes, str]:
    if ext == "csv":
        rows = list(value)
        buf = io.StringIO()
        if rows and isinstance(rows[0], dict):
            writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        else:
            csv.writer(buf).writerows(rows)
        return buf.getvalue().encode("utf-8"), "text/csv"
    if ext == "json":
        return json.dumps(value, indent=2).encode("utf-8"), "application/json"
    if ext == "jsonl":
        return (
            "\n".join(json.dumps(x) for x in value).encode("utf-8"),
            "application/x-ndjson",
        )
    if ext in ("yaml", "yml"):
        try:
            import yaml  # type: ignore
        except ImportError as e:  # pragma: no cover
            raise RuntimeError("yaml support requires `cobra4[yaml]`") from e
        return (
            yaml.safe_dump(value, sort_keys=False).encode("utf-8"),
            "application/yaml",
        )
    return str(value).encode("utf-8"), "text/plain"


def _ext_from_uri(target: str) -> str:
    path = urlparse(target).path or target
    last = path.rsplit("/", 1)[-1]
    return last.rsplit(".", 1)[-1].lower() if "." in last else ""


def _save_http(value: Any, target: str, **kwargs: Any) -> str:
    import requests  # local import — keeps top-level fast

    data, content_type = _encode_for_ext(value, _ext_from_uri(target))
    resp = requests.put(
        target,
        data=data,
        headers={"content-type": content_type},
        timeout=kwargs.get("timeout", 30),
    )
    resp.raise_for_status()
    return target


# ---------- handler registration (boot) ----------


def _register_handlers() -> None:
    # read — local
    read.register(_read_local_csv, type=str, scheme="file", ext="csv", name="local-csv")
    read.register(
        _read_local_json, type=str, scheme="file", ext="json", name="local-json"
    )
    read.register(
        _read_local_yaml, type=str, scheme="file", ext="yaml", name="local-yaml"
    )
    read.register(
        _read_local_yaml, type=str, scheme="file", ext="yml", name="local-yml"
    )
    read.register(
        _read_local_jsonl, type=str, scheme="file", ext="jsonl", name="local-jsonl"
    )
    read.register(
        _read_local_text, type=str, scheme="file", ext="txt", name="local-txt"
    )
    read.register(_read_local_text, type=str, scheme="file", ext="md", name="local-md")
    # Generic fallback for any local file: read as UTF-8 text.
    read.register(_read_local_text, type=str, scheme="file", name="local-text-fallback")
    # read — http
    read.register(_read_http, type=str, scheme="http", name="http")
    read.register(_read_http, type=str, scheme="https", name="https")
    # read — Path objects
    read.register(
        lambda p, **kw: read(str(p), **kw), type=Path, name="path-redirect", priority=1
    )

    # save — local (note: save's first arg is value, second is target — but
    # SmartFn dispatches on first arg. We invert: save dispatches on TARGET
    # via a custom `when` predicate that inspects args[1].)
    save.register(
        _save_local_csv, when=_target_is("file", "csv"), name="local-csv-save"
    )
    save.register(
        _save_local_json, when=_target_is("file", "json"), name="local-json-save"
    )
    save.register(
        _save_local_yaml, when=_target_is("file", "yaml"), name="local-yaml-save"
    )
    save.register(
        _save_local_yaml, when=_target_is("file", "yml"), name="local-yml-save"
    )
    save.register(
        _save_local_jsonl, when=_target_is("file", "jsonl"), name="local-jsonl-save"
    )
    save.register(
        _save_local_text, when=_target_is("file", "txt"), name="local-txt-save"
    )
    save.register(_save_local_text, when=_target_is("file", "md"), name="local-md-save")
    save.register(_save_http, when=_target_is_scheme("http"), name="http-save")
    save.register(_save_http, when=_target_is_scheme("https"), name="https-save")


def _target_is(scheme: str, ext: str):
    """Custom predicate over **the second** positional arg (the target URI)."""

    def pred(_value: Any) -> bool:
        # We can only see the first arg via SmartFn's predicate API. The
        # save dispatcher hooks in via _save_call_shim below.
        return True  # see _save_call_shim — actual filtering happens there

    pred.scheme = scheme  # type: ignore[attr-defined]
    pred.ext = ext  # type: ignore[attr-defined]
    return pred


def _target_is_scheme(scheme: str):
    def pred(_value: Any) -> bool:
        return True

    pred.scheme = scheme  # type: ignore[attr-defined]
    pred.ext = None  # type: ignore[attr-defined]
    return pred


def _save_unknown_target(target: Any, value: Any, **kwargs: Any) -> Any:
    """Adapt :func:`_save_default` to the target-first order used below."""
    return _save_default(value, target, **kwargs)


# `save` dispatches on the *target* URI, not the value. We override its
# __call__ behavior by replacing the resolution path: route through a
# helper SmartFn keyed on the second arg.
_save_inner = make_smart("_save_target", default=_save_unknown_target)


def _save_dispatch(value: Any, target: Any, **kwargs: Any) -> Any:
    # Forward to inner smart-fn keyed on `target`.
    return _save_inner(target, value, **kwargs)


def _install_save_dispatch() -> None:
    # Migrate the registered save-handlers onto _save_inner, keyed on target.
    moved: list = []
    for h in save.handlers:
        scheme = getattr(h.pred.custom, "scheme", None) if h.pred.custom else None
        ext = getattr(h.pred.custom, "ext", None) if h.pred.custom else None
        # adapter: target-first → value-first
        original = h.fn

        def make_adapter(orig=original):
            def _adapter(target, value, **kw):
                return orig(value, target, **kw)

            return _adapter

        _save_inner.register(
            make_adapter(), type=str, scheme=scheme, ext=ext, name=h.name
        )
        moved.append(h)
    # Replace `save`'s default with our dispatcher.
    save._handlers.clear()
    save._cache.clear()
    save.default = _save_dispatch


_register_handlers()
_install_save_dispatch()

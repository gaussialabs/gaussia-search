"""Canonical JSON and result hashing (see SPEC.md, "Canonical JSON").

The canonical form is what two Gaussia nodes compare in blind matching, so it is
defined byte for byte and is easy to reimplement in any language:

- objects: keys sorted by Unicode code point, no whitespace
- strings: JSON escaped, non-ASCII as \\uXXXX
- integers: plain decimal
- floats: C printf ``%.7e`` (8 significant digits, exponent at least 2 digits)
- NaN / +-Infinity: ``null``; ``-0.0`` is written as ``0.0000000e+00``
- booleans / null: ``true`` / ``false`` / ``null``
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

FLOAT_FORMAT = ".7e"
HASH_FIELD = "result_hash"


def format_float(x: float) -> str:
    if not math.isfinite(x):
        return "null"
    if x == 0.0:
        x = 0.0  # drops the sign of -0.0
    return format(x, FLOAT_FORMAT)


def _encode(obj: Any, indent: int | None, level: int) -> str:
    # bool is a subclass of int, so it is checked first.
    if obj is None:
        return "null"
    if obj is True:
        return "true"
    if obj is False:
        return "false"
    if isinstance(obj, int):
        return str(int(obj))
    if isinstance(obj, float):
        return format_float(obj)
    if isinstance(obj, str):
        return json.dumps(obj, ensure_ascii=True)
    if hasattr(obj, "item") and callable(obj.item):  # numpy scalar
        return _encode(obj.item(), indent, level)
    if isinstance(obj, dict):
        for k in obj:
            if not isinstance(k, str):
                raise TypeError(f"object keys must be strings, got {type(k).__name__}")
        items = sorted(obj.items())
        if not items:
            return "{}"
        if indent is None:
            return (
                "{"
                + ",".join(
                    json.dumps(k, ensure_ascii=True) + ":" + _encode(v, None, 0) for k, v in items
                )
                + "}"
            )
        pad = " " * (indent * (level + 1))
        end = " " * (indent * level)
        body = ",\n".join(
            pad + json.dumps(k, ensure_ascii=True) + ": " + _encode(v, indent, level + 1)
            for k, v in items
        )
        return "{\n" + body + "\n" + end + "}"
    if isinstance(obj, (list, tuple)):
        if not obj:
            return "[]"
        if indent is None:
            return "[" + ",".join(_encode(v, None, 0) for v in obj) + "]"
        pad = " " * (indent * (level + 1))
        end = " " * (indent * level)
        body = ",\n".join(pad + _encode(v, indent, level + 1) for v in obj)
        return "[\n" + body + "\n" + end + "]"
    raise TypeError(f"cannot encode {type(obj).__name__} as canonical JSON")


def canonical_json(obj: Any) -> str:
    """Compact canonical form. This exact string is what gets hashed."""
    return _encode(obj, None, 0)


def pretty_json(obj: Any) -> str:
    """Indented form for files. Same number formatting, so re-hashing it is lossless."""
    return _encode(obj, 2, 0) + "\n"


def result_hash(doc: dict) -> str:
    """sha256 over the canonical JSON of ``doc`` without its ``result_hash`` field."""
    body = {k: v for k, v in doc.items() if k != HASH_FIELD}
    digest = hashlib.sha256(canonical_json(body).encode("ascii")).hexdigest()
    return "sha256:" + digest


def seal(doc: dict) -> dict:
    """Return a copy of ``doc`` with ``result_hash`` set."""
    out = {k: v for k, v in doc.items() if k != HASH_FIELD}
    out[HASH_FIELD] = result_hash(out)
    return out

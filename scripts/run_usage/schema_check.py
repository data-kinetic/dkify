"""A stdlib subset JSON Schema validator that refuses what it cannot check.

It implements exactly the keywords ``schemas/dk.run.v3.json`` uses.  A schema
that uses any other keyword, keyword form, or ``format`` raises
``UnsupportedKeyword`` -- up front, over the whole schema -- so a schema change
can never pass unchecked.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

SCHEMA_PATH: Path = Path(__file__).resolve().parents[2] / "schemas" / "dk.run.v3.json"

_ANNOTATIONS = frozenset({"$schema", "$id", "title", "description"})
_TYPES = frozenset({"object", "array", "string", "integer", "number", "boolean", "null"})
_KEYWORDS = frozenset(
    {
        "type", "enum", "const", "required", "properties", "additionalProperties",
        "items", "minimum", "minLength", "maxLength", "pattern", "format",
    }
)
_DATE_TIME = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})[Tt]([0-9]{2}):([0-9]{2}):([0-9]{2})"
    r"(?:\.[0-9]+)?(?:[Zz]|[+-]([0-9]{2}):([0-9]{2}))",
    re.ASCII,
)


class UnsupportedKeyword(Exception):
    """The schema uses a keyword, form or format this validator does not implement."""


def load_run_v3() -> dict:
    """The vendored dk.run.v3 schema."""
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _esc(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


def _unsupported(what: str, at: str) -> UnsupportedKeyword:
    return UnsupportedKeyword(f"{what} (schema pointer {at!r})")


def _is_number(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _check_schema(schema: object, at: str) -> None:
    if not isinstance(schema, dict):
        raise _unsupported(f"schema must be an object, got {type(schema).__name__}", at)
    for key, val in schema.items():
        here = f"{at}/{_esc(key)}"
        if key in _ANNOTATIONS:
            continue
        if key not in _KEYWORDS:
            raise _unsupported(f"unsupported keyword {key!r}", here)
        if key == "type":
            names = val if isinstance(val, list) else [val]
            if not names or not all(isinstance(n, str) and n in _TYPES for n in names):
                raise _unsupported(f"unsupported form of 'type': {val!r}", here)
        elif key == "enum":
            if not isinstance(val, list):
                raise _unsupported("'enum' must be a list", here)
        elif key == "required":
            if not isinstance(val, list) or not all(isinstance(n, str) for n in val):
                raise _unsupported("'required' must be a list of strings", here)
        elif key == "properties":
            if not isinstance(val, dict):
                raise _unsupported("'properties' must be an object", here)
            for name, sub in val.items():
                _check_schema(sub, f"{here}/{_esc(name)}")
        elif key == "additionalProperties":
            if not isinstance(val, bool):
                raise _unsupported("only boolean 'additionalProperties' is implemented", here)
        elif key == "items":
            if not isinstance(val, dict):
                raise _unsupported("only the single-schema form of 'items' is implemented", here)
            _check_schema(val, here)
        elif key == "minimum":
            if not _is_number(val):
                raise _unsupported("'minimum' must be a number", here)
        elif key in ("minLength", "maxLength"):
            if not isinstance(val, int) or isinstance(val, bool):
                raise _unsupported(f"{key!r} must be an integer", here)
        elif key == "pattern":
            if not isinstance(val, str):
                raise _unsupported("'pattern' must be a string", here)
            try:
                re.compile(val)
            except re.error as exc:
                raise _unsupported(f"'pattern' is not a valid regex: {exc}", here) from exc
        elif key == "format":
            if val != "date-time":
                raise _unsupported(f"unsupported format {val!r}", here)


def _type_ok(value: object, name: str) -> bool:
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "string":
        return isinstance(value, str)
    if name == "boolean":
        return isinstance(value, bool)
    if name == "null":
        return value is None
    if name == "number":
        return _is_number(value)
    # integer: an integral float counts, a bool never does
    return _is_number(value) and (isinstance(value, int) or float(value).is_integer())


def _equal(a: object, b: object) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if _is_number(a) and _is_number(b):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_equal(a[k], b[k]) for k in a)
    if type(a) is not type(b):
        return False
    return a == b


def _date_time_ok(s: str) -> bool:
    m = _DATE_TIME.fullmatch(s)
    if not m:
        return False
    y, mo, d, hh, mi, ss = (int(m.group(i)) for i in range(1, 7))
    try:
        date(y, mo, d)
    except ValueError:
        return False
    if hh > 23 or mi > 59 or ss > 60:
        return False
    if m.group(7) is not None and (int(m.group(7)) > 23 or int(m.group(8)) > 59):
        return False
    return True


def _walk(inst: object, schema: dict, ptr: str, out: list[tuple[str, str]]) -> None:
    if "type" in schema:
        t = schema["type"]
        names = t if isinstance(t, list) else [t]
        if not any(_type_ok(inst, n) for n in names):
            out.append((ptr, f"expected type {' or '.join(names)}, got {_kind(inst)}"))
    if "enum" in schema and not any(_equal(inst, c) for c in schema["enum"]):
        out.append((ptr, f"{inst!r} is not one of {schema['enum']!r}"))
    if "const" in schema and not _equal(inst, schema["const"]):
        out.append((ptr, f"expected const {schema['const']!r}, got {inst!r}"))
    if isinstance(inst, dict):
        for name in schema.get("required", ()):
            if name not in inst:
                out.append((ptr, f"missing required property {name!r}"))
        props = schema.get("properties", {})
        for key, val in inst.items():
            child = f"{ptr}/{_esc(key)}"
            if key in props:
                _walk(val, props[key], child, out)
            elif schema.get("additionalProperties") is False:
                out.append((child, f"additional property {key!r} is not allowed"))
    elif isinstance(inst, list) and "items" in schema:
        for i, val in enumerate(inst):
            _walk(val, schema["items"], f"{ptr}/{i}", out)
    elif isinstance(inst, str):
        n = len(inst)
        if "minLength" in schema and n < schema["minLength"]:
            out.append((ptr, f"shorter than minLength {schema['minLength']}"))
        if "maxLength" in schema and n > schema["maxLength"]:
            out.append((ptr, f"longer than maxLength {schema['maxLength']}"))
        if "pattern" in schema and not re.search(schema["pattern"], inst):
            out.append((ptr, f"{inst!r} does not match pattern {schema['pattern']!r}"))
        if schema.get("format") == "date-time" and not _date_time_ok(inst):
            out.append((ptr, f"{inst!r} is not an RFC 3339 date-time with an offset"))
    if _is_number(inst) and "minimum" in schema and inst < schema["minimum"]:
        out.append((ptr, f"{inst!r} is less than minimum {schema['minimum']!r}"))


def _kind(v: object) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "boolean"
    return {dict: "object", list: "array", str: "string", int: "integer", float: "number"}.get(
        type(v), type(v).__name__
    )


def problems(instance: object, schema: dict) -> list[tuple[str, str]]:
    """Every violation as ``(json_pointer, message)``; ``""`` is the root."""
    _check_schema(schema, "")
    out: list[tuple[str, str]] = []
    _walk(instance, schema, "", out)
    return out


def first_problem(instance: object, schema: dict) -> tuple[str, str] | None:
    found = problems(instance, schema)
    return found[0] if found else None

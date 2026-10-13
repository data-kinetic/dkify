"""schema_check: the stdlib subset validator behind dk.run.v3 export (FR-013, FR-014)."""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
from run_usage import schema_check  # noqa: E402

SCHEMA = schema_check.load_run_v3()


def doc() -> dict:
    return {
        "schema": "dk.run.v3",
        "run_id": "r-1",
        "command": "dk-implement",
        "kind": "task",
        "outcome": "done",
        "dry_run": False,
        "revision": 1,
        "attempt": 1,
        "files_touched_count": 2,
        "started_at": "2026-10-06T05:00:44+00:00",
        "gates": [
            {"name": "unit", "command": "pytest", "exit_code": 0, "elapsed_ms": 10, "passed": True}
        ],
        "compactions": [],
        "extensions": [{"name": "context-mode", "version": "1.0.169", "patch_sha": None}],
        "agent_profile": None,
    }


def test_minimal_document_is_valid() -> None:
    assert schema_check.problems(doc(), SCHEMA) == []
    assert schema_check.first_problem(doc(), SCHEMA) is None


def _mutated(fn) -> dict:
    d = copy.deepcopy(doc())
    fn(d)
    return d


CASES = {
    "missing required": (lambda d: d.pop("attempt"), ""),
    "extra top-level": (lambda d: d.update(bogus=1), "/bogus"),
    "wrong const": (lambda d: d.update(schema="dk.run.v2"), "/schema"),
    "enum": (lambda d: d.update(outcome="meh"), "/outcome"),
    "minimum": (lambda d: d.update(revision=0), "/revision"),
    "bool not integer": (lambda d: d.update(revision=True), "/revision"),
    "date-time offset": (lambda d: d.update(started_at="2026-10-06T05:00:44+0000"), "/started_at"),
    "date-time no offset": (lambda d: d.update(started_at="2026-10-06T05:00:44"), "/started_at"),
    "pattern": (lambda d: d.update(command="implement"), "/command"),
    "gate extra key": (lambda d: d["gates"][0].update(x=1), "/gates/0/x"),
    "patch_sha": (lambda d: d["extensions"][0].update(patch_sha="XYZ"), "/extensions/0/patch_sha"),
    "minLength": (lambda d: d["extensions"][0].update(name=""), "/extensions/0/name"),
}


@pytest.mark.parametrize("name", list(CASES))
def test_failure_pointer(name: str) -> None:
    fn, pointer = CASES[name]
    found = schema_check.first_problem(_mutated(fn), SCHEMA)
    assert found is not None and found[0] == pointer, found


def test_valid_offsets_and_fractions() -> None:
    for ts in ("2026-10-06T05:00:44Z", "2026-10-06T05:00:44.123-05:30"):
        assert schema_check.problems(_mutated(lambda d, ts=ts: d.update(started_at=ts)), SCHEMA) == []


def test_integral_float_is_integer_and_bool_is_not_number() -> None:
    s = {"type": "integer"}
    assert schema_check.problems(3.0, s) == []
    assert schema_check.problems(True, s) != []
    assert schema_check.problems(True, {"type": "number"}) != []
    assert schema_check.problems(True, {"const": 1}) != []
    assert schema_check.problems(1, {"enum": [True]}) != []


def test_keywords_apply_only_to_their_types() -> None:
    assert schema_check.problems("abc", {"minimum": 5}) == []
    assert schema_check.problems(5, {"minLength": 9, "pattern": "x"}) == []


def test_pointer_escaping_and_order() -> None:
    schema = {"type": "object", "additionalProperties": False, "properties": {"a/b~c": {"type": "string"}}}
    got = schema_check.problems({"a/b~c": 1, "z": 2}, schema)
    assert [p for p, _ in got] == ["/a~1b~0c", "/z"]


def test_unknown_keyword_raises_even_on_unreached_branch() -> None:
    with pytest.raises(schema_check.UnsupportedKeyword, match="oneOf"):
        schema_check.problems({}, {"type": "object", "oneOf": []})
    nested = {"type": "array", "items": {"type": "array", "items": {"uniqueItems": True}}}
    with pytest.raises(schema_check.UnsupportedKeyword, match="uniqueItems"):
        schema_check.problems([], nested)


def test_unsupported_format_and_forms_raise() -> None:
    for bad in (
        {"type": "string", "format": "email"},
        {"type": "object", "additionalProperties": {"type": "string"}},
        {"type": "array", "items": [{"type": "string"}]},
        {"type": "wibble"},
    ):
        with pytest.raises(schema_check.UnsupportedKeyword):
            schema_check.problems("x", bad)


def test_property_named_like_a_keyword_is_fine() -> None:
    schema = {"type": "object", "properties": {"format": {"type": "string"}, "oneOf": {"type": "integer"}}}
    assert schema_check.problems({"format": "x", "oneOf": 1}, schema) == []
